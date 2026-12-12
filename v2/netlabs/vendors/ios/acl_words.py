"""The words of a standard access list, as `show access-lists` and the running-config write
them (docs/FIDELITY.md gives the captures). Apart from the commands: the running-config uses
them, and must not import the command handlers (they import the running-config).
"""

from __future__ import annotations

from ...devices.acl import ANY, HOST, AclEntry


def action(entry: AclEntry) -> str:
    """`permit`, or `deny` padded to its width."""
    return f'{"permit" if entry.permit else "deny":<6}'


def source(entry: AclEntry, shown: bool) -> str:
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
            lines.append(f'{start} {action(entry)} {source(entry, False)}')
        if acl.remark is not None:
            lines.append(f'{start} remark {acl.remark}')
    return lines
