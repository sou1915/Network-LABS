"""RIP on router micro-VMs, from the IOS lines « router rip / version / network / passive-interface », run by BIRD 2
(and from Huawei VRP's « rip N / version / network / silent-interface », the same process; MikroTik RouterOS's « /routing
rip network » and « interface » entries, routeros_store).

As on IOS, « network A.B.C.D » is classful: RIP runs on every port whose address is in that class A, B or C network, and
announces those ports' networks. A passive (VRP: silent) interface is announced but sends no updates (it still
listens). Version 2 unless « version 1 » is set (then broadcast, as RIPv1), for both brands: a real IOS or VRP sends
RIP-1 until told otherwise, the lab keeps every router on one version so that they all hear each other. RIP and OSPF
share the guest's BIRD, so a router runs one of the two. The guest agent writes BIRD's configuration from the typed
process (guest_process); the network model computes the same routes by hop count (rip_routes in network_model).
"""
import ipaddress
import re

from . import ios_store


def classful(address):
    first = int(str(address).split('.')[0])
    length = 8 if first < 128 else 16 if first < 192 else 24
    return ipaddress.IPv4Network(f'{address}/{length}', strict=False)


def _block(node):
    """The RIP process's lines: IOS's « router rip », VRP's « rip N » (one per router)."""
    if not node.get('cli_config'):
        return None
    return next((b for b in ios_store.config(node)['blocks'] if re.fullmatch(r'router rip|rip \d+', b['header'])), None)


def process(node):
    """{'router_id', 'version', 'interfaces': [{'port', 'passive'}]} when RIP runs on at least one port, else None."""
    if node.get('role') != 'router' or node.get('runtime') != 'firecracker':
        return None
    from .vendor_config import dialect
    if node.get('cli_config') and dialect(node) == 'routeros':
        from .routeros_store import rip_process
        return rip_process(node)
    block = _block(node)
    if block is None:
        return None
    from .vendor_config import _port
    networks, passive, version = [], set(), 2
    for line in block['lines']:
        words = line.lower().split()
        if words[:1] == ['network'] and len(words) == 2:
            networks.append(classful(words[1]))
        elif words[:1] in (['passive-interface'], ['silent-interface']) and len(words) == 2:
            try:
                passive.add(_port(node, words[1]))
            except ValueError:
                pass
        elif words[:1] == ['version'] and len(words) == 2:
            version = int(words[1])
    ports = []
    for port, address in node['interfaces'].items():
        if address and any(ipaddress.IPv4Interface(address).ip in network for network in networks):
            ports.append({'port': port, 'passive': port in passive})
    if not ports:
        return None
    addresses = [ipaddress.IPv4Interface(a).ip for a in node['interfaces'].values() if a]
    return {'router_id': str(max(addresses)), 'version': version, 'interfaces': ports}


def validate(node):
    from .vendor_config import dialect
    typed = _block(node) is not None or dialect(node) == 'routeros' and process(node) is not None
    if typed and node.get('ospf'):
        raise ValueError('RIP et OSPF sur le même routeur : pas encore (un seul démon BIRD par micro-VM).')


def guest_process(node):
    return process(node)
