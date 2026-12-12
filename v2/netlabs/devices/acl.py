"""Standard IP access lists (numbered 1-99 and 1300-1999): which source addresses match.

An entry matches the bits of an address where its wildcard has zeros. As IOS does, the
address is kept with the wildcard's bits cleared, and the entries are numbered 10, 20, 30...
A packet no entry matches is denied (the implicit deny at the end of every list).
A remark goes with the entry typed after it; a second remark before that entry replaces the
first (a real IOS 15.4 router does so, see docs/FIDELITY.md).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from ipaddress import IPv4Address

HOST = IPv4Address('0.0.0.0')  # the wildcard of a single host
ANY = IPv4Address('255.255.255.255')  # the wildcard of `any`
STEP = 10  # IOS numbers the entries 10, 20, 30...
ALL_BITS = 0xFFFFFFFF


def is_standard(number: int) -> bool:
    return 1 <= number <= 99 or 1300 <= number <= 1999


@dataclass
class AclEntry:
    sequence: int
    permit: bool
    address: IPv4Address  # with the wildcard's bits cleared
    wildcard: IPv4Address
    remark: str | None = None  # the remark typed before this entry
    matches: int = 0

    def covers(self, ip: IPv4Address) -> bool:
        keep = ~int(self.wildcard) & ALL_BITS
        return int(ip) & keep == int(self.address)

    def contains(self, address: IPv4Address, wildcard: IPv4Address) -> bool:
        """Whether this entry matches every address that ADDRESS and WILDCARD match."""
        return int(wildcard) & ~int(self.wildcard) == 0 and self.covers(address)


@dataclass
class StandardAcl:
    name: str
    entries: list[AclEntry] = field(default_factory=list)
    remark: str | None = None  # typed after the last entry: it goes with the next one

    def covering(self, address: IPv4Address, wildcard: IPv4Address) -> AclEntry | None:
        """The entry that already matches every address a new entry would match: IOS
        refuses such a new entry, which could never match."""
        address = masked(address, wildcard)
        for entry in self.entries:
            if entry.contains(address, wildcard):
                return entry
        return None

    def add(self, permit: bool, address: IPv4Address, wildcard: IPv4Address) -> AclEntry:
        """A new entry at the end, with the remark typed before it."""
        sequence = (self.entries[-1].sequence if self.entries else 0) + STEP
        entry = AclEntry(sequence, permit, masked(address, wildcard), wildcard, self.remark)
        self.remark = None
        self.entries.append(entry)
        return entry

    def permits(self, ip: IPv4Address) -> bool:
        """Whether the list permits source IP; the entry that decides counts a match."""
        for entry in self.entries:
            if entry.covers(ip):
                entry.matches += 1
                return entry.permit
        return False

    def clear_counters(self) -> None:
        for entry in self.entries:
            entry.matches = 0


def masked(address: IPv4Address, wildcard: IPv4Address) -> IPv4Address:
    """ADDRESS with the bits WILDCARD ignores cleared, as IOS keeps it."""
    return IPv4Address(int(address) & ~int(wildcard) & ALL_BITS)
