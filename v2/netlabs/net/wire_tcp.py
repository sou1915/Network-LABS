"""TCP segments as bytes (RFC 9293, 3.1), and the options a segment carries.

Decoding keeps every bit: the options and the data stay bytes, the reserved bits and the urgent
pointer have their fields, and a segment whose lengths or checksum are wrong is not taken apart.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from ipaddress import IPv4Address

from .ospf import internet_checksum as checksum
from .packets import PROTO_TCP, Tcp

HEADER = 20
CHECKSUM = 16  # where the checksum is in the header
END, NOP, MSS, SCALE, SACK_PERMITTED, SACK, TIMESTAMPS = 0, 1, 2, 3, 4, 5, 8  # IANA


def encode(tcp: Tcp, src: IPv4Address, dst: IPv4Address) -> bytes:
    """TCP's bytes between SRC and DST, checksum computed."""
    offset = (HEADER + len(tcp.options)) // 4
    segment = struct.pack('!HHIIBBHHH', tcp.sport, tcp.dport, tcp.seq, tcp.ack,
                          offset << 4 | tcp.reserved, tcp.flags, tcp.window, 0, tcp.urgent)
    segment += tcp.options + tcp.data
    value = checksum(_pseudo(src, dst, len(segment)) + segment)
    return segment[:CHECKSUM] + struct.pack('!H', value) + segment[CHECKSUM + 2:]


def decode(body: bytes, src: IPv4Address, dst: IPv4Address) -> Tcp | None:
    """The segment BODY is; None when its header cannot be read or its checksum is wrong."""
    if len(body) < HEADER:
        return None
    sport, dport, seq, ack, offset, flags, window, _, urgent = struct.unpack_from(
        '!HHIIBBHHH', body)
    size = (offset >> 4) * 4
    if not HEADER <= size <= len(body):
        return None
    tcp = Tcp(sport, dport, seq, ack, flags, window, body[size:], body[HEADER:size], urgent,
              offset & 0x0F)
    return tcp if encode(tcp, src, dst) == body else None


def _pseudo(src: IPv4Address, dst: IPv4Address, length: int) -> bytes:
    return src.packed + dst.packed + struct.pack('!BBH', 0, PROTO_TCP, length)


@dataclass(frozen=True)
class Options:
    """The options the lab's TCP reads; None or False: absent."""

    mss: int | None = None
    scale: int | None = None
    sack: bool = False
    stamp: tuple[int, int] | None = None  # timestamps: the value and the echo


def read_options(data: bytes) -> Options:
    """The options in DATA; reading stops at the first one that is broken."""
    found = {}
    at = 0
    while at < len(data) and data[at] != END:
        if data[at] == NOP:
            at += 1
            continue
        length = data[at + 1] if at + 1 < len(data) else 0
        if length < 2 or at + length > len(data):
            break
        kind, value = data[at], data[at + 2:at + length]
        if kind == MSS and len(value) == 2:
            found['mss'] = int.from_bytes(value, 'big')
        elif kind == SCALE and len(value) == 1:
            found['scale'] = min(value[0], 14)  # RFC 7323, 2.3
        elif kind == SACK_PERMITTED:
            found['sack'] = True
        elif kind == TIMESTAMPS and len(value) == 8:
            found['stamp'] = struct.unpack('!II', value)
        at += length
    return Options(**found)
