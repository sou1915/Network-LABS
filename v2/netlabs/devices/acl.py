"""IP access lists. A standard list (numbered 1-99 and 1300-1999) matches a packet's source
address; an extended one (100-199 and 2000-2699) its protocol, both addresses, and its UDP or
TCP ports or its ICMP message.

An entry matches the bits of an address where its wildcard has zeros. As IOS does, the
address is kept with the wildcard's bits cleared, and the entries are numbered 10, 20, 30...
The first entry that matches decides; a packet no entry matches is denied (the implicit deny
at the end of every list). A remark goes with the entry typed after it; a second remark before
that entry replaces the first (a real IOS 15.4 router does so, see docs/FIDELITY.md).

`ip access-group` puts a list on an interface, for what comes in or goes out (AccessGroups).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from ipaddress import IPv4Address

from ..net.packets import TCP_ACK, TCP_RST, Icmp, Ipv4, tcp_flags, transport_ports

HOST = IPv4Address('0.0.0.0')  # the wildcard of a single host
ANY = IPv4Address('255.255.255.255')  # the wildcard of `any`
STEP = 10  # IOS numbers the entries 10, 20, 30...
ALL_BITS = 0xFFFFFFFF


def is_standard(number: int) -> bool:
    return 1 <= number <= 99 or 1300 <= number <= 1999


def is_extended(number: int) -> bool:
    return 100 <= number <= 199 or 2000 <= number <= 2699


def covers(address: IPv4Address, wildcard: IPv4Address, ip: IPv4Address) -> bool:
    """Whether IP has ADDRESS's bits where WILDCARD has zeros."""
    keep = ~int(wildcard) & ALL_BITS
    return int(ip) & keep == int(address)


@dataclass
class AclEntry:
    """An entry of a standard list: the source addresses it matches."""

    sequence: int
    permit: bool
    address: IPv4Address  # with the wildcard's bits cleared
    wildcard: IPv4Address
    remark: str | None = None  # the remark typed before this entry
    matches: int = 0

    def covers(self, ip: IPv4Address) -> bool:
        return covers(self.address, self.wildcard, ip)

    def contains(self, address: IPv4Address, wildcard: IPv4Address) -> bool:
        """Whether this entry matches every address that ADDRESS and WILDCARD match."""
        return int(wildcard) & ~int(self.wildcard) == 0 and self.covers(address)

    def applies_to(self, packet: Ipv4) -> bool:
        return self.covers(packet.src)


@dataclass(frozen=True)
class Ports:
    """`eq`, `neq`, `lt`, `gt` or `range`: the UDP or TCP ports an extended entry matches."""

    op: str
    low: int
    high: int | None = None  # `range` only

    def match(self, port: int) -> bool:
        if self.op == 'eq':
            return port == self.low
        if self.op == 'neq':
            return port != self.low
        if self.op == 'lt':
            return port < self.low
        if self.op == 'gt':
            return port > self.low
        return self.low <= port <= self.high


@dataclass
class ExtendedEntry:
    """An entry of an extended list. PROTOCOL None is `ip`: every protocol."""

    sequence: int
    permit: bool
    protocol: int | None
    src: IPv4Address  # with the wildcard's bits cleared
    src_wild: IPv4Address
    dst: IPv4Address
    dst_wild: IPv4Address
    sports: Ports | None = None
    dports: Ports | None = None
    icmp: tuple[int, int | None] | None = None  # message type and code (None: any code)
    icmp_name: str | None = None  # the ICMP message as typed by name (`echo`)
    established: bool = False  # TCP only: packets with ACK or RST
    remark: str | None = None
    matches: int = 0

    def same_rule(self, other: ExtendedEntry) -> bool:
        """Whether OTHER says exactly what this entry says (its number and counter aside)."""
        mine = (self.permit, self.protocol, self.src, self.src_wild, self.dst, self.dst_wild,
                self.sports, self.dports, self.icmp, self.icmp_name, self.established)
        return mine == (other.permit, other.protocol, other.src, other.src_wild, other.dst,
                        other.dst_wild, other.sports, other.dports, other.icmp,
                        other.icmp_name, other.established)

    def applies_to(self, packet: Ipv4) -> bool:
        if self.protocol is not None and packet.proto != self.protocol:
            return False
        if not covers(self.src, self.src_wild, packet.src):
            return False
        if not covers(self.dst, self.dst_wild, packet.dst):
            return False
        payload = packet.payload
        if self.sports or self.dports or self.established:
            ports = transport_ports(packet)
            if ports is None:
                return False
            if self.established and not tcp_flags(packet) & (TCP_ACK | TCP_RST):
                return False
            if self.sports and not self.sports.match(ports[0]):
                return False
            if self.dports and not self.dports.match(ports[1]):
                return False
        if self.icmp is not None:
            kind, code = self.icmp
            if not isinstance(payload, Icmp) or payload.type != kind:
                return False
            if code is not None and payload.code != code:
                return False
        return True


@dataclass
class AccessList:
    """What both kinds of lists share: entries tried in order, their counters, and a remark
    waiting for the next entry."""

    name: str
    entries: list = field(default_factory=list)
    remark: str | None = None  # typed after the last entry: it goes with the next one

    kind = ''

    def next_sequence(self) -> int:
        return (self.entries[-1].sequence if self.entries else 0) + STEP

    def admits(self, packet: Ipv4) -> bool:
        """Whether the list permits PACKET; the entry that decides counts a match."""
        for entry in self.entries:
            if entry.applies_to(packet):
                entry.matches += 1
                return entry.permit
        return False

    def clear_counters(self) -> None:
        for entry in self.entries:
            entry.matches = 0


@dataclass
class StandardAcl(AccessList):
    kind = 'standard'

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
        entry = AclEntry(self.next_sequence(), permit, masked(address, wildcard), wildcard,
                         self.remark)
        self.remark = None
        self.entries.append(entry)
        return entry


@dataclass
class ExtendedAcl(AccessList):
    kind = 'extended'

    def add(self, entry: ExtendedEntry) -> ExtendedEntry | None:
        """ENTRY at the end, numbered, with the remark typed before it; None when the list
        already has the same entry (it is not added twice)."""
        entry.src = masked(entry.src, entry.src_wild)
        entry.dst = masked(entry.dst, entry.dst_wild)
        if any(old.same_rule(entry) for old in self.entries):
            return None
        entry.sequence = self.next_sequence()
        entry.remark, self.remark = self.remark, None
        self.entries.append(entry)
        return entry


class AccessGroups:
    """`ip access-group`: the list each interface applies to the packets that come in by it
    and to those it forwards out of it."""

    def __init__(self, lists: dict[str, AccessList]) -> None:
        self.lists = lists
        self.bound: dict[tuple[str, str], str] = {}  # (interface, 'in' or 'out') -> list

    def refusing(self, packet: Ipv4, interface: str, direction: str) -> AccessList | None:
        """The list that denies PACKET there, or None when it may pass. A list that does not
        exist lets every packet pass, as on a real router."""
        name = self.bound.get((interface, direction))
        acl = None if name is None else self.lists.get(name)
        if acl is None or acl.admits(packet):
            return None
        return acl

    def forget(self, interface: str) -> None:
        for direction in ('in', 'out'):
            self.bound.pop((interface, direction), None)


def masked(address: IPv4Address, wildcard: IPv4Address) -> IPv4Address:
    """ADDRESS with the bits WILDCARD ignores cleared, as IOS keeps it."""
    return IPv4Address(int(address) & ~int(wildcard) & ALL_BITS)
