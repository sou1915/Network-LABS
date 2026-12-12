"""IP access lists on an IOS router: access-list (standard and extended), ip access-group,
show access-lists, clear counters.

The texts are a real router's (docs/FIDELITY.md gives the captures): `show access-lists`
writes « 10 permit 192.168.1.0, wildcard bits 0.0.0.255 (4 matches) » for a standard list and
« 20 permit tcp any any eq www (203 matches) » for an extended one.
"""

from __future__ import annotations

from ipaddress import IPv4Address

from ...cli.reply import fail
from ...devices.acl import ANY, HOST, ExtendedAcl, ExtendedEntry, Ports, StandardAcl
from .acl_names import icmp_message, port_number, protocol_number
from .acl_words import shown
from .handlers import command
from .text import lab_line

COVERED = ("% Access rule can't be configured at higher sequence num as it is part of the "
           'existing rule at sequence num {sequence}')
REMARK_LIMIT = 100  # « Comment up to 100 characters »


# ---- configuration ----

@command
def access_list(session, parsed):
    """An entry of a standard list."""
    if 'any' in parsed.keywords:
        address, wildcard = IPv4Address(0), ANY
    elif 'host' in parsed.keywords:
        address, wildcard = parsed.args['host'], HOST
    else:
        address, wildcard = parsed.args['address'], parsed.args.get('wildcard', HOST)
    acl = _acl(session, parsed)
    covering = acl.covering(address, wildcard)
    if covering is not None:
        return fail(COVERED.format(sequence=covering.sequence))
    acl.add('permit' in parsed.keywords, address, wildcard)


@command
def access_list_extended(session, parsed):
    """An entry of an extended list: « access-list 101 permit tcp any host 10.1.1.1 eq 80 »."""
    args = parsed.args
    sides = {}
    for side in ('src', 'dst'):
        found = _side(args, side)
        if isinstance(found, str):
            return fail(lab_line('hostname', name=found))
        sides[side] = found
    protocol = protocol_number(args['protocol'])
    xe = session.device.model.xe
    icmp = (args['icmp_type'], args.get('icmp_code')) if 'icmp_type' in args else None
    if 'icmp_name' in args:
        icmp = icmp_message(args['icmp_name'])
    entry = ExtendedEntry(0, args['verb'] == 'permit', protocol, *sides['src'], *sides['dst'],
                          sports=_ports(args, 's', protocol, xe),
                          dports=_ports(args, 'd', protocol, xe), icmp=icmp,
                          icmp_name=args.get('icmp_name'),
                          established='established' in args)
    _acl(session, parsed).add(entry)


def _side(args, side: str):
    """(address, wildcard) of the source or destination; a host name, which the lab does not
    resolve, comes back alone."""
    if f'{side}_any' in args:
        return IPv4Address(0), ANY
    if f'{side}_host' in args:
        host = args[f'{side}_host']
        return (host, HOST) if isinstance(host, IPv4Address) else host
    return args[side], args[f'{side}_wild']


def _ports(args, side: str, protocol: int, xe: bool) -> Ports | None:
    op = args.get(f'{side}op')
    if op is None:
        return None
    low = port_number(args[f'{side}port'], protocol, xe)
    high = args.get(f'{side}port_high')
    return Ports(op, low, None if high is None else port_number(high, protocol, xe))


@command
def access_list_remark(session, parsed):
    text = parsed.args['text']
    if len(text) > REMARK_LIMIT:
        return fail(lab_line('acl_remark', limit=REMARK_LIMIT))
    _acl(session, parsed).remark = text


def _acl(session, parsed):
    number = parsed.args['number']
    kind = ExtendedAcl if 100 <= number <= 199 or 2000 <= number <= 2699 else StandardAcl
    return session.device.acls.setdefault(str(number), kind(str(number)))


@command
def no_access_list(session, parsed):
    """`no access-list 10 …` deletes all of list 10, as on a real router."""
    session.device.acls.pop(str(parsed.args['number']), None)


# ---- on an interface ----

@command
def ip_access_group(session, parsed):
    """One list per direction: a new `ip access-group … in` replaces the old one."""
    groups = session.device.access_groups
    groups.bound[(session.target, parsed.args['direction'])] = str(parsed.args['list'])


@command
def no_ip_access_group(session, parsed):
    session.device.access_groups.bound.pop((session.target, parsed.args['direction']), None)


# ---- show and clear ----

@command
def show_access_lists(session, parsed):
    lines = []
    xe = session.device.model.xe
    for acl in _chosen(session, parsed):
        lines.append(f'{acl.kind.capitalize()} IP access list {acl.name}')
        for entry in acl.entries:
            lines.append(f'    {shown(entry, xe)}{_matches(entry.matches)}')
    return '\n'.join(lines)


@command
def clear_access_list_counters(session, parsed):
    for acl in _chosen(session, parsed):
        acl.clear_counters()


def _chosen(session, parsed) -> list:
    """The lists in number order, or the one the command names."""
    wanted = parsed.args.get('number', parsed.args.get('name'))
    acls = sorted(session.device.acls.values(), key=lambda acl: int(acl.name))
    return [acl for acl in acls if wanted is None or acl.name == str(wanted)]


def _matches(count: int) -> str:
    if count == 0:
        return ''
    return f' ({count} match)' if count == 1 else f' ({count} matches)'
