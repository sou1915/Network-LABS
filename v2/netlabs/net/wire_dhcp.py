"""DHCP messages as real bytes (RFC 2131, 2132), and back.

A message the lab built carries its options in the order below (the lab's choice); one that
came from outside keeps its own order, the options the lab does not read and its padding.
A message the lab cannot take apart without losing a bit (another hardware type, bytes after
the end option) is not decoded: its bytes stay Raw.
"""

from __future__ import annotations

import struct
from ipaddress import IPv4Address

from .dhcp import HEADER, Dhcp
from .mac import Mac

COOKIE = b'\x63\x82\x53\x63'  # RFC 2131, 3
PAD, END = 0, 255
MASK, ROUTERS, DNS, HOSTNAME, DOMAIN = 1, 3, 6, 12, 15
REQUESTED, LEASE, KIND, SERVER, CLIENT = 50, 51, 53, 54, 61
ORDER = (KIND, CLIENT, REQUESTED, SERVER, LEASE, MASK, ROUTERS, DNS, DOMAIN, HOSTNAME)
ADDRESS = {MASK: 'mask', REQUESTED: 'requested', SERVER: 'server_id'}
ADDRESSES = {ROUTERS: 'routers', DNS: 'dns'}
TEXT = {HOSTNAME: 'hostname', DOMAIN: 'domain'}
READ = set(ORDER)


# ---- encoding ----

def encode(message: Dhcp) -> bytes:
    head = struct.pack('!BBBBIHH4s4s4s4s', message.op, 1, 6, message.hops, message.xid,
                       message.secs, message.flags, message.ciaddr.packed,
                       message.yiaddr.packed, message.siaddr.packed, message.giaddr.packed)
    head += message.chaddr.value.to_bytes(6, 'big').ljust(16, b'\0')
    head += message.boot or bytes(192)
    data = head + COOKIE + b''.join(_options(message)) + bytes([END])
    return data.ljust(message.size, b'\0')


def _options(message: Dhcp) -> list[bytes]:
    present = {code: value for code in ORDER
               if (value := _option(message, code)) is not None}
    extra = list(message.extra)
    out = []
    for code in message.order:
        if code == PAD:
            out.append(bytes([PAD]))
        elif code in present:
            out.append(present.pop(code))
        else:
            for index, (extra_code, value) in enumerate(extra):
                if extra_code == code:
                    out.append(bytes([code, len(value)]) + value)
                    del extra[index]
                    break
    out += list(present.values())
    out += [bytes([code, len(value)]) + value for code, value in extra]
    return out


def _option(message: Dhcp, code: int) -> bytes | None:
    """Option CODE as the message carries it, or None when it does not."""
    value = None
    if code == KIND:
        value = bytes([message.kind])
    elif code == CLIENT and message.client_id:
        value = b'\x01' + message.chaddr.value.to_bytes(6, 'big')
    elif code in ADDRESS and getattr(message, ADDRESS[code]) is not None:
        value = getattr(message, ADDRESS[code]).packed
    elif code == LEASE and message.lease is not None:
        value = struct.pack('!I', message.lease)
    elif code in ADDRESSES and getattr(message, ADDRESSES[code]):
        value = b''.join(address.packed for address in getattr(message, ADDRESSES[code]))
    elif code in TEXT and getattr(message, TEXT[code]):
        value = getattr(message, TEXT[code]).encode()
    return None if value is None else bytes([code, len(value)]) + value


# ---- decoding ----

def decode(data: bytes) -> Dhcp | None:
    if len(data) < HEADER + len(COOKIE) + 1 or data[HEADER:HEADER + 4] != COOKIE:
        return None
    op, hardware, length, hops, xid, secs, flags = struct.unpack_from('!BBBBIHH', data)
    if op not in (1, 2) or (hardware, length) != (1, 6) or any(data[34:44]):
        return None
    found = _options_in(data, data[28:34])
    if found is None:
        return None
    fields, extra, order = found
    addresses = [IPv4Address(data[start:start + 4]) for start in (12, 16, 20, 24)]
    boot = data[44:HEADER]
    return Dhcp(op, xid=xid, chaddr=Mac(int.from_bytes(data[28:34], 'big')), flags=flags,
                ciaddr=addresses[0], yiaddr=addresses[1], siaddr=addresses[2],
                giaddr=addresses[3], secs=secs, hops=hops,
                boot=boot if any(boot) else b'', extra=tuple(extra), order=tuple(order),
                length=len(data), **fields)


def _options_in(data: bytes, chaddr: bytes) -> tuple | None:
    """The options the lab reads (as Dhcp fields), the others, and their order; None when
    the options do not end with an end option followed by zeros only."""
    fields, extra, order = {}, [], []
    start = HEADER + len(COOKIE)
    while True:
        if start >= len(data):
            return None
        code = data[start]
        if code == END:
            break
        if code == PAD:
            order.append(PAD)
            start += 1
            continue
        if start + 2 > len(data) or start + 2 + data[start + 1] > len(data):
            return None
        value = data[start + 2:start + 2 + data[start + 1]]
        start += 2 + len(value)
        read = _read(code, value, chaddr) if code in READ and code not in order else None
        if read is None:
            extra.append((code, value))
        else:
            fields.update(read)
        order.append(code)
    if any(data[start + 1:]) or 'kind' not in fields:
        return None
    return fields, extra, order


def _read(code: int, value: bytes, chaddr: bytes) -> dict | None:
    """Option CODE as Dhcp fields, or None when it does not fit them bit for bit."""
    if code == KIND and len(value) == 1:
        return {'kind': value[0]}
    if code == CLIENT and value == b'\x01' + chaddr:
        return {'client_id': True}
    if code in ADDRESS and len(value) == 4:
        return {ADDRESS[code]: IPv4Address(value)}
    if code == LEASE and len(value) == 4:
        return {'lease': struct.unpack('!I', value)[0]}
    if code in ADDRESSES and value and len(value) % 4 == 0:
        return {ADDRESSES[code]: tuple(IPv4Address(value[start:start + 4])
                                       for start in range(0, len(value), 4))}
    if code in TEXT and value:
        try:
            text = value.decode()
        except UnicodeDecodeError:
            return None
        return {TEXT[code]: text} if text.encode() == value else None
    return None
