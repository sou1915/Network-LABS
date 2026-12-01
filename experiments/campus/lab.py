"""VLAN reachability, isolation and recovery, measured on the same topology."""
from contextlib import ExitStack, contextmanager
from pathlib import Path
import json
import os
import re
import secrets
import subprocess
import tempfile
import time

from experiments.integrations.access import NamespacePort
from .tarit import PC, PEER, warm_pc

IMAGE = 'ghcr.io/dkhenderson2/capeos-bolt:0.11.2'
DOCKER = ['docker', '--host', 'unix:///var/run/docker.sock']
CONFIG = Path(__file__).with_name('peer.cfg').resolve()
PHASES = [('Accès', 10, 1), ('Isolement', 20, 0), ('Rétablissement', 10, 1)]


def command(*argv, check=True):
    result = subprocess.run(argv, capture_output=True, text=True, timeout=45,
                            env=dict(os.environ, LC_ALL='C'))
    if check and result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or f'{argv[0]}: {result.returncode}')
    return result


def make_bridge(ns):
    ip = ['ip', '-n', ns]
    command(*ip, 'link', 'add', 'br0', 'type', 'bridge', 'vlan_filtering', '1', 'vlan_default_pvid', '0')
    command(*ip, 'link', 'set', 'br0', 'up')
    for dev in ('trunk', 'eth1'):
        command(*ip, 'link', 'set', dev, 'master', 'br0')
        command(*ip, 'link', 'set', dev, 'up')
    for vid in ('10', '20'):
        command('bridge', '-n', ns, 'vlan', 'add', 'dev', 'trunk', 'vid', vid)


@contextmanager
def fabric(name, folder):
    """Resource names are per run. Keep management on a Docker-internal network."""
    with ExitStack() as stack:
        command('ip', 'netns', 'add', name)
        stack.callback(command, 'ip', 'netns', 'del', name)
        network = command(*DOCKER, 'network', 'create', '--internal', name).stdout.strip()
        stack.callback(command, *DOCKER, 'network', 'rm', network)
        startup = folder / 'startup-config'
        startup.write_bytes(CONFIG.read_bytes())
        startup.chmod(0o644)  # CapeOS reads the read-only bind mount as its lab user.
        container = command(*DOCKER, 'create', '--name', name, '--hostname', 'peer',
                            '--network', network, '--cap-add', 'NET_ADMIN', '--cap-add', 'SYS_ADMIN',
                            '--security-opt', 'apparmor=unconfined', '-e', 'CAPEOS_PLATFORM=switch',
                            '-e', 'CAPEOS_WAIT_PORTS=1', '-e', 'CAPEOS_PORTS=1',
                            '-e', 'CAPEOS_USER=admin', '-e', 'CAPEOS_PASSWORD=' + secrets.token_urlsafe(24),
                            '-v', f'{startup}:/flash/startup-config:ro', IMAGE).stdout.strip()
        stack.callback(command, *DOCKER, 'rm', '-f', container)
        command(*DOCKER, 'start', container)
        pid = command(*DOCKER, 'inspect', '-f', '{{.State.Pid}}', container).stdout.strip()
        if not pid.isdigit() or int(pid) < 2:
            raise RuntimeError('PID CapeOS indisponible')
        ip = ['ip', '-n', name]
        command(*ip, 'link', 'add', 'trunk', 'type', 'veth', 'peer', 'name', 'eth1', 'netns', pid)
        command('nsenter', '-t', pid, '-n', 'ip', 'link', 'set', 'eth1', 'up')
        command(*ip, 'tuntap', 'add', 'dev', 'eth1', 'mode', 'tap', 'vnet_hdr')
        make_bridge(name)
        for _ in range(90):
            if command(*DOCKER, 'exec', container, 'test', '-f', '/run/capeos/ready', check=False).returncode == 0:
                break
            time.sleep(1)
        else:
            raise RuntimeError('CapeOS indisponible: ' + command(*DOCKER, 'logs', '--tail', '10', container).stderr)
        svi = json.loads(command(*DOCKER, 'exec', container, 'ip', '-j', 'addr', 'show', 'vlan10').stdout)
        if not any(addr.get('local') == PEER for link in svi for addr in link['addr_info']):
            raise RuntimeError('Adresse de Vlan10 absente sur CapeOS')
        yield [*DOCKER, 'exec', '-e', 'LC_ALL=C', container]


def observe(peer):
    result = command(*peer, 'ping', '-n', '-I', 'vlan10', '-c', '1', '-W', '2', PC, check=False)
    match = re.search(r'\b1 packets? transmitted,\s*(\d+) (?:packets? )?received\b', result.stdout)
    if not match or (result.returncode, int(match[1])) not in ((0, 1), (1, 0)):
        raise RuntimeError('Sonde ICMP invalide: ' + (result.stderr or result.stdout).strip())
    return {'sent': 1, 'received': int(match[1]), 'output': result.stdout.strip()}


def evaluate(namespace, peer, report):
    from .netagentbench.parsers import JsonParser
    parser = JsonParser()
    port = NamespacePort(namespace)
    for title, vlan, expected in PHASES:
        port.apply(vlan, port.entries())
        if port.entries() != [(vlan, {'pvid', 'untagged'})]:
            raise RuntimeError(f'VLAN {vlan} non appliqué sur SW1')
        observation = observe(peer)
        passed, _ = parser.parse(json.dumps(observation), {'json_path': '$.received', 'expected_value': expected})
        report['phases'].append(dict(name=title, vlan=vlan, expected=expected, passed=passed, **observation))
    return all(row['passed'] for row in report['phases'])


def live(binaries, report):
    name = 'nlc-' + secrets.token_hex(5)
    with tempfile.TemporaryDirectory(prefix='nlc-', dir='/tmp') as tmp:
        folder = Path(tmp)
        with fabric(name, folder) as peer, warm_pc(binaries, name, folder, report['tarit']):
            return evaluate(name, peer, report)
