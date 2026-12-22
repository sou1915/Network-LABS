"""Frames and packets as plain data.

Packets are objects, not bytes, but every header field a learner can see in a
real capture is here, and `size` is the real size in bytes. A frame that came from outside the
lab keeps every bit it had (see `wire`): what the lab does not read is kept as Raw bytes.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from ipaddress import IPv4Address
from typing import Union

from .dhcp import Dhcp
from .dns import Dns
from .mac import Mac
from .ospf import Ospf

ETHERTYPE_IPV4 = 0x0800
ETHERTYPE_ARP = 0x0806
ETHERTYPE_VLAN = 0x8100
ETHERTYPE_IPV6 = 0x86DD
ETHERTYPE_LLDP = 0x88CC
LARGEST_LENGTH = 1500  # an EtherType this small is an IEEE 802.3 length (LLC follows)

ARP_REQUEST = 1
ARP_REPLY = 2

PROTO_ICMP = 1
PROTO_IGMP = 2
PROTO_TCP = 6
PROTO_UDP = 17
PROTO_EIGRP = 88

# TCP's flags (RFC 9293, 3.1)
TCP_FIN, TCP_SYN, TCP_RST, TCP_PSH, TCP_ACK = 0x01, 0x02, 0x04, 0x08, 0x10

IP_DONT_FRAGMENT = 0x2  # the DF and MF bits of the flags field
IP_MORE_FRAGMENTS = 0x1

ICMP_ECHO_REPLY = 0
ICMP_UNREACHABLE = 3
ICMP_ECHO_REQUEST = 8
ICMP_TIME_EXCEEDED = 11

UNREACHABLE_NET = 0
UNREACHABLE_HOST = 1
UNREACHABLE_PROTOCOL = 2
UNREACHABLE_PORT = 3
UNREACHABLE_ADMIN = 13

ETHERNET_MIN_FRAME = 64
VXLAN_PORT = 4789  # IANA's UDP port for VXLAN (RFC 7348)


@dataclass(frozen=True)
class Raw:
    """Bytes the lab carries without reading them (IPv6, LLDP, a fragment, or a header it cannot
    take apart): a switch forwards them and a router routes them as they came."""

    data: bytes
    length: int | None = None  # the whole length, when DATA is only its beginning (a quote)

    @property
    def size(self) -> int:
        return len(self.data) if self.length is None else self.length


@dataclass(frozen=True)
class Arp:
    """An ARP request or reply (RFC 826) for IPv4 over Ethernet."""

    op: int
    sender_mac: Mac
    sender_ip: IPv4Address
    target_mac: Mac
    target_ip: IPv4Address

    @property
    def size(self) -> int:
        return 28


@dataclass(frozen=True)
class Icmp:
    """An ICMP message. An error message quotes the packet it is about: in an error, IDENT and
    SEQ hold the message's second word (unused, or the next-hop MTU of a "fragmentation
    needed")."""

    type: int
    code: int = 0
    ident: int = 0
    seq: int = 0
    data: int = 0
    quoted: Ipv4 | None = None
    content: bytes | None = None  # the DATA bytes when known; zeros on the wire otherwise
    quote: bytes | None = None  # an error's quotation as it came from outside the lab

    @property
    def size(self) -> int:
        if self.quote is not None:
            return 8 + len(self.quote)
        if self.quoted is not None:  # the quoted IP header and the first 8 bytes of its payload
            return 8 + self.quoted.header + min(8, self.quoted.payload.size)
        return 8 + self.data

    @property
    def is_error(self) -> bool:
        return self.type in (ICMP_UNREACHABLE, ICMP_TIME_EXCEEDED)


@dataclass(frozen=True)
class Udp:
    """A UDP datagram: `data` is the payload size, `payload` a message object when modelled
    (Dhcp, Dns, Vxlan), Raw bytes, or None when only the size is known (zeros on the wire)."""

    sport: int
    dport: int
    data: int = 0
    payload: object = None
    # whether it carries a checksum (RFC 768: zero is none, over IPv4); None: as the lab's
    # devices send it, none for VXLAN (RFC 7348, 5) and one otherwise
    checksum: bool | None = None

    @property
    def size(self) -> int:
        return 8 + self.data


@dataclass(frozen=True)
class Tcp:
    """A TCP segment (RFC 9293). DATA is the bytes it carries, OPTIONS those between the header
    and the data, padded to four (see wire_tcp)."""

    sport: int
    dport: int
    seq: int
    ack: int = 0
    flags: int = 0
    window: int = 0
    data: bytes = b''
    options: bytes = b''
    urgent: int = 0
    reserved: int = 0  # the four bits after the data offset

    @property
    def size(self) -> int:
        return 20 + len(self.options) + len(self.data)


Transport = Union[Icmp, Udp, Tcp, Ospf, Raw]


@dataclass(frozen=True)
class Ipv4:
    """An IPv4 packet (RFC 791). A fragment's payload is Raw: the lab does not reassemble."""

    src: IPv4Address
    dst: IPv4Address
    proto: int
    payload: Transport
    ttl: int = 64
    ident: int = 0
    tos: int = 0
    flags: int = 0  # IP_DONT_FRAGMENT, IP_MORE_FRAGMENTS
    frag: int = 0  # the fragment offset, in units of 8 bytes
    options: bytes = b''

    @property
    def header(self) -> int:
        return 20 + len(self.options)

    @property
    def size(self) -> int:
        return self.header + self.payload.size


Payload = Union[Arp, Ipv4, Raw]


@dataclass(frozen=True)
class Frame:
    """An Ethernet II frame, with an 802.1Q tag when `vlan` is set. An `ethertype` of 1500
    or less is an IEEE 802.3 length, and the LLC data after it Raw bytes."""

    dst: Mac
    src: Mac
    ethertype: int
    payload: Payload
    vlan: int | None = None
    pcp: int = 0  # the tag's priority and DEI bits (its top four)
    trailer: bytes = b''  # what followed the payload when it came from outside (padding)

    @property
    def content(self) -> int:
        """Header, tag, payload and trailer: what VXLAN carries of it (no padding, no FCS)."""
        tag = 4 if self.vlan is not None else 0
        return 14 + tag + self.payload.size + len(self.trailer)

    @property
    def size(self) -> int:
        """On the wire: header, tag, payload and FCS, padded to the 64-byte minimum."""
        return max(ETHERNET_MIN_FRAME, self.content + 4)


@dataclass(frozen=True)
class Vxlan:
    """A VXLAN header (RFC 7348) and the Ethernet frame it carries, without its FCS."""

    vni: int
    frame: Frame

    @property
    def size(self) -> int:
        return 8 + self.frame.content


def transport_ports(packet: Ipv4) -> tuple[int, int] | None:
    """The source and destination ports of a UDP datagram or a TCP segment (read from its bytes
    when it is Raw: a quote, a first fragment); None for another protocol, or a fragment after
    the first."""
    body = packet.payload
    if isinstance(body, (Udp, Tcp)):
        return body.sport, body.dport
    if isinstance(body, Raw) and packet.proto in (PROTO_TCP, PROTO_UDP) and not packet.frag \
            and len(body.data) >= 4:
        return struct.unpack_from('!HH', body.data)
    return None


def tcp_flags(packet: Ipv4) -> int:
    """A TCP segment's flags (0 for anything else)."""
    body = packet.payload
    if isinstance(body, Tcp):
        return body.flags
    if packet.proto == PROTO_TCP and isinstance(body, Raw) and not packet.frag \
            and len(body.data) >= 14:
        return body.data[13]
    return 0


ETHER_NAMES = {ETHERTYPE_ARP: 'ARP', ETHERTYPE_IPV4: 'IPv4', ETHERTYPE_IPV6: 'IPv6',
               ETHERTYPE_LLDP: 'LLDP'}
IP_NAMES = {PROTO_ICMP: 'ICMP', PROTO_IGMP: 'IGMP', PROTO_TCP: 'TCP', PROTO_UDP: 'UDP',
            PROTO_EIGRP: 'EIGRP', 89: 'OSPF'}


def protocol_name(frame: Frame) -> str:
    """ARP, ICMP, OSPF, DHCP, VXLAN, UDP, TCP, or for what the lab carries without reading it
    IPv6, LLC...: what a capture's protocol column would say."""
    packet = frame.payload
    if isinstance(packet, Arp):
        return 'ARP'
    if not isinstance(packet, Ipv4):
        if frame.ethertype <= LARGEST_LENGTH:
            return 'LLC'
        return ETHER_NAMES.get(frame.ethertype, f'0x{frame.ethertype:04x}')
    body = packet.payload
    if isinstance(body, Icmp):
        return 'ICMP'
    if isinstance(body, Ospf):
        return 'OSPF'
    if isinstance(body, Udp):
        if isinstance(body.payload, Dhcp):
            return 'DHCP'
        if isinstance(body.payload, Vxlan):
            return 'VXLAN'
        if isinstance(body.payload, Dns):
            return 'DNS'
        return 'UDP'
    return IP_NAMES.get(packet.proto, 'IPv4')
