"""One private QEMU process per device. Socket pairs carry Ethernet frames."""
from collections import defaultdict, deque
import os
from pathlib import Path
import queue
import secrets
import shutil
import socket
import subprocess
import threading
import time


LINKS = [('PC10', 'SW1'), ('PC20', 'SW1'), ('SW1', 'FW1'), ('FW1', 'R2'), ('FW1', 'SRV1')]
RAM = {'PC10': 352, 'PC20': 352, 'SW1': 352, 'FW1': 384, 'R2': 384, 'SRV1': 352}


class Guest:
    def __init__(self, name, args, fds, work):
        self.name = name
        self.messages = queue.Queue()
        self.recent = deque(maxlen=16)
        self.process = subprocess.Popen(args, pass_fds=fds, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, bufsize=0)
        self.reader = threading.Thread(target=self.read, args=(work / f'{name}.log',), daemon=True)
        self.reader.start()

    def read(self, path):
        with path.open('w', buffering=1) as log:
            for line in self.process.stdout:
                line = line.decode(errors='replace').strip('\r\n')
                log.write(line + '\n')
                self.recent.append(line)
                self.messages.put(line)
        self.messages.put(None)

    def line(self, deadline):
        try:
            line = self.messages.get(timeout=max(0, deadline - time.monotonic()))
        except queue.Empty:
            line = None
        if line is None:
            raise RuntimeError(f'{self.name} console unavailable: ' + ' | '.join(self.recent))
        return line

    def ready(self):
        deadline = time.monotonic() + 150
        while self.line(deadline) != f'READY {self.name}':
            pass

    def call(self, operation, value='-', *, check=True):
        ident = secrets.token_hex(5)
        self.process.stdin.write(f'{ident} {operation} {value}\n'.encode())
        self.process.stdin.flush()
        deadline = time.monotonic() + 40
        while self.line(deadline) != f'BEGIN {ident}':
            pass
        lines = []
        while True:
            line = self.line(deadline)
            if line.startswith(f'END {ident} '):
                rc = int(line.split()[-1])
                output = '\n'.join(lines)
                if check and rc:
                    raise RuntimeError(f'{self.name} {operation} ({rc}): {output}')
                return rc, output
            lines.append(line)

    def close(self):
        self.process.terminate()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        self.reader.join(timeout=2)
        self.process.stdin.close()
        self.process.stdout.close()


class Fleet:
    def __init__(self, image, work):
        self.nodes = {}
        self.wire = work / 'wan.pcap'
        self.trunk = work / 'trunk.pcap'
        work.mkdir(parents=True, exist_ok=True)
        binary = os.getenv('NETWORK_LABS_QEMU') or shutil.which('qemu-system-x86_64')
        if not binary or not all((image / f).is_file() for f in ('initrd.gz', 'vmlinuz')):
            raise RuntimeError('Install qemu-system-x86 and run node-features.sh setup first.')
        ports = defaultdict(list)
        try:
            for left, right in LINKS:
                a, b = socket.socketpair()
                ports[left].append(a)
                ports[right].append(b)
            kvm = os.access('/dev/kvm', os.R_OK | os.W_OK)
            self.engine = 'QEMU/KVM' if kvm else 'QEMU/TCG'
            for index, (name, ram) in enumerate(RAM.items(), 1):
                args = [binary, '-machine', 'pc,accel=' + ('kvm' if kvm else 'tcg'),
                        '-cpu', 'host' if kvm else 'max', '-smp', '1', '-m', str(ram),
                        '-nodefaults', '-display', 'none', '-serial', 'stdio', '-monitor', 'none', '-no-reboot',
                        '-kernel', str(image / 'vmlinuz'), '-initrd', str(image / 'initrd.gz'),
                        '-append', f'console=ttyS0 quiet panic=-1 rdinit=/init labnode={name}']
                for flag, env in [('-L', 'NETWORK_LABS_QEMU_DATA'), ('-bios', 'NETWORK_LABS_BIOS')]:
                    if os.getenv(env):
                        args.extend([flag, os.environ[env]])
                fds = []
                for port, sock in enumerate(ports[name]):
                    fds.append(sock.fileno())
                    args.extend(['-netdev', f'socket,id=n{port},fd={sock.fileno()}', '-device',
                                 f'virtio-net-pci,netdev=n{port},addr={port+4:x},mac=52:54:00:01:{index:02x}:{port:02x},romfile='])
                if name == 'FW1':
                    args.extend(['-object', f'filter-dump,id=wan,netdev=n1,file={self.wire}',
                                 '-object', f'filter-dump,id=trunk,netdev=n0,file={self.trunk}'])
                self.nodes[name] = Guest(name, args, fds, work)
            for guest in self.nodes.values():
                guest.ready()
            key = secrets.token_hex(32)
            for name in ('FW1', 'R2'):
                self.nodes[name].call('key', key)
        except BaseException:
            self.close()
            raise
        finally:
            for sockets in ports.values():
                for sock in sockets:
                    sock.close()

    def close(self):
        for guest in self.nodes.values():
            guest.close()
        self.nodes.clear()
