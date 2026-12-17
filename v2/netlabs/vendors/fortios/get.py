"""get: what the FortiGate is doing (its status, its routing table, its ARP table).

The layouts are those of Fortinet's own examples (FortiOS Administration Guide)."""

from __future__ import annotations

import hashlib

from ...cli.reply import Reply
from ...devices import routing
from .commands import lab
from .text import TEXTS
from .words import expand, parse_error

BUILD = 2662  # FortiOS 7.4.4 (its Release Notes)
CODES = """Codes: K - kernel, C - connected, S - static, R - RIP, B - BGP
       O - OSPF, IA - OSPF inter area
       N1 - OSPF NSSA external type 1, N2 - OSPF NSSA external type 2
       E1 - OSPF external type 1, E2 - OSPF external type 2
       i - IS-IS, L1 - IS-IS level-1, L2 - IS-IS level-2, ia - IS-IS inter area
       * - candidate default
"""
SOURCES = {routing.CONNECTED: 'C', routing.STATIC: 'S', routing.OSPF: 'O'}


def run(session, words: list[str]) -> Reply:
    if not words:
        return parse_error('get')
    first = expand(words[0], ('system', 'router'))
    if first is None:
        return lab(TEXTS['command'].format(command=f'get {words[0]}'))
    rest = words[1:]
    if first == 'system':
        second = expand(rest[0], ('status', 'arp')) if rest else None
        if second == 'status' and len(rest) == 1:
            return Reply(status(session.system))
        if second == 'arp' and len(rest) == 1:
            return Reply(arp(session.device))
        return lab(TEXTS['command'].format(command='get system ' + ' '.join(rest)))
    wanted = ('info', 'routing-table', 'all')
    if len(rest) == 3 and all(expand(word, (want,)) for word, want in zip(rest, wanted)):
        return Reply(routes(session.device))
    return lab(TEXTS['get-router'].format(rest=' '.join(rest)))


def serial(device) -> str:
    """The lab's own serial number for this FortiGate-VM (an evaluation VM's begin FGVMEV)."""
    digest = hashlib.sha256(device.name.encode()).hexdigest().upper()
    return 'FGVMEV' + digest[:10]


def status(system) -> str:
    device = system.device
    now = system.now()
    return '\n'.join([
        f'Version: {device.model.hostname} v{system.version},build{BUILD},240514 (GA.F)',
        f'Serial-Number: {serial(device)}',
        f'Hostname: {device.hostname}',
        'Operation Mode: NAT',
        'Current virtual domain: root',
        'Virtual domains status: 1 in NAT mode, 0 in TP mode',
        'Virtual domain configuration: disable',
        'FIPS-CC mode: disable',
        'Current HA mode: standalone',
        f'Branch point: {BUILD}',
        'Release Version Information: GA',
        f'System time: {now:%a %b} {now.day:>2} {now:%H:%M:%S %Y}',
    ])


def routes(device) -> str:
    """get router info routing-table all."""
    lines = [CODES, 'Routing table for VRF=0']
    for network, group in _by_network(device.stack.table):
        first = group[0]
        code = SOURCES.get(first.source, 'K')
        if network == routing.DEFAULT_NETWORK:
            code += '*'
        lead = f'{code:<8}{network} '
        for index, route in enumerate(group):
            prefix = lead if index == 0 else ' ' * len(lead)
            lines.append(prefix + _route_text(route))
    return '\n'.join(lines)


def _by_network(table) -> list:
    groups: dict = {}
    for route in table:
        if route.source == routing.LOCAL:
            continue
        groups.setdefault(route.network, []).append(route)
    return list(groups.items())


def _route_text(route) -> str:
    if route.source == routing.CONNECTED:
        return f'is directly connected, {route.interface}'
    if route.next_hop is None:
        return f'[{route.distance}/{route.metric}] is directly connected, {route.interface}'
    return f'[{route.distance}/{route.metric}] via {route.next_hop}, {route.interface}'


def arp(device) -> str:
    """get system arp: the addresses ARP resolved, and how many minutes ago."""
    now = device.clock.now
    lines = ['Address           Age(min)   Hardware Addr      Interface']
    for entry in device.stack.arp:
        if entry.mac is None:
            continue
        age = (now - entry.learned) // (60 * 1_000_000)
        lines.append(f'{str(entry.ip):<18}{age:<11}{entry.mac} {entry.interface}')
    return '\n'.join(lines)
