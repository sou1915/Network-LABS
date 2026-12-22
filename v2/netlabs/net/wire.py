"""Frames as real bytes: what a capture holds, what a virtual machine's network card sends.

`encode(frame)` gives the bytes a network card puts on the cable, without the FCS: every
length and checksum computed, and zeros up to 60 bytes when the frame is shorter, as a card
pads it. `decode(data)` gives the frame those bytes are. Nothing is lost on the way: what the
lab does not read (IPv6, a fragment, a wrong checksum, a header it cannot take apart)
stays Raw bytes, so encoding a decoded frame gives back the same bytes, padded to 60.

Where the lab knows only a size (the data of a UDP probe, of an echo sent without a known
pattern), the bytes are zeros.
"""

from __future__ import annotations

import struct
from ipaddress import IPv4Address

from . import wire_dhcp, wire_dns, wire_ospf, wire_tcp
from .dhcp import Dhcp
from .dns import DNS_PORT, Dns
from .mac import Mac
from .ospf import PROTO_OSPF, Ospf
from .ospf import internet_checksum as checksum
from .packets import (ARP_REPLY, ARP_REQUEST, ETHERTYPE_ARP, ETHERTYPE_IPV4, ETHERTYPE_VLAN,
                      ICMP_ECHO_REPLY, ICMP_ECHO_REQUEST, ICMP_TIME_EXCEEDED, ICMP_UNREACHABLE,
                      IP_MORE_FRAGMENTS, LARGEST_LENGTH, PROTO_ICMP, PROTO_TCP, PROTO_UDP,
                      VXLAN_PORT, Arp, Frame, Icmp, Ipv4, Raw, Tcp, Udp, Vxlan)

SHORTEST = 60  # an Ethernet frame without its FCS, once padded
VXLAN_FLAGS = 0x08  # I: the VNI is valid (RFC 7348, 5)
DHCP_PORTS = {(68, 67), (67, 68), (67, 67)}  # client to server, server to client, relay


# ---- encoding ----

def encode(frame: Frame) -> bytes:
    """FRAME as a network card sends it: padded with zeros to 60 bytes, without FCS."""
    return _ethernet(frame).ljust(SHORTEST, b'\0')


def _ethernet(frame: Frame) -> bytes:
    """Header, tag, payload and trailer, without padding: what VXLAN carries."""
    head = _mac(frame.dst) + _mac(frame.src)
    if frame.vlan is not None:
        head += struct.pack('!HH', ETHERTYPE_VLAN, frame.pcp << 12 | frame.vlan)
    return head + struct.pack('!H', frame.ethertype) + _payload(frame.payload) + frame.trailer


def _mac(mac: Mac) -> bytes:
    return mac.value.to_bytes(6, 'big')


def _payload(packet) -> bytes:
    if isinstance(packet, Raw):
        return packet.data
    if isinstance(packet, Arp):
        return (struct.pack('!HHBBH', 1, ETHERTYPE_IPV4, 6, 4, packet.op)
                + _mac(packet.sender_mac) + packet.sender_ip.packed
                + _mac(packet.target_mac) + packet.target_ip.packed)
    return ipv4(packet)


def ipv4(packet: Ipv4) -> bytes:
    """PACKET's bytes, header and payload, checksums computed."""
    return _ip_header(packet) + _transport(packet)


def _ip_header(packet: Ipv4) -> bytes:
    header = struct.pack('!BBHHHBBH4s4s', 0x40 | packet.header // 4, packet.tos, packet.size,
                         packet.ident, packet.flags << 13 | packet.frag, packet.ttl,
                         packet.proto, 0, packet.src.packed, packet.dst.packed)
    header += packet.options
    return header[:10] + struct.pack('!H', checksum(header)) + header[12:]


def _transport(packet: Ipv4) -> bytes:
    body = packet.payload
    if isinstance(body, Raw):
        return body.data
    if isinstance(body, Icmp):
        return _icmp(body)
    if isinstance(body, Ospf):
        return wire_ospf.encode(body)
    if isinstance(body, Tcp):
        return wire_tcp.encode(body, packet.src, packet.dst)
    return _udp(body, packet.src, packet.dst)


def _icmp(icmp: Icmp) -> bytes:
    if icmp.quote is not None:
        rest = _quotation(icmp)
    elif icmp.quoted is not None:
        rest = ipv4(icmp.quoted)[:icmp.quoted.header + 8]
    else:
        rest = (icmp.content or b'').ljust(icmp.data, b'\0')
    message = struct.pack('!BBHHH', icmp.type, icmp.code, 0, icmp.ident, icmp.seq) + rest
    return message[:2] + struct.pack('!H', checksum(message)) + message[4:]


def _quotation(icmp: Icmp) -> bytes:
    """An error's quotation from outside: as it came, unless the lab changed the packet it
    quotes (NAT): then that packet's headers anew, checksums adjusted, and the rest as it
    came."""
    quote = icmp.quote
    before = _quoted(quote)
    after = icmp.quoted
    if before == after or before is None or after is None:
        return quote
    start = before.header
    head = bytearray(quote[start:start + 8])
    if isinstance(after.payload, Udp) and isinstance(before.payload, Udp):
        old = before.src.packed + before.dst.packed + quote[start:start + 4]
        new = after.src.packed + after.dst.packed + struct.pack('!HH', after.payload.sport,
                                                                 after.payload.dport)
        head[:4] = new[8:]
        (value,) = struct.unpack_from('!H', head, 6)
        if value:
            head[6:8] = struct.pack('!H', _adjusted(value, old, new) or 0xFFFF)
    elif isinstance(after.payload, Icmp) and isinstance(before.payload, Icmp):
        old = bytes(head[4:8])
        new = struct.pack('!HH', after.payload.ident, after.payload.seq)
        (value,) = struct.unpack_from('!H', head, 2)
        head[2:4] = struct.pack('!H', _adjusted(value, old, new))
        head[4:8] = new
    elif isinstance(after.payload, Raw) and after.proto == PROTO_TCP:
        old = before.src.packed + before.dst.packed + quote[start:start + 4]
        new = after.src.packed + after.dst.packed + after.payload.data[:4]
        head[:4] = new[8:]
        checked = start + wire_tcp.CHECKSUM  # far enough that a short quote stops before it
        if len(quote) >= checked + 2:
            (value,) = struct.unpack_from('!H', quote, checked)
            quote = (quote[:checked] + struct.pack('!H', _adjusted(value, old, new))
                     + quote[checked + 2:])
    return _ip_header(after) + bytes(head) + quote[start + 8:]


def _adjusted(value: int, old: bytes, new: bytes) -> int:
    """A checksum once its words OLD became NEW (RFC 1624, 3: HC' = ~(~HC + ~m + m'))."""
    total = ~value & 0xFFFF
    for (was,), (now,) in zip(struct.iter_unpack('!H', old), struct.iter_unpack('!H', new)):
        total += (~was & 0xFFFF) + now
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return ~total & 0xFFFF


def _udp(udp: Udp, src: IPv4Address, dst: IPv4Address) -> bytes:
    data = udp_data(udp)
    length = 8 + len(data)
    message = struct.pack('!HHHH', udp.sport, udp.dport, length, 0) + data
    if _carries_checksum(udp):
        pseudo = src.packed + dst.packed + struct.pack('!BBH', 0, PROTO_UDP, length)
        value = checksum(pseudo + message) or 0xFFFF  # zero means none (RFC 768)
        message = message[:6] + struct.pack('!H', value) + message[8:]
    return message


def udp_data(udp: Udp) -> bytes:
    """What a datagram carries, as bytes (what a real socket sends)."""
    payload = udp.payload
    if isinstance(payload, Raw):
        data = payload.data
    elif isinstance(payload, Dhcp):
        data = wire_dhcp.encode(payload)
    elif isinstance(payload, Dns):
        data = payload.pack()
    elif isinstance(payload, Vxlan):
        data = struct.pack('!B3xI', VXLAN_FLAGS, payload.vni << 8) + _ethernet(payload.frame)
    else:
        data = b''
    return data.ljust(udp.data, b'\0')


def _carries_checksum(udp: Udp) -> bool:
    if udp.checksum is not None:
        return udp.checksum
    return not isinstance(udp.payload, Vxlan)


# ---- decoding ----

def decode(data: bytes) -> Frame | None:
    """The frame DATA is (a capture's bytes, without FCS); None when too short for one."""
    if len(data) < 14:
        return None
    dst, src = Mac(int.from_bytes(data[:6], 'big')), Mac(int.from_bytes(data[6:12], 'big'))
    (kind,) = struct.unpack_from('!H', data, 12)
    vlan, pcp, start = None, 0, 14
    if kind == ETHERTYPE_VLAN and len(data) >= 18:
        tci, kind = struct.unpack_from('!HH', data, 14)
        vlan, pcp, start = tci & 0xFFF, tci >> 12, 18
    payload, end = _payload_in(kind, data, start)
    return Frame(dst, src, kind, payload, vlan, pcp, data[end:])


def _payload_in(kind: int, data: bytes, start: int) -> tuple:
    """The payload after the EtherType, and where it ends."""
    if kind <= LARGEST_LENGTH:
        end = min(len(data), start + kind)
        return Raw(data[start:end]), end
    if kind == ETHERTYPE_ARP:
        arp = _arp_in(data[start:start + 28])
        if arp is not None:
            return arp, start + 28
    elif kind == ETHERTYPE_IPV4:
        found = _ipv4_in(data[start:])
        if found is not None:
            return found[0], start + found[1]
    return Raw(data[start:]), len(data)


def _arp_in(data: bytes) -> Arp | None:
    if len(data) < 28:
        return None
    hardware, protocol, hlen, plen, op = struct.unpack_from('!HHBBH', data)
    if (hardware, protocol, hlen, plen) != (1, ETHERTYPE_IPV4, 6, 4):
        return None
    if op not in (ARP_REQUEST, ARP_REPLY):
        return None
    return Arp(op, Mac(int.from_bytes(data[8:14], 'big')), IPv4Address(data[14:18]),
               Mac(int.from_bytes(data[18:24], 'big')), IPv4Address(data[24:28]))


def _ipv4_in(data: bytes) -> tuple[Ipv4, int] | None:
    """An IPv4 packet at the start of DATA and its total length; None when its header is
    not one (or its checksum is wrong)."""
    header = _ip_fields(data)
    if header is None:
        return None
    fields, size, total = header
    if total > len(data) or checksum(data[:size]):
        return None
    src, dst, proto = fields['src'], fields['dst'], fields['proto']
    body = data[size:total]
    if fields['flags'] & IP_MORE_FRAGMENTS or fields['frag']:
        payload = Raw(body)  # a fragment: the lab does not reassemble
    else:
        payload = _transport_in(proto, body, src, dst)
    return Ipv4(payload=payload, **fields), total


def _ip_fields(data: bytes) -> tuple[dict, int, int] | None:
    """An IPv4 header's fields, its length and the packet's total length."""
    if len(data) < 20:
        return None
    first, tos, total, ident, word, ttl, proto, _, src, dst = struct.unpack_from(
        '!BBHHHBBH4s4s', data)
    size = (first & 0x0F) * 4
    if first >> 4 != 4 or size < 20 or total < size or len(data) < size:
        return None
    fields = dict(src=IPv4Address(src), dst=IPv4Address(dst), proto=proto, ttl=ttl,
                  ident=ident, tos=tos, flags=word >> 13, frag=word & 0x1FFF,
                  options=data[20:size])
    return fields, size, total


def _transport_in(proto: int, body: bytes, src: IPv4Address, dst: IPv4Address):
    message = None
    if proto == PROTO_ICMP:
        message = _icmp_in(body)
    elif proto == PROTO_UDP:
        message = _udp_in(body, src, dst)
    elif proto == PROTO_TCP:
        message = wire_tcp.decode(body, src, dst)
    elif proto == PROTO_OSPF:
        message = wire_ospf.decode(body)
    return Raw(body) if message is None else message


def _icmp_in(body: bytes) -> Icmp | None:
    if len(body) < 8 or checksum(body):
        return None
    kind, code, _, ident, seq = struct.unpack_from('!BBHHH', body)
    rest = body[8:]
    if kind in (ICMP_UNREACHABLE, ICMP_TIME_EXCEEDED):
        quoted = _quoted(rest)
        if quoted is not None:
            return Icmp(kind, code, ident, seq, quoted=quoted, quote=rest)
    return Icmp(kind, code, ident, seq, len(rest), content=rest)


def _quoted(quote: bytes) -> Ipv4 | None:
    """The packet an ICMP error quotes: its header and what the quote shows of its payload
    (the ports of a datagram, the identifier of an echo; a TCP segment's bytes stay Raw)."""
    header = _ip_fields(quote)
    if header is None:
        return None
    fields, size, total = header
    body = quote[size:]
    whole = total - size
    payload = Raw(body, whole)
    if fields['frag'] or len(body) < 8:
        pass
    elif fields['proto'] == PROTO_UDP:
        sport, dport, length = struct.unpack_from('!HHH', body)
        if length >= 8:
            payload = Udp(sport, dport, length - 8)
    elif fields['proto'] == PROTO_ICMP and body[0] in (ICMP_ECHO_REQUEST, ICMP_ECHO_REPLY):
        kind, code, _, ident, seq = struct.unpack_from('!BBHHH', body)
        payload = Icmp(kind, code, ident, seq, max(whole - 8, 0))
    return Ipv4(payload=payload, **fields)


def _udp_in(body: bytes, src: IPv4Address, dst: IPv4Address) -> Udp | None:
    if len(body) < 8:
        return None
    sport, dport, length, value = struct.unpack_from('!HHHH', body)
    if length != len(body):
        return None
    if value:
        pseudo = src.packed + dst.packed + struct.pack('!BBH', 0, PROTO_UDP, length)
        if checksum(pseudo + body):
            return None
    data = body[8:]
    payload = udp_payload(sport, dport, data)
    udp = Udp(sport, dport, len(data), payload)
    return udp if _carries_checksum(udp) == bool(value) else Udp(sport, dport, len(data),
                                                                 payload, bool(value))


def udp_payload(sport: int, dport: int, data: bytes):
    """What a datagram's DATA is to the lab: a message it reads, Raw bytes, or None."""
    if not data:
        return None
    message = None
    if (sport, dport) in DHCP_PORTS:
        message = wire_dhcp.decode(data)
    elif dport == VXLAN_PORT:
        message = _vxlan_in(data)
    elif DNS_PORT in (sport, dport):
        message = wire_dns.decode(data)
    return Raw(data) if message is None else message


def _vxlan_in(data: bytes) -> Vxlan | None:
    if len(data) < 8 + 14:
        return None
    flags, word = struct.unpack_from('!B3xI', data)
    if flags != VXLAN_FLAGS or data[1:4] != b'\0\0\0' or word & 0xFF:
        return None
    frame = decode(data[8:])
    return None if frame is None else Vxlan(word >> 8, frame)
