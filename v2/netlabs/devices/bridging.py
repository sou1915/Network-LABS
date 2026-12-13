"""Bridging on an IOS XE router: Ethernet service instances on its ports, and bridge
domains that switch frames between them and, over VXLAN, to other VTEPs (vxlan.py).

A service instance (an EFP) takes the frames of its port that match its encapsulation
(untagged, or one 802.1Q VLAN); `rewrite ingress tag pop 1 symmetric` takes the tag off as a
frame comes in and puts it back as it leaves. A bridge domain learns where each MAC address
is (a service instance, or a VTEP behind its VNI) and floods what it does not know: to its
other service instances and, by ingress replication, to each VTEP its VNI lists.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field, replace
from ipaddress import IPv4Address

from ..engine.scheduler import SECOND
from ..net.mac import Mac
from ..net.packets import VXLAN_PORT, Vxlan
from .vxlan import Nve

AGING = 300  # seconds a learned address stays without traffic (Aging-Timer: 300 second(s))
LOOP_MEMORY = 512


@dataclass
class ServiceInstance:
    """`service instance 1 ethernet` on a port: the frames it takes."""

    port: str
    number: int
    encapsulation: str | None = None  # 'untagged' or 'dot1q'; None: it takes no frame
    vlan: int | None = None
    pop: bool = False  # rewrite ingress tag pop 1 symmetric

    @property
    def key(self) -> tuple[str, int]:
        return self.port, self.number

    @property
    def pseudoport(self) -> str:
        """GigabitEthernet2.EFP1, as show bridge-domain names it."""
        return f'{self.port}.EFP{self.number}'

    def matches(self, frame) -> bool:
        if self.encapsulation == 'untagged':
            return frame.vlan is None
        return self.encapsulation == 'dot1q' and frame.vlan == self.vlan


@dataclass(frozen=True)
class Remote:
    """Where a MAC address is when it lives behind another VTEP."""

    nve: str
    vni: int
    source: IPv4Address  # this router's VTEP address
    peer: IPv4Address  # the VTEP the address came from


@dataclass
class Learned:
    where: ServiceInstance | Remote
    seen: int  # lab time of its last frame


@dataclass
class BridgeDomain:
    number: int
    vni: int | None = None
    members: list = field(default_factory=list)  # (port, number) of its service instances
    macs: dict = field(default_factory=dict)  # Mac: Learned, in the order learned


class Bridging:
    """A router's service instances, bridge domains and nve interfaces."""

    def __init__(self, router) -> None:
        self.router = router
        self.services: dict[tuple[str, int], ServiceInstance] = {}
        self.domains: dict[int, BridgeDomain] = {}
        self.nves: dict[str, Nve] = {}
        self._seen: OrderedDict[int, object] = OrderedDict()

    @property
    def clock(self):
        return self.router.clock

    def reset(self) -> None:
        self.services.clear()
        self.domains.clear()
        self.nves.clear()
        self.router.stack.udp.pop(VXLAN_PORT, None)

    # ---- configuration ----

    def service(self, port: str, number: int) -> ServiceInstance:
        key = (port, number)
        if key not in self.services:
            self.services[key] = ServiceInstance(port, number)
        return self.services[key]

    def remove_service(self, port: str, number: int) -> None:
        self.services.pop((port, number), None)
        self._forget(lambda where: getattr(where, 'key', None) == (port, number))

    def clash(self, service: ServiceInstance, encapsulation: str, vlan: int | None):
        """Another service instance of the port that takes the same frames, or None."""
        for other in self.services.values():
            if other is not service and other.port == service.port and \
                    other.encapsulation == encapsulation and other.vlan == vlan:
                return other
        return None

    def domain(self, number: int) -> BridgeDomain:
        if number not in self.domains:
            self.domains[number] = BridgeDomain(number)
        return self.domains[number]

    def domain_of(self, key: tuple[str, int]) -> BridgeDomain | None:
        for domain in self.domains.values():
            if key in domain.members:
                return domain
        return None

    def domain_of_vni(self, vni: int) -> BridgeDomain | None:
        for domain in self.domains.values():
            if domain.vni == vni:
                return domain
        return None

    def nve(self, name: str) -> Nve:
        if name not in self.nves:
            self.nves[name] = Nve(self.router, name)
            self.router.stack.udp[VXLAN_PORT] = self._from_vxlan
        return self.nves[name]

    def remove_nve(self, name: str) -> None:
        self.nves.pop(name, None)
        self._forget(lambda where: isinstance(where, Remote) and where.nve == name)
        if not self.nves:
            self.router.stack.udp.pop(VXLAN_PORT, None)

    def nve_of_vni(self, vni: int) -> Nve | None:
        for nve in self.nves.values():
            if vni in nve.members:
                return nve
        return None

    def detach_service(self, domain: BridgeDomain, key: tuple[str, int]) -> None:
        if key in domain.members:
            domain.members.remove(key)
            self._forget(lambda where: getattr(where, 'key', None) == key)

    def forget_vni(self, vni: int) -> None:
        self._forget(lambda where: isinstance(where, Remote) and where.vni == vni)

    def port_down(self, port: str) -> None:
        """A port went down: what was learned through it is forgotten."""
        self._forget(lambda where: getattr(where, 'port', None) == port)

    def _forget(self, gone) -> None:
        for domain in self.domains.values():
            for mac in [mac for mac, learned in domain.macs.items() if gone(learned.where)]:
                del domain.macs[mac]

    def table(self, domain: BridgeDomain) -> list[tuple[Mac, Learned, int]]:
        """Its MAC addresses still alive: (address, where, seconds left)."""
        rows = []
        for mac, learned in list(domain.macs.items()):
            left = AGING - (self.clock.now - learned.seen) // SECOND
            if left <= 0:
                del domain.macs[mac]
            else:
                rows.append((mac, learned, left))
        return rows

    # ---- frames ----

    def take(self, frame, port) -> bool:
        """Bridge FRAME if one of the port's service instances takes it."""
        for service in self.services.values():
            if service.port == port.name and service.matches(frame):
                self._from_service(service, frame)
                return True
        return False

    def _from_service(self, service: ServiceInstance, frame) -> None:
        domain = self.domain_of(service.key)
        if domain is None:
            self.router.note('bridge.no-domain', port=service.port, number=service.number)
            return
        if self._looped(frame):
            self.router.note('switch.loop', port=service.port)
            return
        inner = replace(frame, vlan=None) if service.pop else frame
        self._learn(domain, frame.src, service)
        self._forward(domain, inner, service)

    def _from_vxlan(self, packet, interface) -> None:
        """A VXLAN packet for this router (UDP 4789)."""
        vxlan = packet.payload.payload
        if not isinstance(vxlan, Vxlan):
            return
        nve = next((n for n in self.nves.values() if n.address == packet.dst), None)
        if nve is None:
            self.router.note('vxlan.not-source', dst=packet.dst)
            return
        if nve.shutdown:
            self.router.note('vxlan.down', nve=nve.name)
            return
        domain = self.domain_of_vni(vxlan.vni)
        if vxlan.vni not in nve.members or domain is None:
            self.router.note('vxlan.unknown-vni', vni=vxlan.vni, src=packet.src)
            return
        self.router.note('vxlan.in', vni=vxlan.vni, peer=packet.src, domain=domain.number)
        frame = vxlan.frame
        frame = replace(frame, payload=replace(frame.payload))  # a frame of its own again
        self._looped(frame)  # remembered: should it come back through a loop of cables
        self._learn(domain, frame.src, Remote(nve.name, vxlan.vni, packet.dst, packet.src))
        self._forward(domain, frame, None)

    def _learn(self, domain: BridgeDomain, mac: Mac, where) -> None:
        if mac.is_multicast:
            return
        learned = domain.macs.pop(mac, None)
        if learned is None or learned.where != where:
            self.router.note('bridge.learn', mac=mac, domain=domain.number,
                             where=_where(where))
        domain.macs[mac] = Learned(where, self.clock.now)

    def _lookup(self, domain: BridgeDomain, mac: Mac):
        learned = domain.macs.get(mac)
        if learned is None:
            return None
        if self.clock.now - learned.seen >= AGING * SECOND:
            del domain.macs[mac]
            return None
        return learned.where

    def _forward(self, domain: BridgeDomain, frame, ingress) -> None:
        """INGRESS: the service instance it came from, or None from a VTEP."""
        where = None if frame.dst.is_multicast else self._lookup(domain, frame.dst)
        if where is None:
            self._flood(domain, frame, ingress)
        elif where == ingress or (ingress is None and isinstance(where, Remote)):
            self.router.note('bridge.filter', where=_where(where), vtep=ingress is None)
        elif isinstance(where, Remote):
            nve = self.nves.get(where.nve)
            if nve is not None:
                self.router.note('bridge.forward', dst=frame.dst, where=_where(where))
                nve.send(where.vni, frame, where.peer)
        else:
            self.router.note('bridge.forward', dst=frame.dst, where=_where(where))
            self._out(where, frame)

    def _flood(self, domain: BridgeDomain, frame, ingress) -> None:
        services = [self.services[key] for key in domain.members
                    if key in self.services and self.services[key] is not ingress]
        nve = None if domain.vni is None else self.nve_of_vni(domain.vni)
        peers = [] if nve is None or ingress is None else nve.members[domain.vni]
        names = [service.pseudoport for service in services]
        names += [f'VTEP {peer}' for peer in peers]
        self.router.note('bridge.flood', dst=frame.dst, domain=domain.number, ports=names)
        for service in services:
            self._out(service, frame)
        for peer in peers:
            nve.send(domain.vni, frame, peer)

    def _out(self, service: ServiceInstance, frame) -> None:
        port = self.router.ports[service.port]
        if not port.is_up:
            return
        if service.pop and service.vlan is not None:
            frame = replace(frame, vlan=service.vlan)
        port.send(frame)

    def _looped(self, frame) -> bool:
        """A frame coming back to this router through a loop of cables."""
        key = id(frame.payload)
        if key in self._seen:
            return True
        self._seen[key] = frame.payload  # holding it keeps its id unique
        if len(self._seen) > LOOP_MEMORY:
            self._seen.popitem(last=False)
        return False


def _where(where) -> str:
    if isinstance(where, Remote):
        return f'VTEP {where.peer} (VNI {where.vni})'
    return where.pseudoport
