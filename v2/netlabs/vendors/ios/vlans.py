"""VLAN lists as IOS reads and writes them: 1,3,10-20."""

from __future__ import annotations

from ...cli.grammar import is_number


def parse_vlans(text: str, low: int = 1, high: int = 4094) -> list[int] | None:
    """The VLANs TEXT names, in order; None when IOS would refuse it."""
    found: set[int] = set()
    for part in text.split(','):
        first, dash, last = part.partition('-')
        if not is_number(first) or (dash and not is_number(last)):
            return None
        start = int(first)
        end = int(last) if dash else start
        if not low <= start <= end <= high:
            return None
        found.update(range(start, end + 1))
    return sorted(found)


def format_vlans(vlans) -> str:
    """1,3,10-20: three VLANs or more in a row are written as a range, as IOS does."""
    ordered = sorted(vlans)
    parts = []
    index = 0
    while index < len(ordered):
        end = index
        while end + 1 < len(ordered) and ordered[end + 1] == ordered[end] + 1:
            end += 1
        if end - index >= 2:
            parts.append(f'{ordered[index]}-{ordered[end]}')
            index = end + 1
        else:
            parts.append(str(ordered[index]))
            index += 1
    return ','.join(parts)
