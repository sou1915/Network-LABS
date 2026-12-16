"""Captures in the pcap format Wireshark and tcpdump open: a file header, then each frame
with the time it was seen (https://www.tcpdump.org/manpages/pcap-savefile.5.html)."""

from __future__ import annotations

import struct

MICROSECONDS = 0xA1B2C3D4
NANOSECONDS = 0xA1B23C4D
LINKTYPE_ETHERNET = 1
SNAPLEN = 65535


def dump(records) -> bytes:
    """A capture of RECORDS: (time in microseconds, frame bytes) pairs."""
    out = [struct.pack('<IHHiIII', MICROSECONDS, 2, 4, 0, 0, SNAPLEN, LINKTYPE_ETHERNET)]
    for when, data in records:
        seconds, micro = divmod(when, 1_000_000)
        out.append(struct.pack('<IIII', seconds, micro, len(data), len(data)) + data)
    return b''.join(out)


def load(data: bytes) -> list[tuple[int, bytes]]:
    """The (time in microseconds, frame bytes) pairs of an Ethernet capture."""
    if len(data) < 24:
        raise ValueError('not a pcap capture')
    for order in '<>':
        (magic,) = struct.unpack_from(order + 'I', data)
        if magic in (MICROSECONDS, NANOSECONDS):
            break
    else:
        raise ValueError('not a pcap capture')
    if struct.unpack_from(order + 'I', data, 20)[0] & 0xFFFF != LINKTYPE_ETHERNET:
        raise ValueError('not an Ethernet capture')
    divisor = 1000 if magic == NANOSECONDS else 1
    records, start = [], 24
    while start + 16 <= len(data):
        seconds, fraction, length, _ = struct.unpack_from(order + 'IIII', data, start)
        start += 16
        if start + length > len(data):
            raise ValueError('truncated capture')
        records.append((seconds * 1_000_000 + fraction // divisor, data[start:start + length]))
        start += length
    return records
