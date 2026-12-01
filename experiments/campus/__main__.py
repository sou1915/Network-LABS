import argparse
from datetime import datetime, timezone
import importlib.util
import os
from pathlib import Path
import platform
import shutil
import signal
import subprocess
import sys
from uuid import uuid4

from . import lab
from .report import write


def main():
    parser = argparse.ArgumentParser(description='Atelier VLAN CapeOS, Tarit et NetAgentBench')
    parser.add_argument('action', choices=['doctor', 'run', 'reference'])
    parser.add_argument('--tarit', type=Path, required=True)
    parser.add_argument('--capeos', type=Path)
    parser.add_argument('--output', type=Path, default=Path('campus-results'))
    args = parser.parse_args()
    base = args.tarit.resolve()
    binaries = [base / name for name in ('vmm/target/release/vmm', 'guest-assets/vmlinux', 'guest-assets/rootfs.ext4')]
    reference = args.action == 'reference'
    checks = {'ip / bridge': all(shutil.which(tool) for tool in ('ip', 'bridge')),
              'NetAgentBench (jsonpath-ng)': importlib.util.find_spec('jsonpath_ng') is not None}
    if reference:
        checks['ping'] = bool(shutil.which('ping'))
        checks['CapeOS source'] = bool(args.capeos and (args.capeos / 'src/capeos/daemon.py').is_file())
        checks['PyYAML'] = importlib.util.find_spec('yaml') is not None
    else:
        checks['Linux x86_64 et KVM'] = platform.system() == 'Linux' and platform.machine() == 'x86_64' and Path('/dev/kvm').is_char_device()
        checks['TAP (/dev/net/tun)'] = Path('/dev/net/tun').is_char_device()
        checks['Tarit + noyau + rootfs'] = os.access(binaries[0], os.X_OK) and all(p.is_file() for p in binaries)
        checks['Socket Docker local'] = bool(shutil.which('docker') and Path('/var/run/docker.sock').is_socket())
        checks['nsenter'] = bool(shutil.which('nsenter'))
    if args.action == 'doctor':
        for name, ok in checks.items():
            print(('OK      ' if ok else 'ABSENT  ') + name)
        return 0 if all(checks.values()) else 2
    stamp = datetime.now(timezone.utc)
    folder = args.output / (stamp.strftime('%Y%m%dT%H%M%SZ') + '-' + uuid4().hex[:8])
    data = {'mode': args.action, 'started': stamp.isoformat(timespec='seconds'), 'phases': [], 'tarit': {}, 'status': 'error'}
    def interrupted(signum, _frame):
        raise InterruptedError(f'Exécution interrompue (signal {signum})')

    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    try:
        missing = [name for name, ok in checks.items() if not ok]
        if missing:
            raise RuntimeError('Prérequis manquants: ' + ', '.join(missing))
        if os.geteuid():
            raise RuntimeError('Les namespaces Linux nécessitent les droits root')
        if reference:
            from .reference import reference as run_reference
            passed = run_reference(args.capeos.resolve(), data)
        else:
            passed = lab.live(binaries, data)
        data['status'] = 'pass' if passed else 'fail'
    except (OSError, RuntimeError, ValueError, ImportError, subprocess.SubprocessError) as exc:
        data['error'] = str(exc)
        print(exc, file=sys.stderr)
    finally:
        write(folder, data)
        print(folder / 'index.html', flush=True)
    return {'pass': 0, 'fail': 1, 'error': 2}[data['status']]


if __name__ == '__main__':
    sys.exit(main())
