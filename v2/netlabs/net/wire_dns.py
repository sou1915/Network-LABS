"""DNS messages from bytes (RFC 1035, 4.1). Writing them is `Dns.pack()`.

A message is read only when every part of it is right: the counts, each name (labels of at
most 63 bytes, a name of at most 255, pointers that go back), each record's length. Anything
else is not a DNS message to the lab, and stays raw bytes.
"""

from __future__ import annotations

import struct
from ipaddress import IPv4Address, IPv6Address

from .dns import AAAA, NAMES, A, Dns, Question, Record

LONGEST_NAME = 255


class _Bad(Exception):
    """The bytes are not a DNS message."""


def decode(data: bytes) -> Dns | None:
    try:
        return _message(data)
    except (_Bad, struct.error, IndexError, ValueError):
        return None


def _message(data: bytes) -> Dns:
    ident, flags, *counts = struct.unpack_from('!6H', data)
    offset = 12
    questions = []
    for _ in range(counts[0]):
        name, offset = _name(data, offset)
        kind, klass = struct.unpack_from('!HH', data, offset)
        questions.append(Question(name, kind, klass))
        offset += 4
    sections = []
    for count in counts[1:]:
        records = []
        for _ in range(count):
            record, offset = _record(data, offset)
            records.append(record)
        sections.append(tuple(records))
    if offset != len(data):
        raise _Bad('bytes after the last record')
    message = Dns(ident, flags, tuple(questions), *sections)
    if message.pack() != data:
        message = Dns(ident, flags, tuple(questions), *sections, wire=bytes(data))
    return message


def _record(data: bytes, offset: int) -> tuple[Record, int]:
    name, offset = _name(data, offset)
    kind, klass, ttl, length = struct.unpack_from('!HHIH', data, offset)
    offset += 10
    end = offset + length
    if end > len(data):
        raise _Bad('record longer than the message')
    body = data[offset:end]
    if kind == A and klass == 1 and length == 4:
        value = IPv4Address(body)
    elif kind == AAAA and klass == 1 and length == 16:
        value = IPv6Address(body)
    elif kind in NAMES and klass == 1:
        value, after = _name(data, offset)
        if after != end:
            raise _Bad('a name that does not fill its record')
    else:
        value = bytes(body)
    return Record(name, kind, ttl, value, klass), end


def _name(data: bytes, offset: int) -> tuple[str, int]:
    """The name at OFFSET, and where what follows it starts."""
    labels: list[str] = []
    length = 0
    after = None
    seen = offset
    while True:
        size = data[offset]
        if size & 0xC0 == 0xC0:
            target = struct.unpack_from('!H', data, offset)[0] & 0x3FFF
            if target >= seen:  # a pointer only goes back: no loop
                raise _Bad('pointer forward')
            if after is None:
                after = offset + 2
            offset = seen = target
            continue
        if size & 0xC0:
            raise _Bad('label type')
        offset += 1
        if size == 0:
            break
        label = data[offset:offset + size]
        if len(label) != size or b'.' in label:
            raise _Bad('label')
        length += size + 1
        if length + 1 > LONGEST_NAME:
            raise _Bad('name too long')
        labels.append(label.decode('latin-1'))
        offset += size
    return '.'.join(labels), offset if after is None else after
