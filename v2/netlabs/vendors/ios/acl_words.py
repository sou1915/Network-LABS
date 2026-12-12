"""The words of an access list, as `show access-lists` and the running-config write them
(docs/FIDELITY.md gives the captures). Apart from the commands: the running-config uses
them, and must not import the command handlers (they import the running-config).

A standard entry shows a host's address alone and « , wildcard bits » before a wildcard; an
extended one writes `host` and the bare wildcard, and names the protocol and the ports it
knows (« tcp any host 10.1.1.1 eq www »). `deny` is padded to `permit`'s width everywhere but
in the extended lines of `show access-lists`.
"""

from __future__ import annotations

from ...devices.acl import ANY, HOST, AclEntry, ExtendedEntry
from .acl_names import port_word, protocol_word


def action(entry, padded: bool = True) -> str:
    """`permit`, or `deny` (padded to `permit`'s width when PADDED)."""
    word = 'permit' if entry.permit else 'deny'
    return f'{word:<6}' if padded else word


def source(entry: AclEntry, shown: bool) -> str:
    """`any`, a host's address alone, or the address and its wildcard (SHOWN: as `show
    access-lists` writes them, else as the running-config does)."""
    if entry.wildcard == ANY:
        return 'any'
    if entry.wildcard == HOST:
        return str(entry.address)
    between = ', wildcard bits ' if shown else ' '
    return f'{entry.address}{between}{entry.wildcard}'


def _address(address, wildcard) -> str:
    if wildcard == ANY:
        return 'any'
    if wildcard == HOST:
        return f'host {address}'
    return f'{address} {wildcard}'


def _ports(ports, protocol: int, xe: bool) -> list[str]:
    if ports is None:
        return []
    high = [] if ports.high is None else [port_word(ports.high, protocol, xe)]
    return [ports.op, port_word(ports.low, protocol, xe)] + high


def rule(entry: ExtendedEntry, xe: bool = False) -> str:
    """What follows permit or deny in an extended list."""
    words = [protocol_word(entry.protocol), _address(entry.src, entry.src_wild)]
    words += _ports(entry.sports, entry.protocol, xe)
    words.append(_address(entry.dst, entry.dst_wild))
    words += _ports(entry.dports, entry.protocol, xe)
    if entry.icmp_name is not None:
        words.append(entry.icmp_name)
    elif entry.icmp is not None:
        kind, code = entry.icmp
        words += [str(kind)] + ([] if code is None else [str(code)])
    if entry.established:
        words.append('established')
    return ' '.join(words)


def shown(entry, xe: bool = False) -> str:
    """An entry as `show access-lists` writes it, after its number."""
    if isinstance(entry, ExtendedEntry):
        return f'{entry.sequence} {action(entry, padded=False)} {rule(entry, xe)}'
    return f'{entry.sequence} {action(entry)} {source(entry, True)}'


def config_lines(device) -> list[str]:
    """The `access-list` lines of the running-config, list after list."""
    xe = getattr(device.model, 'xe', False)
    lines = []
    for acl in sorted(getattr(device, 'acls', {}).values(), key=lambda acl: int(acl.name)):
        start = f'access-list {acl.name}'
        for entry in acl.entries:
            if entry.remark is not None:
                lines.append(f'{start} remark {entry.remark}')
            words = rule(entry, xe) if isinstance(entry, ExtendedEntry) else source(entry, False)
            lines.append(f'{start} {action(entry)} {words}')
        if acl.remark is not None:
            lines.append(f'{start} remark {acl.remark}')
    return lines


def group_lines(device, name: str) -> list[str]:
    """` ip access-group 1 in`, then the outbound one, in an interface's block."""
    groups = getattr(device, 'access_groups', None)
    if groups is None:
        return []
    return [f' ip access-group {groups.bound[(name, direction)]} {direction}'
            for direction in ('in', 'out') if (name, direction) in groups.bound]
