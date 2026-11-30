"""A point-to-point Ethernet extension on a lab-owned bridge, on each Linux host."""
import base64
import fcntl
import ipaddress
import json
import os
import re
import subprocess
import tempfile


def cmd(*words, data=None):
    result = subprocess.run(words, input=data, text=True, capture_output=True, timeout=10)
    if result.returncode:
        raise ValueError(result.stderr.strip() or f'{words[0]} failed')
    return result.stdout.strip()


def save(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        name = out.name
        try:
            out.write(data.encode())
            out.flush()
            os.replace(name, path)
        finally:
            if os.path.exists(name):
                os.unlink(name)


def identity(folder):
    with (folder / 'identity.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        key = folder / 'wireguard.key'
        if not key.exists():
            save(key, cmd('wg', 'genkey') + '\n')
        return cmd('wg', 'pubkey', data=key.read_text())


def config(side, bridge, address, peer_key, port):
    if side not in ('A', 'B') or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_.-]{0,14}', bridge):
        raise ValueError('Site ou nom du bridge invalide.')
    ip = ipaddress.IPv4Address(address)
    if ip.is_multicast or ip.is_unspecified or ip.is_loopback or ip.is_reserved or ip in ipaddress.ip_network('10.203.0.0/30'):
        raise ValueError('Adresse IPv4 du site distant invalide.')
    if not 1 <= port <= 65535:
        raise ValueError('Port UDP invalide.')
    decoded = base64.b64decode(peer_key, validate=True)
    if len(decoded) != 32 or not any(decoded) or base64.b64encode(decoded).decode() != peer_key:
        raise ValueError('Clé publique WireGuard invalide.')
    return dict(side=side, bridge=bridge, address=str(ip), peer_key=peer_key, port=port)


def addresses(c):
    return ('10.203.0.1', '10.203.0.2') if c['side'] == 'A' else ('10.203.0.2', '10.203.0.1')


def plan(c, folder):
    local, peer = addresses(c)
    return [
        ['ip', 'link', 'add', 'nl-wg', 'type', 'wireguard'],
        ['wg', 'set', 'nl-wg', 'listen-port', str(c['port']), 'private-key', str(folder / 'wireguard.key'),
         'peer', c['peer_key'], 'allowed-ips', peer + '/32', 'endpoint', f"{c['address']}:{c['port']}",
         'persistent-keepalive', '25'],
        ['ip', 'address', 'add', local + '/32', 'peer', peer + '/32', 'dev', 'nl-wg'],
        ['ip', 'link', 'set', 'nl-wg', 'mtu', '1420', 'up'],
        ['ip', 'link', 'add', 'nl-gre', 'type', 'gretap', 'local', local, 'remote', peer, 'dev', 'nl-wg'],
        ['ip', 'link', 'set', 'nl-gre', 'mtu', '1360', 'master', c['bridge']],
        ['ip', 'link', 'set', 'nl-gre', 'up']]


def links():
    return {link['ifname']: link for link in json.loads(cmd('ip', '-j', '-d', 'link', 'show'))}


def activate(folder, up):
    # Concurrent up/down commands share the same network namespace lock.
    import socket
    with socket.socket(socket.AF_UNIX) as lock:
        lock.bind('\0network-labs-integrations-wg')
        key = folder / 'wireguard.key'
        owner = 'network-labs:' + cmd('wg', 'pubkey', data=key.read_text())
        existing = links()
        names = ('nl-gre', 'nl-wg')
        if not up:
            if any(name in existing and existing[name].get('ifalias') != owner for name in names):
                raise ValueError('Interface existante appartenant à une autre configuration.')
            for name in names:
                if name in existing:
                    cmd('ip', 'link', 'del', name)
            return
        c = config(**json.loads((folder / 'tunnel.json').read_text()))
        if c['peer_key'] == owner.split(':', 1)[1]:
            raise ValueError('Les deux sites doivent avoir des clés différentes.')
        if existing.get(c['bridge'], {}).get('linkinfo', {}).get('info_kind') != 'bridge':
            raise ValueError('Démarrer le lab ou créer son bridge dédié avant le tunnel.')
        if any(name in existing for name in names):
            raise ValueError('Interface déjà présente. Arrêter le tunnel avant de le modifier.')
        added = []
        try:
            for command in plan(c, folder):
                cmd(*command)
                if command[:3] == ['ip', 'link', 'add']:
                    added.append(command[3])
                    cmd('ip', 'link', 'set', command[3], 'alias', owner)
        except BaseException:
            for name in reversed(added):
                cmd('ip', 'link', 'del', name)
            raise
