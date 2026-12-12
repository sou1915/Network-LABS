"""Standard IP access lists on an IOS router: access-list, show access-lists, clear counters.

The texts are a real router's (docs/FIDELITY.md gives the captures): `show access-lists`
writes « 10 permit 192.168.1.0, wildcard bits 0.0.0.255 (4 matches) », the running-config
« access-list 1 permit 192.168.1.0 0.0.0.255 », both with `deny` padded to `permit`'s width.
"""

from __future__ import annotations

from ipaddress import IPv4Address

from ...cli.reply import fail
from ...devices.acl import ANY, HOST, AclEntry, StandardAcl
from .handlers import command
from .text import lab_line

COVERED = ("% Access rule can't be configured at higher sequence num as it is part of the "
           'existing rule at sequence num {sequence}')
REMARK_LIMIT = 100  # « Comment up to 100 characters »


# ---- configuration ----

@command
def access_list(session, parsed):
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
def access_list_remark(session, parsed):
    text = parsed.args['text']
    if len(text) > REMARK_LIMIT:
        return fail(lab_line('acl_remark', limit=REMARK_LIMIT))
    _acl(session, parsed).remark = text


def _acl(session, parsed) -> StandardAcl:
    name = str(parsed.args['number'])
    return session.device.acls.setdefault(name, StandardAcl(name))


@command
def no_access_list(session, parsed):
    """`no access-list 10 …` deletes all of list 10, as on a real router."""
    session.device.acls.pop(str(parsed.args['number']), None)


# ---- show and clear ----

@command
def show_access_lists(session, parsed):
    lines = []
    for acl in _chosen(session, parsed):
        lines.append(f'Standard IP access list {acl.name}')
        for entry in acl.entries:
            lines.append(f'    {entry.sequence} {_action(entry)} {_source(entry, True)}'
                         + _matches(entry.matches))
    return '\n'.join(lines)


@command
def clear_access_list_counters(session, parsed):
    for acl in _chosen(session, parsed):
        acl.clear_counters()


def _chosen(session, parsed) -> list[StandardAcl]:
    """The lists in number order, or the one the command names."""
    wanted = parsed.args.get('number', parsed.args.get('name'))
    acls = sorted(session.device.acls.values(), key=lambda acl: int(acl.name))
    return [acl for acl in acls if wanted is None or acl.name == str(wanted)]


def _matches(count: int) -> str:
    if count == 0:
        return ''
    return f' ({count} match)' if count == 1 else f' ({count} matches)'


# ---- the words of an entry ----

def _action(entry: AclEntry) -> str:
    return f'{"permit" if entry.permit else "deny":<6}'


def _source(entry: AclEntry, shown: bool) -> str:
    """`any`, a host's address alone, or the address and its wildcard (SHOWN: as `show
    access-lists` writes them, else as the running-config does)."""
    if entry.wildcard == ANY:
        return 'any'
    if entry.wildcard == HOST:
        return str(entry.address)
    between = ', wildcard bits ' if shown else ' '
    return f'{entry.address}{between}{entry.wildcard}'


def config_lines(device) -> list[str]:
    """The `access-list` lines of the running-config, list after list."""
    lines = []
    for acl in sorted(getattr(device, 'acls', {}).values(), key=lambda acl: int(acl.name)):
        start = f'access-list {acl.name}'
        for entry in acl.entries:
            if entry.remark is not None:
                lines.append(f'{start} remark {entry.remark}')
            lines.append(f'{start} {_action(entry)} {_source(entry, False)}')
        if acl.remark is not None:
            lines.append(f'{start} remark {acl.remark}')
    return lines
