"""OSPF version 2 packets as real bytes (RFC 2328, appendix A), and back.

The checksum is the Internet checksum of the whole packet, the authentication field left out
(null authentication: zeros). An LLS block (RFC 5613) follows a Hello or a DB Description,
outside the length the OSPF header gives. A packet the lab cannot take apart without losing a
bit (an authentication, an LSA with TOS metrics, a wrong checksum) is not decoded: its bytes
stay Raw, and the lab's routers ignore it.
"""

from __future__ import annotations

import struct
from ipaddress import IPv4Address

from .ospf import (ACK, ASBR_SUMMARY_LSA, DBD, EXTERNAL_LSA, HEADER, HELLO, LSA_HEADER, LSR,
                   LSU, NETWORK_LSA, ROUTER_LSA, SUMMARY_LSA, Ack, Dbd, Described,
                   ExternalBody, Hello, Link, Lsa, Lsr, Lsu, NetworkBody, Ospf, RawBody,
                   RouterBody, SummaryBody)
from .ospf import internet_checksum as checksum

VERSION = 2
LSA_FIELDS = '!HBB4s4sIHH'  # age, options, type, id, advertising router, seq, checksum, length


# ---- encoding ----

def encode(packet: Ospf) -> bytes:
    body = packet.body
    data = _body(body)
    head = struct.pack('!BBH4s4sHH8s', VERSION, packet.type, HEADER + len(data),
                       packet.router.packed, packet.area.packed, 0, 0, bytes(8))
    whole = head + data
    whole = whole[:12] + struct.pack('!H', checksum(whole)) + whole[14:]
    return whole + getattr(body, 'lls', b'')


def _body(body) -> bytes:
    if isinstance(body, Hello):
        return (body.mask.packed + struct.pack('!HBBI', body.hello, body.options, body.priority,
                                               body.dead)
                + body.dr.packed + body.bdr.packed + _addresses(body.neighbors))
    if isinstance(body, Dbd):
        return (struct.pack('!HBBI', body.mtu, body.options, body.flags, body.seq)
                + b''.join(map(lsa_header, body.headers)))
    if isinstance(body, Lsr):
        return b''.join(struct.pack('!I', kind) + lsa_id.packed + router.packed
                        for kind, lsa_id, router in body.keys)
    if isinstance(body, Lsu):
        return struct.pack('!I', len(body.lsas)) + b''.join(map(lsa_bytes, body.lsas))
    return b''.join(map(lsa_header, body.headers))


def _addresses(addresses) -> bytes:
    return b''.join(address.packed for address in addresses)


def lsa_header(lsa: Lsa) -> bytes:
    return struct.pack(LSA_FIELDS, lsa.age, lsa.options, lsa.type, lsa.id.packed,
                       lsa.router.packed, lsa.seq, lsa.checksum, lsa.size)


def lsa_bytes(lsa: Lsa) -> bytes:
    """The whole LSA: its header (age included), then its body."""
    return lsa_header(lsa) + lsa.body.pack()


# ---- decoding ----

def decode(data: bytes) -> Ospf | None:
    if len(data) < HEADER:
        return None
    version, kind, length, router, area, _, auth_type, auth = struct.unpack_from(
        '!BBH4s4sHH8s', data)
    if version != VERSION or not HEADER <= length <= len(data):
        return None
    if auth_type or any(auth) or checksum(data[:length]):
        return None
    body = _body_in(kind, data[HEADER:length], data[length:])
    return None if body is None else Ospf(IPv4Address(router), IPv4Address(area), body)


def _body_in(kind: int, data: bytes, lls: bytes):
    if lls and kind not in (HELLO, DBD):
        return None
    if kind == HELLO and len(data) >= 20 and len(data) % 4 == 0:
        hello, options, priority, dead = struct.unpack_from('!HBBI', data, 4)
        return Hello(IPv4Address(data[:4]), hello, priority, dead, IPv4Address(data[12:16]),
                     IPv4Address(data[16:20]), _addresses_in(data[20:]), options, lls)
    if kind == DBD and len(data) >= 8 and (len(data) - 8) % LSA_HEADER == 0:
        mtu, options, flags, seq = struct.unpack_from('!HBBI', data)
        return Dbd(flags, seq, _headers_in(data[8:]), mtu, options, lls)
    if kind == LSR and len(data) % 12 == 0:
        return Lsr(tuple((struct.unpack_from('!I', data, start)[0],
                          IPv4Address(data[start + 4:start + 8]),
                          IPv4Address(data[start + 8:start + 12]))
                         for start in range(0, len(data), 12)))
    if kind == LSU and len(data) >= 4:
        lsas = _lsas_in(data)
        return None if lsas is None else Lsu(lsas)
    if kind == ACK and len(data) % LSA_HEADER == 0:
        return Ack(_headers_in(data))
    return None


def _addresses_in(data: bytes) -> tuple[IPv4Address, ...]:
    return tuple(IPv4Address(data[start:start + 4]) for start in range(0, len(data), 4))


def _headers_in(data: bytes) -> tuple[Lsa, ...]:
    """LSAs known by their headers alone."""
    headers = []
    for start in range(0, len(data), LSA_HEADER):
        age, options, kind, lsa_id, router, seq, value, length = struct.unpack_from(
            LSA_FIELDS, data, start)
        headers.append(Lsa(kind, IPv4Address(lsa_id), IPv4Address(router), seq,
                           Described(value, length), age, options))
    return tuple(headers)


def _lsas_in(data: bytes) -> tuple[Lsa, ...] | None:
    (count,) = struct.unpack_from('!I', data)
    lsas, start = [], 4
    while start < len(data):
        if start + LSA_HEADER > len(data):
            return None
        age, options, kind, lsa_id, router, seq, value, length = struct.unpack_from(
            LSA_FIELDS, data, start)
        if length < LSA_HEADER or start + length > len(data):
            return None
        body = _lsa_body(kind, data[start + LSA_HEADER:start + length])
        lsa = Lsa(kind, IPv4Address(lsa_id), IPv4Address(router), seq, body, age, options)
        if lsa.checksum != value or lsa.size != length:
            return None  # a damaged LSA: RFC 2328 (13) discards it
        lsas.append(lsa)
        start += length
    return tuple(lsas) if len(lsas) == count else None


def _lsa_body(kind: int, data: bytes):
    body = None
    if kind == ROUTER_LSA:
        body = _router_body(data)
    elif kind == NETWORK_LSA and len(data) >= 4 and len(data) % 4 == 0:
        body = NetworkBody(IPv4Address(data[:4]), _addresses_in(data[4:]))
    elif kind in (SUMMARY_LSA, ASBR_SUMMARY_LSA) and len(data) == 8 and data[4] == 0:
        body = SummaryBody(IPv4Address(data[:4]), struct.unpack_from('!I', data, 4)[0])
    elif kind == EXTERNAL_LSA and len(data) == 16 and not data[4] & 0x7F:
        (word,) = struct.unpack_from('!I', data, 4)
        body = ExternalBody(IPv4Address(data[:4]), bool(word >> 31), word & 0xFFFFFF,
                            IPv4Address(data[8:12]), struct.unpack_from('!I', data, 12)[0])
    return RawBody(data) if body is None else body


def _router_body(data: bytes) -> RouterBody | None:
    if len(data) < 4 or data[1]:
        return None
    flags, _, count = struct.unpack_from('!BBH', data)
    if len(data) != 4 + 12 * count:
        return None
    links = []
    for start in range(4, len(data), 12):
        kind, tos, metric = struct.unpack_from('!BBH', data, start + 8)
        if tos:
            return None  # TOS metrics: the lab's model has none
        links.append(Link(IPv4Address(data[start:start + 4]),
                          IPv4Address(data[start + 4:start + 8]), kind, metric))
    return RouterBody(flags, tuple(links))
