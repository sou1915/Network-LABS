"""Apply and verify the same four policies from the browser and the CLI."""
import json
import os
from pathlib import Path
import socket
import struct
import tempfile
import time

from .vms import Fleet, LINKS, RAM

DEFAULT = {'acl': 'block', 'export': 'one', 'dns': 'block', 'vpn': 'up'}
CHOICES = {'acl': ('block', 'allow'), 'export': ('one', 'both'), 'dns': ('block', 'allow'), 'vpn': ('up', 'down')}
PUBLIC = '198.51.100.1/32'
SECOND = '203.0.113.1/32'


def validate(data):
    if not isinstance(data, dict) or set(data) != set(CHOICES) or any(data[k] not in v for k, v in CHOICES.items()):
        raise ValueError('Invalid policy. Supply acl, export, dns and vpn with their listed values.')
    return dict(data)


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False) as file:
        json.dump(data, file, indent=2)
        file.write('\n')
        name = file.name
    os.replace(name, path)


def packets(path):
    """Decode complete IPv4/Ethernet records from QEMU's WAN capture."""
    data = path.read_bytes()
    if len(data) < 24:
        return []
    endian = {b'\xd4\xc3\xb2\xa1': '<', b'\xa1\xb2\xc3\xd4': '>'}[data[:4]]
    if struct.unpack_from(endian + 'I', data, 20)[0] != 1:
        raise ValueError('Expected Ethernet capture')
    result = []
    offset = 24
    while offset + 16 <= len(data):
        size = struct.unpack_from(endian + 'I', data, offset + 8)[0]
        offset += 16
        if offset + size > len(data):
            break
        frame = data[offset:offset + size]
        offset += size
        if len(frame) >= 34 and frame[12:14] == b'\x08\x00':
            result.append((frame[23], socket.inet_ntoa(frame[26:30]), socket.inet_ntoa(frame[30:34])))
    return result


def hits(listing, vlan, verdict):
    for line in listing.splitlines():
        cols = line.split()
        if len(cols) >= 9 and cols[0].isdigit() and cols[2] == verdict and cols[5] == f'eth0.{vlan}' and 'dpt:443' in line:
            return int(cols[0])
    raise RuntimeError(f'HTTPS rule missing for VLAN {vlan}: {listing}')


class Lab:
    def __init__(self, image, work, saved):
        self.fleet = Fleet(image, work)
        self.saved = saved
        self.saved_policy = None
        self.policy = None
        self.report = None
        try:
            self.boots = {n: g.call('boot')[1] for n, g in self.fleet.nodes.items()}
            self.saved_policy = validate(json.loads(saved.read_text())) if saved.exists() else None
            self.change(self.saved_policy or DEFAULT)
        except BaseException:
            self.fleet.close()
            raise

    def call(self, node, op, arg='-', **kw):
        return self.fleet.nodes[node].call(op, arg, **kw)

    def program(self, policy, previous=None):
        for key in ('acl', 'dns', 'export'):
            if previous is None or previous[key] != policy[key]:
                self.call('FW1', key, policy[key])
        sas = self.call('FW1', 'sa')[1]
        active = 'ESTABLISHED' in sas
        if policy['vpn'] == 'up' and not active:
            self.call('FW1', 'up')
        elif policy['vpn'] == 'down' and active:
            self.call('FW1', 'down')

    def change(self, policy):
        policy = validate(policy)
        previous = self.policy
        try:
            self.program(policy, previous)
            report = self.verify(policy)
        except Exception:
            self.report = None
            if previous:
                self.program(previous)
                self.report = self.verify(previous)
            raise
        self.policy, self.report = policy, report
        return self.state()

    def verify(self, policy):
        _, vlan = self.call('SW1', 'vlans')
        before = self.call('FW1', 'counters')[1]
        rc10, pc10 = self.call('PC10', 'https', check=False)
        rc20, pc20 = self.call('PC20', 'https', check=False)
        counters = self.call('FW1', 'counters')[1]
        action = 'DROP' if policy['acl'] == 'block' else 'ACCEPT'
        for tag, verdict in ((10, 'ACCEPT'), (20, action)):
            if hits(counters, tag, verdict) <= hits(before, tag, verdict):
                raise RuntimeError(f'HTTPS counter did not increase for VLAN {tag}: {counters}')
        if rc10 or 'HTTP 200' not in pc10 or (rc20, pc20.splitlines()[-1]) != (
                (28, 'HTTP 000') if policy['acl'] == 'block' else (0, 'HTTP 200')):
            raise RuntimeError(f'HTTPS verification failed: {pc10} / {pc20}')
        deadline = time.monotonic() + 36
        while True:
            peers = json.loads(self.call('R2', 'peers')[1])['peers']
            peer = peers.get('10.255.0.1', {})
            routing_output = self.call('R2', 'routes')[1]
            table = json.loads(routing_output).get('routes', {})
            received = sorted(prefix for prefix, paths in table.items()
                              if any(p.get('peerId') == '10.255.0.1' and p.get('valid') for p in paths))
            want = [PUBLIC] + ([SECOND] if policy['export'] == 'both' else [])
            if peer.get('state') == 'Established' and received == want:
                break
            if time.monotonic() >= deadline:
                raise RuntimeError(f'Peer export mismatch: {peer}, {table}')
            time.sleep(.4)
        ok, portal = self.call('PC10', 'lookup', 'portal', check=False)
        grc, games = self.call('PC10', 'lookup', 'games', check=False)
        if ok or '172.16.0.10' not in portal or (policy['dns'] == 'block' and (grc == 0 or 'NXDOMAIN' not in games)) or (
                policy['dns'] == 'allow' and (grc or '172.16.0.10' not in games)):
            raise RuntimeError(f'DNS verification failed: {portal} / {games}')
        start = len(packets(self.fleet.wire))
        ping = self.call('FW1', 'ping')[1]
        traffic = packets(self.fleet.wire)[start:]
        esp = sum(p == 50 and {a, b} == {'10.255.0.1', '10.255.0.2'} for p, a, b in traffic)
        clear = sum(p == 1 and {a, b} == {'172.20.1.9', '172.20.2.9'} for p, a, b in traffic)
        sa = self.call('R2', 'sa')[1]
        if '2 packets transmitted, 2 packets received, 0% packet loss' not in ping:
            raise RuntimeError(ping)
        if policy['vpn'] == 'up':
            if not (esp >= 4 and clear == 0 and 'INSTALLED' in sa):
                raise RuntimeError(f'Encrypted WAN verification failed: ESP={esp}, ICMP={clear}, {sa}')
        elif clear < 4 or esp or 'INSTALLED' in sa:
            raise RuntimeError(f'Cleartext WAN verification failed: ESP={esp}, ICMP={clear}, {sa}')
        return {
            'time': time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime()),
            'firewall': {'pc10': pc10.splitlines()[-1], 'pc20': pc20.splitlines()[-1],
                         'counters': counters, 'vlans': vlan, 'responses': {'PC10': pc10, 'PC20': pc20}},
            'bgp': {'peer': '10.255.0.1', 'remoteAs': peer['remoteAs'], 'state': peer['state'],
                    'prefixes': received, 'raw': routing_output},
            'dns': {'portal': '172.16.0.10', 'games': 'NXDOMAIN' if grc else '172.16.0.10',
                    'raw': games, 'portal_raw': portal},
            'vpn': {'esp': esp, 'icmp': clear, 'peer': sa, 'ping': ping},
        }

    def refresh(self):
        self.report = None
        self.report = self.verify(self.policy)
        return self.state()

    def state(self):
        return {'engine': self.fleet.engine, 'ram': RAM, 'boot_ids': self.boots, 'links': LINKS,
                'policy': self.policy, 'saved_policy': self.saved_policy, 'report': self.report,
                'online': {name: guest.process.poll() is None for name, guest in self.fleet.nodes.items()}}

    def save(self):
        self.refresh()
        save_json(self.saved, self.policy)
        self.saved_policy = self.policy.copy()
        return self.state()
