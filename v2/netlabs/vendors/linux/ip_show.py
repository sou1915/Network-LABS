"""What `ip` prints (iproute2 6.1, as captured in tests/fixtures/linux_ubuntu.json).

Every line of `ip route` and `ip neigh` ends with a space; `-br` prints the name and the
state in columns of 16 and 14. The card is enp1s0 (index 2), after lo; its queue discipline
is fq_codel (net.core.default_qdisc, set by Ubuntu's sysctl files). IPv6 is not simulated:
the lines a real system prints for it (fe80::, ::1) are missing.
"""

from __future__ import annotations

from dataclasses import dataclass
from ipaddress import IPv4Interface

LOOPBACK = IPv4Interface('127.0.0.1/8')
LOOPBACK_MAC = '00:00:00:00:00:00'
BROADCAST_MAC = 'ff:ff:ff:ff:ff:ff'


@dataclass
class Link:
    index: int
    name: str
    flags: str
    mtu: int
    qdisc: str
    state: str
    kind: str  # link/ether or link/loopback
    mac: str
    addresses: list  # (interface, extra words, lifetimes)


def links(device) -> list[Link]:
    """lo and the card, as the kernel lists them."""
    card = device.nic.name
    lo = Link(1, 'lo', 'LOOPBACK,UP,LOWER_UP', 65536, 'noqueue', 'UNKNOWN', 'link/loopback',
              LOOPBACK_MAC, [(LOOPBACK, 'scope host lo', 'forever')])
    if not device.admin_up:
        flags, state = 'BROADCAST,MULTICAST', 'DOWN'
    elif not device.nic.is_up:
        flags, state = 'NO-CARRIER,BROADCAST,MULTICAST,UP', 'DOWN'
    else:
        flags, state = 'BROADCAST,MULTICAST,UP,LOWER_UP', 'UP'
    rows = []
    left = device.lease_left()
    for address in device.addresses:
        words = []
        if address.metric:
            words.append(f'metric {address.metric}')
        if address.broadcast:
            words.append(f'brd {address.interface.network.broadcast_address}')
        words.append('scope global')
        lifetime = 'forever'
        if address.origin == 'dhcp' and left is not None:
            words.append('dynamic')
            lifetime = f'{left}sec'
        rows.append((address.interface, ' '.join(words + [card]), lifetime))
    nic = Link(2, card, flags, 1500, 'fq_codel', state, 'link/ether',
               device.nic.mac.colon(), rows)
    return [lo, nic]


def find(device, name: str) -> Link | None:
    return next((link for link in links(device) if link.name == name), None)


def head(link: Link, mode: bool = False) -> str:
    """The first line of a link: `ip link` adds "mode DEFAULT"."""
    mode_words = ' mode DEFAULT' if mode else ''
    return (f'{link.index}: {link.name}: <{link.flags}> mtu {link.mtu} qdisc {link.qdisc} '
            f'state {link.state}{mode_words} group default qlen 1000')


def address_lines(chosen: list[Link], inet_only: bool, brief: bool) -> list[str]:
    if brief:
        return [_brief(link) + ''.join(f'{address.with_prefixlen} '
                                       for address, _, _ in link.addresses)
                for link in chosen if not inet_only or link.addresses]
    lines = []
    for link in chosen:
        if inet_only and not link.addresses:
            continue
        lines.append(head(link))
        if not inet_only:
            lines.append(f'    {link.kind} {link.mac} brd {_brd(link)}')
        for address, words, lifetime in link.addresses:
            lines.append(f'    inet {address.with_prefixlen} {words}')
            lines.append(f'       valid_lft {lifetime} preferred_lft {lifetime}')
    return lines


def link_lines(chosen: list[Link], brief: bool) -> list[str]:
    if brief:
        return [f'{_brief(link)}{link.mac} <{link.flags}> ' for link in chosen]
    lines = []
    for link in chosen:
        lines += [head(link, mode=True), f'    {link.kind} {link.mac} brd {_brd(link)}']
    return lines


def _brief(link: Link) -> str:
    return f'{link.name:<16} {link.state:<14} '


def _brd(link: Link) -> str:
    return LOOPBACK_MAC if link.kind == 'link/loopback' else BROADCAST_MAC


def route_line(route, card: str) -> str:
    network = route.network
    words = ['default' if network.prefixlen == 0 else
             str(network.network_address) if network.prefixlen == 32 else str(network)]
    if route.gateway is not None:
        words.append(f'via {route.gateway}')
    words.append(f'dev {card}')
    if route.proto != 'boot':
        words.append(f'proto {route.proto}')
    if route.scope == 'link':
        words.append('scope link')
    if route.src is not None:
        words.append(f'src {route.src}')
    if route.metric:
        words.append(f'metric {route.metric}')
    return ' '.join(words) + ' '


def neighbour_line(address, mac, state: str, card: str, with_device: bool) -> str:
    words = [str(address)]
    if with_device:
        words.append(f'dev {card}')
    if mac is not None:
        words.append(f'lladdr {mac.colon()}')
    words.append(state)
    return ' '.join(words) + ' '
