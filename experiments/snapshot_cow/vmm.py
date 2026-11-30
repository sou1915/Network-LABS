"""One Firecracker process and an Ethernet path through its two guest ports."""
from contextlib import ExitStack
import http.client
import json
import os
import pty
import secrets
import socket
import subprocess
import time
import tty

from network_labs.appliances.runtime import firecracker_config, guest_mac


def run(*args):
    subprocess.run(args, check=True, stdin=subprocess.DEVNULL, timeout=30)


def namespace(stack):
    name = 'nlcow-' + secrets.token_hex(6)
    run('ip', 'netns', 'add', name)
    stack.callback(run, 'ip', 'netns', 'del', name)
    return name


def fabric(stack, uid):
    ns, peer = namespace(stack), namespace(stack)

    def ip(*args):
        run('ip', '-n', ns, *args)

    for port in ('tap0', 'tap1'):
        ip('tuntap', 'add', 'dev', port, 'mode', 'tap', 'user', str(uid))
        ip('link', 'set', port, 'up')
    ip('addr', 'add', '192.0.2.1/30', 'dev', 'tap0')
    ip('link', 'add', 'edge', 'type', 'bridge')
    ip('link', 'add', 'wire', 'type', 'veth', 'peer', 'name', 'client', 'netns', peer)
    for port in ('tap1', 'wire'):
        ip('link', 'set', port, 'master', 'edge')
    for port in ('edge', 'wire'):
        ip('link', 'set', port, 'up')
    run('ip', '-n', peer, 'addr', 'add', '192.0.2.2/30', 'dev', 'client')
    run('ip', '-n', peer, 'link', 'set', 'client', 'up')
    return ns


def probe(ns, expected):
    command = ['ip', 'netns', 'exec', ns, 'ping', '-n', '-I', 'tap0', '-c1', '-W1', '192.0.2.2']
    for _ in range(3 if expected else 1):
        reply = subprocess.run(command, capture_output=True, text=True, timeout=4)
        if reply.returncode == (0 if expected else 1):
            return
    raise RuntimeError(f'Peer ping expected {expected}: {reply.stdout} {reply.stderr}')


class Instance:
    def __init__(self, stack, directory, ns, binary, uid, gid):
        self.directory = directory
        self.ns = ns
        self.log = directory / 'serial.log'
        master, slave = pty.openpty()
        self.serial = master
        stack.callback(os.close, master)
        with os.fdopen(slave, 'rb', buffering=0) as terminal, self.log.open('wb') as log:
            tty.setraw(slave)
            command = ['ip', 'netns', 'exec', ns, 'setpriv', '--reuid', str(uid), '--regid', str(gid),
                       '--clear-groups', '--no-new-privs', binary, '--api-sock', 'api.sock']
            self.process = subprocess.Popen(command, stdin=terminal, stdout=log, stderr=log, cwd=directory)
        stack.callback(self.stop)
        self.wait(lambda: (directory / 'api.sock').is_socket())

    def stop(self):
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait(timeout=10)

    def wait(self, condition):
        deadline = time.monotonic() + 45
        while not condition():
            if self.process.poll() is not None or time.monotonic() >= deadline:
                raise RuntimeError('Guest failed to reach checkpoint:\n' + self.log.read_text(errors='replace')[-2500:])
            time.sleep(.02)

    def api(self, method, path, payload):
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(30)
            sock.connect(str(self.directory / 'api.sock'))
            conn = http.client.HTTPConnection('localhost')
            conn.sock = sock
            conn.request(method, path, json.dumps(payload), {'Content-Type': 'application/json'})
            response = conn.getresponse()
            body = response.read()
            if response.status != 204:
                raise RuntimeError(f'{method} {path}: HTTP {response.status} {body!r}')

    def boot(self, node, kernel):
        # Firecracker persists these relative disk/vsock paths. Each restored
        # VMM resolves them in its own cwd and the tap names in its own netns.
        config = firecracker_config(node, kernel, 'root.ext4')
        boot = config['boot-source']
        boot['boot_args'] += ' init=/sbin/cow-init'
        self.api('PUT', '/machine-config', config['machine-config'])
        self.api('PUT', '/boot-source', boot)
        self.api('PUT', '/drives/rootfs', config['drives'][0])
        for nic in config['network-interfaces']:
            self.api('PUT', '/network-interfaces/' + nic['iface_id'], nic)
        self.api('PUT', '/vsock', config['vsock'])
        self.api('PUT', '/actions', {'action_type': 'InstanceStart'})
        self.wait(lambda: b'\nNL_COW_WAITING' in self.log.read_bytes())

    def snapshot(self):
        self.api('PATCH', '/vm', {'state': 'Paused'})
        self.api('PUT', '/snapshot/create', {'snapshot_type': 'Full', 'snapshot_path': 'switch.state',
                                              'mem_file_path': 'switch.mem'})

    def restore(self, golden):
        self.api('PUT', '/snapshot/load', {'snapshot_path': str(golden / 'switch.state'),
                 'mem_backend': {'backend_type': 'File', 'backend_path': str(golden / 'switch.mem')},
                 'resume_vm': True})

    def identify(self, node):
        name = node['name']
        identity = ' '.join([name, guest_mac(name, 'eth0'), guest_mac(name, 'eth1')])
        os.write(self.serial, f'{identity} {secrets.token_hex(32)}\n'.encode())
        return identity
