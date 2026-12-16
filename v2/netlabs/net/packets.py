"""Frames and packets as plain data.

Packets are objects, not bytes, but every header field a learner can see in a
real capture is here, and `size` is the real size in bytes.
"""

from __future__ import annotations

from dataclasses import dataclass
from ipaddress import IPv4Address
from typing import Union

from .dhcp import Dhcp
from .mac import Mac
from .ospf import Ospf

ETHERTYPE_IPV4 = 0x0800
ETHERTYPE_ARP = 0x0806

ARP_REQUEST = 1
ARP_REPLY = 2

PROTO_ICMP = 1
PROTO_TCP = 6
PROTO_UDP = 17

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
    """An ICMP message. An error message quotes the packet it is about."""

    type: int
    code: int = 0
    ident: int = 0
    seq: int = 0
    data: int = 0
    quoted: Ipv4 | None = None

    @property
    def size(self) -> int:
        if self.quoted is not None:
            return 8 + 20 + 8  # the quoted IP header and the first 8 bytes of its payload
        return 8 + self.data

    @property
    def is_error(self) -> bool:
        return self.type in (ICMP_UNREACHABLE, ICMP_TIME_EXCEEDED)


@dataclass(frozen=True)
class Udp:
    """A UDP datagram: `data` is the payload size, `payload` a message object when modelled."""

    sport: int
    dport: int
    data: int = 0
    payload: object = None

    @property
    def size(self) -> int:
        return 8 + self.data


Transport = Union[Icmp, Udp, Ospf]


@dataclass(frozen=True)
class Ipv4:
    """An IPv4 packet (RFC 791), without options."""

    src: IPv4Address
    dst: IPv4Address
    proto: int
    payload: Transport
    ttl: int = 64
    ident: int = 0
    tos: int = 0

    @property
    def size(self) -> int:
        return 20 + self.payload.size


Payload = Union[Arp, Ipv4]


@dataclass(frozen=True)
class Frame:
    """An Ethernet II frame, with an 802.1Q tag when `vlan` is set."""

    dst: Mac
    src: Mac
    ethertype: int
    payload: Payload
    vlan: int | None = None

    @property
    def size(self) -> int:
        """On the wire: header, tag, payload and FCS, padded to the 64-byte minimum."""
        tag = 4 if self.vlan is not None else 0
        return max(ETHERNET_MIN_FRAME, 14 + tag + self.payload.size + 4)


@dataclass(frozen=True)
class Vxlan:
    """A VXLAN header (RFC 7348) and the Ethernet frame it carries, without its FCS."""

    vni: int
    frame: Frame

    @property
    def size(self) -> int:
        tag = 4 if self.frame.vlan is not None else 0
        return 8 + 14 + tag + self.frame.payload.size


def protocol_name(frame: Frame) -> str:
    """ARP, ICMP, OSPF, DHCP, VXLAN or UDP: what a capture's protocol column would say."""
    packet = frame.payload
    if isinstance(packet, Arp):
        return 'ARP'
    if isinstance(packet.payload, Icmp):
        return 'ICMP'
    if isinstance(packet.payload, Ospf):
        return 'OSPF'
    if isinstance(packet.payload.payload, Dhcp):
        return 'DHCP'
    if isinstance(packet.payload.payload, Vxlan):
        return 'VXLAN'
    return 'UDP'
