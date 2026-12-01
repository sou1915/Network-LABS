"""One private Tarit snapshot, restored into a second VMM process."""
from contextlib import contextmanager, suppress
from pathlib import Path
import json
import shutil
import socket
import struct
import subprocess
import time
from uuid import UUID

PC = '192.0.2.1'
PEER = '192.0.2.2'
NIC = {'tap': 'eth1', 'guest_mac': '02:4e:4c:00:00:01', 'port_forwards': []}
CMDLINE = ('console=ttyS0 reboot=k panic=-1 pci=off i8042.noaux random.trust_cpu=on '
           'nowatchdog nokaslr root=/dev/vda rw init=/usr/sbin/vmm-agent')


def call(path, op, expected, *, timeout=90, **fields):
    payload = json.dumps({'op': op, **fields}).encode()
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(timeout)
        sock.connect(str(path))
        sock.sendall(struct.pack('>I', len(payload)) + payload)
        with sock.makefile('rb') as stream:
            header = stream.read(4)
            if len(header) != 4:
                raise RuntimeError(f'Tarit {op}: réponse incomplète')
            length, = struct.unpack('>I', header)
            if not 0 < length <= 16 * 1024 * 1024:
                raise RuntimeError(f'Tarit {op}: longueur de réponse invalide')
            body = stream.read(length)
            if len(body) != length:
                raise RuntimeError(f'Tarit {op}: réponse tronquée')
            result = json.loads(body)
    if result.get('status') != expected:
        raise RuntimeError(f'Tarit {op}: {result}')
    return result


@contextmanager
def serve(binary, namespace, folder, name):
    path = folder / f'{name}.sock'
    with (folder / f'{name}.log').open('w') as log:
        proc = subprocess.Popen(['ip', 'netns', 'exec', namespace, binary, 'serve', '--socket', path],
                                cwd=folder, stdout=log, stderr=subprocess.STDOUT)
        try:
            for _ in range(100):
                if proc.poll() is not None:
                    raise RuntimeError((folder / f'{name}.log').read_text()[-1600:] or 'Tarit arrêté')
                if path.is_socket():
                    break
                time.sleep(0.1)
            else:
                raise RuntimeError('Socket Tarit indisponible')
            yield path
        finally:
            if proc.poll() is None:
                with suppress(OSError, ValueError, RuntimeError):
                    call(path, 'stop', 'ok', timeout=5)
                proc.terminate()
                try:
                    proc.wait(5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


def guest_ready(path):
    deadline = time.monotonic() + 90
    while True:
        try:
            result = call(path, 'exec', 'exec', command='cat /proc/sys/kernel/random/boot_id',
                          timeout_ms=2000, timeout=5)
            if result['exit_code'] == 0:
                return str(UUID(result['stdout'].strip()))
        except (OSError, RuntimeError, ValueError):
            pass
        if time.monotonic() >= deadline:
            raise RuntimeError("L’agent de la micro-VM ne répond pas")
        time.sleep(0.5)


@contextmanager
def warm_pc(binaries, namespace, folder, report):
    binary, kernel, rootfs = binaries
    disk = folder / 'pc.ext4'
    subprocess.run(['cp', '--reflink=auto', '--sparse=always', '--', rootfs, disk], check=True)
    with serve(binary, namespace, folder, 'source') as source:
        start = time.monotonic()
        call(source, 'create', 'ok', config={
            'kernel': {'path': str(kernel), 'cmdline': CMDLINE},
            'vcpus': {'count': 1}, 'memory': {'size_mib': 256},
            'volumes': [{'path': str(disk), 'read_only': False}], 'net': [NIC]})
        boot_id = guest_ready(source)
        report['cold_to_agent_ms'] = round((time.monotonic() - start) * 1000)
        sync = call(source, 'exec', 'exec', command='sync', timeout_ms=10000)
        if sync['exit_code']:
            raise RuntimeError('Échec de la synchronisation du disque')
        call(source, 'pause', 'ok')
        snap = call(source, 'snapshot', 'snapshot', diff=False)
        saved = folder / 'pc.snap'
        shutil.copyfile(Path(snap['path']), saved)
    with serve(binary, namespace, folder, 'restored') as restored:
        start = time.monotonic()
        call(restored, 'restore', 'restored', snapshot_path=str(saved),
             overlay=str(folder / 'restored.cow'), net=[NIC])
        if guest_ready(restored) != boot_id:
            raise RuntimeError('Identité de démarrage différente après restauration')
        call(restored, 'repair_guest_network', 'guest_network_repaired',
             network={'addr': PC, 'prefix': 24, 'gateway': PEER, 'dns_servers': []})
        report.update(boot_id=boot_id, restore_to_network_ms=round((time.monotonic() - start) * 1000))
        yield
