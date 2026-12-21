"""DNS messages (RFC 1035): a question, and the records that answer it.

A message is plain data, and `pack()` gives its bytes, names compressed as servers do (a name
already written is pointed to). A message that came from outside keeps the bytes it came in
(`wire`) when they differ from what `pack()` would write, so nothing is lost on the way back.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from functools import cached_property
from ipaddress import IPv4Address, IPv6Address

DNS_PORT = 53

A, NS, CNAME, SOA, PTR, AAAA, OPT = 1, 2, 5, 6, 12, 28, 41  # record types
CLASS_IN = 1

RESPONSE = 0x8000  # QR: this message answers
AUTHORITATIVE = 0x0400  # AA: from a server that owns the name
TRUNCATED = 0x0200  # TC
RECURSION_DESIRED = 0x0100  # RD: the server should ask further for us
RECURSION_AVAILABLE = 0x0080  # RA

NO_ERROR, FORMAT_ERROR, SERVER_FAILURE, NAME_ERROR, NOT_IMPLEMENTED, REFUSED = range(6)

TYPE_NAMES = {A: 'A', NS: 'NS', CNAME: 'CNAME', SOA: 'SOA', PTR: 'PTR', AAAA: 'AAAA',
              OPT: 'OPT'}
NAMES = (NS, CNAME, PTR)  # records whose data is a name


@dataclass(frozen=True)
class Question:
    name: str  # without the final dot: 'google.com'
    type: int = A
    klass: int = CLASS_IN


@dataclass(frozen=True)
class Record:
    """One resource record. DATA is an address (A, AAAA), a name (NS, CNAME, PTR) or the
    record's bytes (any other type)."""

    name: str
    type: int
    ttl: int
    data: IPv4Address | IPv6Address | str | bytes
    klass: int = CLASS_IN


@dataclass(frozen=True)
class Dns:
    ident: int
    flags: int = RECURSION_DESIRED
    questions: tuple[Question, ...] = ()
    answers: tuple[Record, ...] = ()
    authority: tuple[Record, ...] = ()
    additional: tuple[Record, ...] = ()
    wire: bytes | None = field(default=None, compare=False, repr=False)  # as it came

    @property
    def is_response(self) -> bool:
        return bool(self.flags & RESPONSE)

    @property
    def rcode(self) -> int:
        return self.flags & 0x000F

    @property
    def authoritative(self) -> bool:
        return bool(self.flags & AUTHORITATIVE)

    @cached_property
    def size(self) -> int:
        return len(self.pack())

    def pack(self) -> bytes:
        if self.wire is not None:
            return self.wire
        writer = _Writer()
        writer.data += struct.pack('!6H', self.ident, self.flags, len(self.questions),
                                   len(self.answers), len(self.authority),
                                   len(self.additional))
        for question in self.questions:
            writer.name(question.name)
            writer.data += struct.pack('!HH', question.type, question.klass)
        for record in self.answers + self.authority + self.additional:
            writer.record(record)
        return bytes(writer.data)


class _Writer:
    """Bytes being written, and where each name already written starts (for pointers)."""

    def __init__(self) -> None:
        self.data = bytearray()
        self.offsets: dict[tuple[str, ...], int] = {}

    def name(self, name: str) -> None:
        labels = tuple(label for label in name.split('.') if label) if name else ()
        for index in range(len(labels)):
            rest = labels[index:]
            if rest in self.offsets:
                self.data += struct.pack('!H', 0xC000 | self.offsets[rest])
                return
            if len(self.data) < 0x4000:
                self.offsets[rest] = len(self.data)
            label = labels[index].encode('latin-1')
            self.data += bytes([len(label)]) + label
        self.data += b'\0'

    def record(self, record: Record) -> None:
        self.name(record.name)
        self.data += struct.pack('!HHI', record.type, record.klass, record.ttl)
        start = len(self.data)
        self.data += b'\0\0'  # the length, once the data is written
        data = record.data
        if isinstance(data, (IPv4Address, IPv6Address)):
            self.data += data.packed
        elif isinstance(data, str):
            self.name(data)
        else:
            self.data += data
        struct.pack_into('!H', self.data, start, len(self.data) - start - 2)


def reverse_name(address: IPv4Address) -> str:
    """The name a PTR question asks about: 4.4.8.8.in-addr.arpa for 8.8.4.4."""
    return '.'.join(reversed(str(address).split('.'))) + '.in-addr.arpa'


def reversed_address(name: str) -> IPv4Address | None:
    """The address an in-addr.arpa name stands for (None when it is not one)."""
    labels = name.lower().rstrip('.').split('.')
    if len(labels) != 6 or labels[4:] != ['in-addr', 'arpa']:
        return None
    if not all(label.isdigit() and int(label) < 256 and str(int(label)) == label
               for label in labels[:4]):
        return None
    return IPv4Address('.'.join(reversed(labels[:4])))


def can_ask(name: str) -> bool:
    """Whether a question can carry NAME as it was typed: ASCII, 1 to 63 characters between
    two dots, 253 in all (RFC 1035, 2.3.4). The root is `.`."""
    labels = name.removesuffix('.').split('.')
    return name == '.' or (name.isascii() and name.isprintable() and len(name) <= 253
                           and all(1 <= len(label) <= 63 for label in labels))


def query(ident: int, name: str, kind: int = A) -> Dns:
    """A question as a stub resolver asks it: recursion desired."""
    return Dns(ident, RECURSION_DESIRED, (Question(name, kind),))
