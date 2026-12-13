"""The private QEMU link carries Ethernet II, ARP and unfragmented IPv4 echo."""

import struct
from ipaddress import IPv4Address

from netlabs.net.mac import Mac
from netlabs.net.packets import ETHERTYPE_ARP, ETHERTYPE_IPV4, Arp, Frame, Icmp, Ipv4


def checksum(data):
    data += b"\0" * (len(data) % 2)
    total = sum(word for (word,) in struct.iter_unpack("!H", data))
    while total >> 16:
        total = (total & 65535) + (total >> 16)
    return total ^ 65535


def encode(frame):
    p = frame.payload
    header = struct.pack(
        "!6s6sH", bytes(frame.dst.octets()), bytes(frame.src.octets()), frame.ethertype
    )
    if frame.vlan is not None:
        if type(frame.vlan) is not int or not 1 <= frame.vlan <= 4094:
            raise ValueError("VLAN hors plage 1–4094")
        header = header[:12] + struct.pack("!HH", 0x8100, frame.vlan) + header[12:]
    if isinstance(p, Arp):
        body = struct.pack(
            "!HHBBH6s4s6s4s",
            1,
            ETHERTYPE_IPV4,
            6,
            4,
            p.op,
            bytes(p.sender_mac.octets()),
            p.sender_ip.packed,
            bytes(p.target_mac.octets()),
            p.target_ip.packed,
        )
    elif (
        isinstance(p, Ipv4) and isinstance(p.payload, Icmp) and p.payload.type in (0, 8)
    ):
        i = p.payload
        echo = struct.pack("!BBHHH", i.type, 0, 0, i.ident, i.seq) + bytes(i.data)
        ip = struct.pack(
            "!BBHHHBBH4s4s",
            0x45,
            p.tos,
            20 + len(echo),
            p.ident,
            0,
            p.ttl,
            1,
            0,
            p.src.packed,
            p.dst.packed,
        )
        body = (
            ip[:10]
            + struct.pack("!H", checksum(ip))
            + ip[12:]
            + echo[:2]
            + struct.pack("!H", checksum(echo))
            + echo[4:]
        )
    else:
        raise ValueError("Fusion supports ARP and ICMP echo only")
    return (header + body).ljust(60, b"\0")


def decode(raw):
    """Ignore unrelated kernel traffic (notably IPv6 neighbour discovery)."""
    if len(raw) < 42:
        return None
    dst, src, kind = struct.unpack_from("!6s6sH", raw)
    vlan = None
    if kind == 0x8100:
        if len(raw) < 46:
            return None
        tci, kind = struct.unpack_from("!HH", raw, 14)
        vlan = tci & 0x0FFF
        if vlan in (0, 4095):
            return None
        # A single 802.1Q tag. PCP and DEI are outside the V2 frame model.
        raw = raw[:12] + raw[16:]
    if kind == ETHERTYPE_ARP:
        hw, proto, hlen, plen, op, sm, sip, tm, tip = struct.unpack_from(
            "!HHBBH6s4s6s4s", raw, 14
        )
        if (hw, proto, hlen, plen) != (1, ETHERTYPE_IPV4, 6, 4) or op not in (1, 2):
            return None
        payload = Arp(
            op,
            Mac.parse(sm.hex()),
            IPv4Address(sip),
            Mac.parse(tm.hex()),
            IPv4Address(tip),
        )
    elif kind == ETHERTYPE_IPV4:
        ver, tos, length, ident, frag, ttl, proto, _, sip, tip = struct.unpack_from(
            "!BBHHHBBH4s4s", raw, 14
        )
        if (
            (ver, proto) != (0x45, 1)
            or frag & 0x3FFF
            or not 28 <= length <= len(raw) - 14
        ):
            return None
        echo = raw[34 : 14 + length]
        op, code, _, token, seq = struct.unpack_from("!BBHHH", echo)
        if op not in (0, 8) or code or checksum(raw[14:34]) or checksum(echo):
            return None
        payload = Ipv4(
            IPv4Address(sip),
            IPv4Address(tip),
            1,
            Icmp(op, 0, token, seq, len(echo) - 8),
            ttl,
            ident,
            tos,
        )
    else:
        return None
    return Frame(Mac.parse(dst.hex()), Mac.parse(src.hex()), kind, payload, vlan)
