"""ipconfig, arp -a and the small commands of a Windows PC."""

from __future__ import annotations

from ipaddress import IPv4Address

from ...cli.grammar import is_ipv4
from ...cli.reply import Reply
from ...net.mac import Mac
from .text import field, lab_line

ADAPTER = 'Ethernet'  # the name Windows gives a PC's first wired card
DESCRIPTION = 'Realtek PCIe GbE Family Controller'
INTERFACE_INDEX = 2  # the loopback pseudo-interface is 1

# Groups Windows joins as it starts (IGMP, mDNS, LLMNR, SSDP), shown as static entries.
GROUPS = tuple(IPv4Address(group) for group in (
    '224.0.0.22', '224.0.0.251', '224.0.0.252', '239.255.255.250'))
BROADCAST = IPv4Address('255.255.255.255')


def lab(key: str, **values) -> Reply:
    """What the lab says of something it does not simulate (in French, whatever the PC's
    language)."""
    return Reply(lab_line(key, **values) + '\n', failed=True)


def _options(args: list[str]) -> list[str]:
    """`/all`, `-all` and `/ALL` are one option to Windows."""
    return ['/' + arg[1:].lower() if arg[:1] in '/-' else arg.lower() for arg in args]


# ---- ipconfig ----

def ipconfig(session, args):
    options = _options(args)
    if options not in ([], ['/all']):
        return lab('ipconfig')
    return Reply(ipconfig_text(session, full=bool(options)) + '\n')


def ipconfig_text(session, full: bool) -> str:
    text, language, device = session.text, session.language, session.device

    def line(key: str, value: str = '') -> str:
        return field(language, key, value)

    lines = ['', text['ip_configuration'], '']
    if full:
        lines += [line('host', device.hostname), line('primary_suffix'),
                  line('node_type', text['hybrid']), line('routing', text['no']),
                  line('wins', text['no'])]
    lines += ['', text['adapter'].format(name=ADAPTER), '']
    card = [line('description', DESCRIPTION), line('physical', device.nic.mac.windows()),
            line('dhcp', text['no']), line('autoconfig', text['yes'])] if full else []
    if not device.nic.is_up:
        lines += [line('media', text['disconnected']), line('suffix')] + card
        return '\n'.join(lines)
    lines += [line('suffix')] + card
    address = device.address
    if address is not None:
        preferred = text['preferred'] if full else ''
        lines += [line('ipv4', f'{address.ip}{preferred}'), line('mask', str(address.netmask))]
    gateway = device.gateway
    lines.append(line('gateway', str(gateway) if gateway is not None else ''))
    if full and device.dns is not None:
        lines.append(line('dns', str(device.dns)))
    if full:
        lines.append(line('netbios', text['enabled']))
    return '\n'.join(lines)


# ---- arp -a ----

def arp(session, args):
    options = _options(args)
    if not options or options[0] not in ('/a', '/g') or len(options) > 2:
        return lab('arp')
    wanted = None
    if len(options) == 2:
        if not is_ipv4(args[1]):
            return lab('not_ipv4', word=args[1])
        wanted = IPv4Address(args[1])
    text = session.text
    rows = arp_rows(session.device, text)
    if wanted is not None:
        rows = [row for row in rows if row[0] == wanted]
    if not rows:
        return Reply(text['no_arp'] + '\n')
    address = session.device.address.ip
    lines = ['', text['interface'].format(address=address, index=INTERFACE_INDEX)]
    internet, physical, kind = text['arp_heads']
    lines.append(f'  {internet:<22}{physical:<22}{kind}')
    lines += [f'  {str(ip):<22}{mac:<22}{entry}' for ip, mac, entry in rows]
    return Reply('\n'.join(lines) + '\n')


def arp_rows(device, text) -> list[tuple[IPv4Address, str, str]]:
    """(address, MAC, type) of each entry, sorted by address; none while the card is down or
    has no address, as Windows then lists no interface."""
    address = device.address
    if address is None or not device.nic.is_up:
        return []
    rows = [(entry.ip, _mac(entry.mac), text['dynamic'])
            for entry in device.stack.arp if entry.mac is not None]
    statics = list(GROUPS) + [BROADCAST]
    if address.network.prefixlen <= 30:
        statics.append(address.network.broadcast_address)
    for ip in statics:
        rows.append((ip, _mac(_group_mac(ip)), text['static']))
    return sorted(rows)


def _group_mac(ip: IPv4Address) -> Mac:
    """ff-ff-ff-ff-ff-ff for a broadcast, 01-00-5e and the low 23 bits for a group."""
    if not ip.is_multicast:
        return Mac((1 << 48) - 1)
    return Mac(0x01005E000000 | int(ip) & 0x7FFFFF)


def _mac(mac: Mac) -> str:
    return mac.windows().lower()  # arp -a writes MAC addresses in lower case


# ---- small commands ----

def hostname(session, args):
    if args:
        return lab('hostname')
    return Reply(session.device.hostname + '\n')


def ver(session, args):
    return Reply('\n' + session.text['version'] + '\n')


def cls(session, args):
    return Reply(clear=True)


def exit_window(session, args):
    session.close()
    return Reply(closed=True)


def help_text(session, args):
    return lab('help')
