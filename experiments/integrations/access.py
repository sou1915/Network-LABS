"""One isolated sysrepo datastore per experiment. Reconcile a dedicated guest access port."""
import fcntl
import json
import os
import re
from pathlib import Path
import subprocess

from network_labs.appliances.guest_startup import query

MODULE = 'network-labs-access'
KEY = MODULE + ':switch'
SCHEMA = Path(__file__).with_name(MODULE + '.yang')


class NamespacePort:
    """Use the Linux bridge of an explicitly selected OCI switch namespace."""
    def __init__(self, name):
        if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,62}', name):
            raise ValueError('Nom de namespace invalide.')
        self.name = name

    def run(self, tool, *args):
        result = subprocess.run([tool, '-n', self.name, *args], text=True, capture_output=True, timeout=5)
        if result.returncode:
            raise ValueError(result.stderr.strip())
        return result.stdout

    def entries(self):
        bridge = json.loads(self.run('ip', '-j', '-d', 'link', 'show', 'dev', 'br0'))[0]
        if not bridge.get('linkinfo', {}).get('info_data', {}).get('vlan_filtering'):
            raise ValueError('Activer le filtrage VLAN du switch avant de rattacher ce port.')
        links = json.loads(self.run('ip', '-j', 'link', 'show', 'dev', 'eth1'))
        if links[0].get('master') != 'br0':
            raise ValueError('eth1 ne fait pas partie de br0.')
        records = json.loads(self.run('bridge', '-j', 'vlan', 'show', 'dev', 'eth1'))
        return [(item['vlan'], {flag.lower().replace('egress ', '') for flag in item.get('flags', [])})
                for record in records for item in record['vlans']]

    def apply(self, wanted, entries):
        self.run('bridge', 'vlan', 'add', 'dev', 'eth1', 'vid', str(wanted), 'pvid', 'untagged')
        for vid, _ in entries:
            if vid != wanted:
                self.run('bridge', 'vlan', 'del', 'dev', 'eth1', 'vid', str(vid))


class Access:
    def __init__(self, folder, guest=None):
        self.folder, self.guest = folder, guest
        for name in ('repo', 'shm'):
            (folder / name).mkdir(mode=0o700, exist_ok=True)
        self.env = dict(os.environ, SYSREPO_REPOSITORY_PATH=str(folder / 'repo'), SYSREPO_SHM_DIR=str(folder / 'shm'))

    def run(self, *args, data=None):
        result = subprocess.run(args, env=self.env, input=data, capture_output=True, text=True, timeout=20)
        if result.returncode:
            raise ValueError(result.stderr.strip() or 'sysrepo failed')
        return result.stdout

    def init(self):
        with (self.folder / 'access.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if not any(line.split('|')[0].strip() == MODULE for line in self.run('sysrepoctl', '-l').splitlines()):
                self.run('sysrepoctl', '-i', str(SCHEMA))
            if self.desired() is None:
                self.write(10)

    def desired(self):
        raw = self.run('sysrepocfg', '-X', '-f', 'json', '-m', MODULE, '-d', 'startup')
        return json.loads(raw or '{}').get(KEY, {}).get('access-vlan')

    def write(self, vlan):
        self.run('sysrepocfg', '-I', '-f', 'json', '-m', MODULE, '-d', 'startup',
                 data=json.dumps({KEY: {'access-vlan': vlan}}))

    def entries(self):
        if isinstance(self.guest, NamespacePort):
            return self.guest.entries()
        if 'eth1' not in query(self.guest, 'bridge-ports').split():
            raise ValueError('eth1 ne fait pas partie du bridge du switch.')
        records = []
        for line in query(self.guest, 'bridge-vlans').splitlines():
            port, *fields = line.split()
            if port == 'eth1':
                records.append((int(fields[0]), set(fields[1:])))
        return records

    def status(self):
        result = {'desired': self.desired(), 'observed': None, 'state': 'Micro-VM non reliée'}
        if self.guest:
            try:
                entries = self.entries()
                if len(entries) == 1 and entries[0][1] == {'pvid', 'untagged'}:
                    result['observed'] = entries[0][0]
                matches = result['observed'] is not None and result['observed'] == result['desired']
                result['state'] = 'Conforme' if matches else 'À synchroniser'
            except (ValueError, OSError) as exc:
                result['state'] = f'Lecture du guest impossible · {exc}'
        return result

    def set(self, vlan=None):
        with (self.folder / 'access.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if vlan is not None:
                self.write(vlan)
            wanted = self.desired()
            if wanted is None:
                raise ValueError('Initialiser le modèle avec la commande init.')
            if self.guest:
                # Only a dedicated access port. Never repurpose an existing trunk.
                entries = self.entries()
                if any('untagged' not in flags for _, flags in entries):
                    raise ValueError('eth1 contient un VLAN tagué.')
                if isinstance(self.guest, NamespacePort):
                    self.guest.apply(wanted, entries)
                else:
                    query(self.guest, 'bridge-vlan-add', interface='eth1', vlan=wanted, state='pvid')
                    for vid, _ in entries:
                        if vid != wanted:
                            query(self.guest, 'bridge-vlan-delete', interface='eth1', vlan=vid)
                if self.entries() != [(wanted, {'pvid', 'untagged'})]:
                    raise ValueError('État du port différent du VLAN demandé.')
            return self.status()
