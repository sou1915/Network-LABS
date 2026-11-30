"""Compare cold boot with file-backed Firecracker clones of a two-port switch."""
import argparse
from contextlib import ExitStack
import copy
import json
import os
from pathlib import Path
import platform
import shutil
import stat
import subprocess
import tempfile
import time

from network_labs.appliances.guest_startup import apply, change_switch, query
from network_labs.appliances.runtime import guest_mac
from .template import digest, image, private_disk, pss_kib, snapshot_mapping
from .vmm import Instance, fabric, probe


def switch(name):
    return {'name': name, 'role': 'switch', 'interfaces': {'eth0': '', 'eth1': ''}, 'memory_mib': 128,
            'vcpus': 1, 'vlans': [1, 10, 20],
            'switchports': {p: {'mode': 'access', 'vlan': 10} for p in ('eth0', 'eth1')}}


def prepare(root, name, source, uid, gid):
    directory = root / name
    directory.mkdir(mode=0o700)
    mode = private_disk(source, directory / 'root.ext4')
    os.chown(directory / 'root.ext4', uid, gid)
    os.chown(directory, uid, gid)
    return directory, mode


def snapshot(root, base, kernel, binary, uid, gid):
    with ExitStack() as stack:
        directory, _ = prepare(root, 'template', base, uid, gid)
        vm = Instance(stack, directory, fabric(stack, uid), binary, uid, gid)
        vm.boot(switch('template'), kernel)
        vm.snapshot()
    golden = root / 'golden'
    golden.mkdir()
    golden.chmod(0o755)
    for name in ('switch.state', 'switch.mem', 'root.ext4'):
        path = golden / name
        (directory / name).rename(path)
        os.chown(path, 0, 0)
        path.chmod(0o444)
    return golden


def measure(root, count, mode, kernel, binary, uid, gid, source, golden):
    instances = []
    with ExitStack() as stack:
        # Build the host test fabric outside the timed interval in both modes.
        networks = [fabric(stack, uid) for _ in range(count)]
        started = time.monotonic()
        for number, namespace in enumerate(networks, 1):
            node = switch(f'SW{number}')
            directory, disk_mode = prepare(root, f'{mode}-{number}', source, uid, gid)
            vm = Instance(stack, directory, namespace, binary, uid, gid)
            if mode == 'cold':
                vm.boot(switch('template'), kernel)
            else:
                vm.restore(golden)
            identity = vm.identify(node)
            agent = directory / 'guest.vsock'
            apply(agent, node, alive=lambda: vm.process.poll() is None)
            observed = query(agent, 'addresses').lower()
            for port in node['interfaces']:
                if guest_mac(node['name'], port) not in observed:
                    raise RuntimeError(f"{node['name']} failed to acquire its own port MACs")
            probe(namespace, True)
            instances.append((vm, node, agent, identity, disk_mode, time.monotonic() - started))

        memory = [pss_kib(vm.process.pid) for vm, *_ in instances]
        mappings = [snapshot_mapping(vm.process.pid, golden / 'switch.mem')
                    for vm, *_ in instances] if mode == 'clone' else []
        target, before, agent, *_ = instances[0]
        changed = copy.deepcopy(before)
        changed['switchports']['eth1']['vlan'] = 20
        change_switch(agent, before, changed)
        probe(target.ns, False)
        for sibling, *_ in instances[1:]:
            probe(sibling.ns, True)
        change_switch(agent, changed, before)
        probe(target.ns, True)
    # Guest init synced this marker to its own filesystem before starting the agent.
    for vm, _, _, identity, _, _ in instances:
        observed = subprocess.check_output(['debugfs', '-R', 'cat /etc/cow-identity', vm.directory / 'root.ext4'],
                                           stderr=subprocess.DEVNULL, text=True).strip()
        if observed != identity:
            raise RuntimeError(f'Private disk identity mismatch: {observed!r} expected {identity!r}')
    return {'first_ping_seconds': instances[0][-1], 'all_ping_seconds': instances[-1][-1],
            'snapshot_mappings': mappings, 'vmm_pss_kib': memory, 'total_vmm_pss_kib': sum(memory), 'disk_modes': [row[-2] for row in instances],
            'private_disk_identity_verified': count, 'vlan_isolation_verified': True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernel', type=Path, required=True, help='Network LABS guest kernel with bridge VLAN filtering')
    parser.add_argument('--count', type=int, choices=range(2, 21), default=2, metavar='2..20')
    parser.add_argument('--busybox', default=shutil.which('busybox'), help='static BusyBox executable')
    parser.add_argument('--firecracker', default=shutil.which('firecracker'))
    parser.add_argument('--output', type=Path, required=True, help='new JSON file for the measured results')
    args = parser.parse_args()
    kvm = Path('/dev/kvm')
    if not kvm.exists() or not stat.S_ISCHR(kvm.stat().st_mode):
        parser.exit(2, 'A real /dev/kvm device is required for this experiment.\n')
    if os.geteuid() != 0 or not args.busybox or not args.firecracker or not args.kernel.is_file():
        parser.error('run as root with a guest kernel, static busybox and Firecracker 1.10.1')
    binary = str(Path(args.firecracker).resolve(strict=True))
    version = subprocess.check_output([binary, '--version'], text=True).splitlines()[0]
    if version != 'Firecracker v1.10.1':
        parser.error(f'this experiment targets Firecracker v1.10.1, found {version}')
    if args.output.exists():
        parser.error('choose a new report path')
    # The helper sets up network namespaces as root. Firecracker drops to the
    # nobody UID and the group allowed to open KVM before it processes any guest.
    uid, gid = 65534, kvm.stat().st_gid
    with tempfile.TemporaryDirectory(prefix='nlcow-', dir='/tmp') as temp:
        root = Path(temp)
        root.chmod(0o711)
        staged_binary = root / 'firecracker'
        shutil.copyfile(binary, staged_binary)
        staged_binary.chmod(0o555)
        binary = str(staged_binary)
        kernel = root / 'vmlinux'
        shutil.copyfile(args.kernel, kernel)
        kernel.chmod(0o444)
        base = image(args.busybox, root)
        started = time.monotonic()
        golden = snapshot(root, base, kernel, binary, uid, gid)
        setup_seconds = time.monotonic() - started
        hashes = {p.name: digest(p) for p in golden.iterdir()}
        result = {'kernel_sha256': digest(kernel), 'firecracker': version, 'host_kernel': platform.release(),
                  'count': args.count, 'template_creation_seconds': setup_seconds, 'golden_sha256': hashes}
        for mode, source in [('cold', base), ('clone', golden / 'root.ext4')]:
            result[mode] = measure(root, args.count, mode, kernel, binary, uid, gid, source, golden)
        if hashes != {p.name: digest(p) for p in golden.iterdir()}:
            raise RuntimeError('Golden image changed during benchmark')
    with args.output.open('x') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(args.output)


if __name__ == '__main__':
    main()
