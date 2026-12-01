"""Linux reference path using a PC namespace and the actual CapeOS L2 reconciler."""
from contextlib import ExitStack
from pathlib import Path
import os
import re
import secrets
import sys
import tempfile

from .lab import CONFIG, command, evaluate, make_bridge
from .tarit import PC, PEER


def configure_peer():
    from capeos.backend import frr
    from capeos.daemon import Reconciler
    from capeos.node import open_session
    from capeos.store import Store

    with tempfile.TemporaryDirectory() as folder:
        base = Path(folder)
        store = Store(base / 'flash', base / 'state')
        store.write_startup(CONFIG.read_text())
        session, errors = open_session('bolt', ports=['eth0', 'eth1'], store=store)
        if errors:
            raise RuntimeError(f'CapeOS refuse la configuration: {errors}')
        l2 = Reconciler('bolt', base / 'frr.conf', base / 'unused', Path('/sys/class/net'))
        l2.bridge(session.device)
        # Here only L2 runs inside CapeOS. Use its rendered SVI address without starting FRR.
        rendered = frr.render(session.device, l2.dialect)
        svi = re.search(r'^interface vlan10\n(?: [^\n]+\n)*? ip address ([0-9./]+)$', rendered, re.M)
        if not svi or svi[1] != PEER + '/24':
            raise RuntimeError('Adresse SVI absente de la configuration FRR générée: ' + rendered)
        command('ip', 'addr', 'add', svi[1], 'dev', 'vlan10')


def reference(source, report):
    suffix = secrets.token_hex(4)
    sw, pc, peer = [f'nlc-{n}-{suffix}' for n in ('sw', 'pc', 'peer')]
    with ExitStack() as stack:
        for ns in (sw, pc, peer):
            command('ip', 'netns', 'add', ns)
            stack.callback(command, 'ip', 'netns', 'del', ns)
        for end, left, right in ((pc, 'eth1', 'eth0'), (peer, 'trunk', 'eth1')):
            command('ip', '-n', sw, 'link', 'add', left, 'type', 'veth', 'peer', 'name', right, 'netns', end)
            command('ip', '-n', end, 'link', 'set', right, 'up')
        command('ip', '-n', pc, 'addr', 'add', PC + '/24', 'dev', 'eth0')
        make_bridge(sw)
        peer_cmd = ['ip', 'netns', 'exec', peer]
        script = 'from experiments.campus.reference import configure_peer; configure_peer()'
        # ip netns exec remounts sysfs for this namespace.
        envpath = os.pathsep.join([str(source / 'src'), *sys.path])
        command(*peer_cmd, 'env', 'CAPEOS_PLATFORM=switch', f'PYTHONPATH={envpath}',
                sys.executable, '-c', script)
        return evaluate(sw, peer_cmd, report)
