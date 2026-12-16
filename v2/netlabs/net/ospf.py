"""OSPF version 2 (RFC 2328): its packets and its link-state advertisements, as plain data.

An LSA is built from its fields; `checksum` is the one a real router computes over the same
bytes (the Fletcher checksum of RFC 2328, 12.1.7), and `size` its real length in bytes.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, replace
from functools import cached_property
from ipaddress import IPv4Address
from typing import Union

PROTO_OSPF = 89
ALL_SPF_ROUTERS = IPv4Address('224.0.0.5')
ALL_DR_ROUTERS = IPv4Address('224.0.0.6')
NO_ROUTER = IPv4Address('0.0.0.0')

HELLO, DBD, LSR, LSU, ACK = 1, 2, 3, 4, 5
PACKET_NAMES = {HELLO: 'Hello', DBD: 'DB Description', LSR: 'LS Request', LSU: 'LS Update',
                ACK: 'LS Acknowledge'}

ROUTER_LSA, NETWORK_LSA, SUMMARY_LSA, ASBR_SUMMARY_LSA, EXTERNAL_LSA = 1, 2, 3, 4, 5
POINT_TO_POINT, TRANSIT, STUB = 1, 2, 3  # router-LSA link types
ABR_BIT, ASBR_BIT = 0x01, 0x02  # router-LSA flags: B and E

OPTION_E, OPTION_L, OPTION_DC, OPTION_O = 0x02, 0x10, 0x20, 0x40
HELLO_OPTIONS = OPTION_L | OPTION_E  # what IOS sends: 0x12
DBD_OPTIONS = OPTION_O | OPTION_L | OPTION_E  # 0x52
LSA_OPTIONS = OPTION_DC | OPTION_E  # router, network and summary LSAs: 0x22
EXTERNAL_OPTIONS = OPTION_DC  # 0x20

INIT, MORE, MASTER = 0x04, 0x02, 0x01  # DBD flags

HEADER = 24  # the OSPF packet header
LLS = 12  # the link-local signalling block IOS adds to Hellos and DBDs (RFC 5613)
LSA_HEADER = 20
MAX_AGE = 3600  # seconds
MAX_AGE_DIFF = 900
REFRESH = 1800  # an LSA its router has not changed is sent again this often
INITIAL_SEQ = 0x80000001
MAX_SEQ = 0x7FFFFFFF
MTU = 1500
MAX_METRIC = 0xFFFFFF  # LSInfinity, for summary and external LSAs

Key = tuple  # (type, link state id, advertising router)


def fletcher(data: bytes, offset: int) -> int:
    """The ISO 8473 checksum of DATA, whose two bytes at OFFSET are the checksum (zero here):
    chosen so that the whole checks to zero (RFC 905, annex B)."""
    c0 = c1 = 0
    for byte in data:
        c0 = (c0 + byte) % 255
        c1 = (c1 + c0) % 255
    x = ((len(data) - offset - 1) * c0 - c1) % 255 or 255
    y = 510 - c0 - x
    if y > 255:
        y -= 255
    return x << 8 | y


def internet_checksum(data: bytes) -> int:
    """The Internet checksum (RFC 1071): the ones' complement of the ones' complement sum of
    DATA's 16-bit words."""
    if len(data) % 2:
        data += b'\0'
    total = sum(struct.unpack(f'!{len(data) // 2}H', data))
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return ~total & 0xFFFF


def _lls(options: int) -> bytes:
    """An LLS block (RFC 5613, 2.2) with one Extended Options TLV, its checksum computed."""
    block = struct.pack('!HHHHI', 0, LLS // 4, 1, 4, options)
    return struct.pack('!H', internet_checksum(block)) + block[2:]


IOS_LLS = _lls(0x1)  # Extended Options: LR, as IOS sends it ("LLS Options is 0x1 (LR)")


def signed(seq: int) -> int:
    """A sequence number as RFC 2328 compares them: a signed 32-bit number."""
    return seq - (1 << 32) if seq & 0x80000000 else seq


@dataclass(frozen=True)
class Link:
    """One link of a router-LSA."""

    id: IPv4Address
    data: IPv4Address
    type: int
    metric: int


@dataclass(frozen=True)
class RouterBody:
    flags: int
    links: tuple[Link, ...]

    def pack(self) -> bytes:
        out = struct.pack('!BBH', self.flags, 0, len(self.links))
        for link in self.links:
            out += link.id.packed + link.data.packed + struct.pack('!BBH', link.type, 0,
                                                                   link.metric)
        return out


@dataclass(frozen=True)
class NetworkBody:
    mask: IPv4Address
    routers: tuple[IPv4Address, ...]

    def pack(self) -> bytes:
        return self.mask.packed + b''.join(router.packed for router in self.routers)


@dataclass(frozen=True)
class SummaryBody:
    mask: IPv4Address
    metric: int

    def pack(self) -> bytes:
        return self.mask.packed + struct.pack('!I', self.metric)


@dataclass(frozen=True)
class ExternalBody:
    mask: IPv4Address
    e2: bool
    metric: int
    forward: IPv4Address = NO_ROUTER
    tag: int = 0

    def pack(self) -> bytes:
        bits = 0x80000000 if self.e2 else 0
        return (self.mask.packed + struct.pack('!I', bits | self.metric) + self.forward.packed
                + struct.pack('!I', self.tag))


@dataclass(frozen=True)
class RawBody:
    """The body of an LSA the lab does not read (an opaque LSA...), as it came."""

    data: bytes

    def pack(self) -> bytes:
        return self.data


@dataclass(frozen=True)
class Described:
    """An LSA known by its header alone (from a DB Description or an acknowledgement): the
    checksum and length its header gives."""

    checksum: int
    length: int


Body = Union[RouterBody, NetworkBody, SummaryBody, ExternalBody, RawBody, Described]


@dataclass(frozen=True)
class Lsa:
    """A link-state advertisement. `age` is the one it had when this copy was made."""

    type: int
    id: IPv4Address
    router: IPv4Address  # the advertising router
    seq: int
    body: Body
    age: int = 0
    options: int = LSA_OPTIONS

    @property
    def key(self) -> Key:
        return self.type, self.id, self.router

    @cached_property
    def _packed(self) -> bytes:
        """The LSA from its options to its end, the checksum left at zero."""
        body = self.body.pack()
        header = struct.pack('!BB4s4sIHH', self.options, self.type, self.id.packed,
                             self.router.packed, self.seq, 0, LSA_HEADER + len(body))
        return header + body

    @property
    def size(self) -> int:
        if isinstance(self.body, Described):
            return self.body.length
        return len(self._packed) + 2

    @cached_property
    def checksum(self) -> int:
        if isinstance(self.body, Described):
            return self.body.checksum
        return fletcher(self._packed, 14)

    @property
    def is_max_age(self) -> bool:
        return self.age >= MAX_AGE

    def aged(self, age: int) -> Lsa:
        """This LSA with LS age AGE (the checksum does not cover the age)."""
        copy = replace(self, age=min(age, MAX_AGE))
        copy.__dict__.update({name: self.__dict__[name] for name in ('_packed', 'checksum')
                              if name in self.__dict__})
        return copy

    def same_contents(self, other: Lsa) -> bool:
        """RFC 2328 13.2: whether installing OTHER instead changes nothing but the age."""
        return (self.options == other.options and self.body == other.body
                and self.is_max_age == other.is_max_age)


def compare(a: Lsa, b: Lsa) -> int:
    """RFC 2328 13.1: above zero when A is the more recent instance, below when B is."""
    if a.seq != b.seq:
        return 1 if signed(a.seq) > signed(b.seq) else -1
    if a.checksum != b.checksum:
        return 1 if a.checksum > b.checksum else -1
    if a.is_max_age != b.is_max_age:
        return 1 if a.is_max_age else -1
    if abs(a.age - b.age) > MAX_AGE_DIFF:
        return 1 if a.age < b.age else -1
    return 0


# ---- packets ----

@dataclass(frozen=True)
class Hello:
    mask: IPv4Address
    hello: int
    priority: int
    dead: int
    dr: IPv4Address
    bdr: IPv4Address
    neighbors: tuple[IPv4Address, ...] = ()
    options: int = HELLO_OPTIONS
    lls: bytes = IOS_LLS  # the LLS block after the packet (empty without the L bit)

    @property
    def size(self) -> int:
        return 20 + 4 * len(self.neighbors) + len(self.lls)


@dataclass(frozen=True)
class Dbd:
    flags: int
    seq: int
    headers: tuple[Lsa, ...] = ()
    mtu: int = MTU
    options: int = DBD_OPTIONS
    lls: bytes = IOS_LLS

    @property
    def size(self) -> int:
        return 8 + LSA_HEADER * len(self.headers) + len(self.lls)


@dataclass(frozen=True)
class Lsr:
    keys: tuple[Key, ...]

    @property
    def size(self) -> int:
        return 12 * len(self.keys)


@dataclass(frozen=True)
class Lsu:
    lsas: tuple[Lsa, ...]

    @property
    def size(self) -> int:
        return 4 + sum(lsa.size for lsa in self.lsas)


@dataclass(frozen=True)
class Ack:
    headers: tuple[Lsa, ...]

    @property
    def size(self) -> int:
        return LSA_HEADER * len(self.headers)


TYPES = {Hello: HELLO, Dbd: DBD, Lsr: LSR, Lsu: LSU, Ack: ACK}


@dataclass(frozen=True)
class Ospf:
    """An OSPF packet: the header's router and area, and one of the five bodies."""

    router: IPv4Address
    area: IPv4Address
    body: Union[Hello, Dbd, Lsr, Lsu, Ack]

    @property
    def type(self) -> int:
        return TYPES[type(self.body)]

    @property
    def name(self) -> str:
        return PACKET_NAMES[self.type]

    @property
    def size(self) -> int:
        return HEADER + self.body.size
