"""An nve interface: an IOS XE router's VXLAN tunnel endpoint (VTEP).

It takes its address from its source interface (a loopback, as a rule). For each VNI it is a
member of, it lists the VTEPs that the VNI's flooded frames go to: static ingress
replication, one unicast copy per VTEP. A frame leaves in a UDP datagram to port 4789, behind
a VXLAN header that carries its VNI (RFC 7348); the bridge domains (bridging.py) decide which
frames go where.
"""

from __future__ import annotations

import zlib
from ipaddress import IPv4Address

from ..net.packets import PROTO_UDP, VXLAN_PORT, Udp, Vxlan

FIRST_SOURCE_PORT = 49152  # RFC 7348: the source port comes from a hash, in 49152-65535
SOURCE_PORTS = 16384


class Nve:
    """`interface nve1`: its state, its source interface, and its VNIs."""

    def __init__(self, router, name: str) -> None:
        self.router = router
        self.name = name
        self.shutdown = False
        self.source: str | None = None  # its source interface: Loopback0
        self.members: dict[int, list[IPv4Address]] = {}  # VNI: its ingress-replication VTEPs

    @property
    def address(self) -> IPv4Address | None:
        """Its VTEP address: its source interface's, while that interface is up."""
        interface = self.router.stack.interfaces.get(self.source or '')
        if interface is None or interface.address is None or not interface.is_up:
            return None
        return interface.address.ip

    def send(self, vni: int, frame, peer: IPv4Address) -> None:
        """FRAME in VXLAN, to the VTEP PEER."""
        source = self.address
        if self.shutdown:
            self.router.note('vxlan.down', nve=self.name)
            return
        if source is None:
            self.router.note('vxlan.no-source', nve=self.name, interface=self.source or '—')
            return
        vxlan = Vxlan(vni, frame)
        udp = Udp(source_port(frame), VXLAN_PORT, vxlan.size, vxlan)
        self.router.note('vxlan.out', vni=vni, peer=peer, src=source)
        self.router.stack.send(peer, PROTO_UDP, udp, src=source)


def source_port(frame) -> int:
    """The outer UDP source port, from a hash of the inner frame's addresses: one
    conversation keeps one port, and two conversations likely take two."""
    key = frame.src.value.to_bytes(6, 'big') + frame.dst.value.to_bytes(6, 'big')
    return FIRST_SOURCE_PORT + zlib.crc32(key) % SOURCE_PORTS
