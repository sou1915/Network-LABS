"""A router: routed ports, 802.1Q subinterfaces, loopbacks, and an IPv4 stack that forwards.
An IOS XE router also bridges: service instances, bridge domains and VXLAN (bridging.py)."""

from __future__ import annotations

from dataclasses import replace
from ipaddress import IPv4Interface

from ..engine.port import Port
from ..net.mac import Mac, MacPool
from .acl import AccessGroups, AccessList
from .base import Device
from .bridging import Bridging
from .catalogue import Model
from .dhcp_server import DhcpServer
from .host import AddressError, check_host_address
from .ipstack import Interface, IpStack
from .nat import Nat
from .ospf import OspfManager
from .profiles import IOS_ROUTER
from .tcp import TcpStack
from .tcp_profiles import IOS_SERVICES


class Subinterface:
    """GigabitEthernet0/0.10: a logical interface on a port, for one 802.1Q VLAN."""

    def __init__(self, router: Router, port: Port, name: str) -> None:
        self.router = router
        self.port = port
        self.name = name
        self.vlan: int | None = None
        self.native = False
        self.shutdown = False
        self.interface = Interface(name, port.mac, self.is_up, self.transmit)

    def is_up(self) -> bool:
        return self.port.is_up and not self.shutdown and self.vlan is not None

    def transmit(self, frame) -> bool:
        tag = None if self.native else self.vlan
        return self.port.send(replace(frame, vlan=tag))


class Loopback:
    """Loopback0: an interface of the router alone, up unless shut down. Nothing leaves by it."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.shutdown = False
        self.interface = Interface(name, NO_MAC, self.is_up, self.transmit)
        self.interface.sink = True

    def is_up(self) -> bool:
        return not self.shutdown

    def transmit(self, frame) -> bool:
        return False


NO_MAC = Mac(0)


class Router(Device):
    """A router. Its ports leave the factory shut down, as on a real Cisco router."""

    kind = 'router'

    def __init__(self, fabric, name: str, model: Model, macs: MacPool) -> None:
        super().__init__(fabric, name, model, macs)
        self.stack = IpStack(self, IOS_ROUTER)
        self.tcp = TcpStack(self.stack, IOS_SERVICES)
        self.subinterfaces: dict[str, Subinterface] = {}
        self.loopbacks: dict[str, Loopback] = {}
        self.bridging = Bridging(self) if model.xe else None
        for port in self.ports.values():
            port.shutdown = True
            self.stack.add_interface(Interface(port.name, port.mac, _up(port), port.send))
        self.dhcp = DhcpServer(self)
        self.acls: dict[str, AccessList] = {}  # by number: '1', '1300', '101'
        self.access_groups = AccessGroups(self.acls)
        self.stack.filters = self.access_groups
        self.nat = Nat(self)
        self.stack.translator = self.nat
        self.ospf = OspfManager(self)

    def interface(self, name: str) -> Interface:
        return self.stack.interfaces[name]

    def speed(self, name: str) -> int | None:
        """Mbit/s of interface NAME, as OSPF costs it: what its cable runs at, else its port's.
        None for a loopback."""
        port = self.ports.get(name.partition('.')[0])
        if port is None:
            return None
        return port.link.speed if port.link is not None else port.speed

    def set_address(self, name: str, address: IPv4Interface | None) -> None:
        """Give interface NAME an address (None removes it). No two interfaces share a subnet."""
        interface = self.interface(name)
        if address is not None:
            check_host_address(address)
            for other in self.stack.interfaces.values():
                if other is interface or other.address is None:
                    continue
                if other.address.network.overlaps(address.network):
                    raise OverlapError(other.name, address)
        interface.address = address
        self.stack.arp.forget_interface(name)
        self.stack.changed()

    def add_subinterface(self, name: str) -> Subinterface:
        parent, _, number = name.partition('.')
        if parent not in self.ports or not (number.isascii() and number.isdigit()):
            raise KeyError(name)
        if name not in self.subinterfaces:
            sub = Subinterface(self, self.ports[parent], name)
            self.subinterfaces[name] = sub
            self.stack.add_interface(sub.interface)
        return self.subinterfaces[name]

    def remove_subinterface(self, name: str) -> None:
        sub = self.subinterfaces.pop(name)
        del self.stack.interfaces[name]
        self.nat.roles.pop(name, None)
        self.access_groups.forget(name)
        self.ospf.forget_interface(name)
        self.stack.arp.forget_interface(sub.name)
        self.stack.changed()

    def add_loopback(self, name: str) -> Loopback:
        if name not in self.loopbacks:
            loopback = Loopback(name)
            self.loopbacks[name] = loopback
            self.stack.add_interface(loopback.interface)
        return self.loopbacks[name]

    def remove_loopback(self, name: str) -> None:
        self.loopbacks.pop(name)
        del self.stack.interfaces[name]
        self.nat.roles.pop(name, None)
        self.access_groups.forget(name)
        self.ospf.forget_interface(name)
        self.stack.changed()

    def set_encapsulation(self, name: str, vlan: int, native: bool = False) -> None:
        sub = self.subinterfaces[name]
        for other in self.subinterfaces.values():
            if other is not sub and other.port is sub.port and other.vlan == vlan:
                raise VlanInUseError(other.name, vlan)
        sub.vlan = vlan
        sub.native = native
        self.stack.changed()

    def factory_reset(self, shut: bool = True) -> None:
        """As the router boots: no subinterface, address or route. With no configuration to
        read (SHUT), its ports stay shut down."""
        self.ospf.reset()
        self.tcp.reset()
        for name in list(self.subinterfaces):
            self.remove_subinterface(name)
        for name in list(self.loopbacks):
            self.remove_loopback(name)
        if self.bridging is not None:
            self.bridging.reset()
        for port in self.ports.values():
            self.interface(port.name).address = None
            port.shutdown = shut
        self.stack.statics.clear()
        self.stack.arp.clear()
        self.stack.changed()
        self.dhcp.reset()
        self.acls.clear()
        self.access_groups.bound.clear()
        self.nat.reset()
        self.hostname = self.model.hostname

    def retire(self) -> None:
        super().retire()
        self.ospf.reset()

    def receive(self, frame, port: Port) -> None:
        if self.bridging is not None and self.bridging.take(frame, port):
            return
        interface = self._ingress(frame, port)
        if interface is None:
            self.note('router.no-interface', port=port.name, vlan=frame.vlan)
            return
        if frame.dst != interface.mac and not frame.dst.is_broadcast \
                and frame.dst not in interface.groups:
            return
        self.stack.receive(replace(frame, vlan=None), interface)

    def _ingress(self, frame, port: Port) -> Interface | None:
        for sub in self.subinterfaces.values():
            if sub.port is port and sub.is_up():
                if frame.vlan == sub.vlan or (frame.vlan is None and sub.native):
                    return sub.interface
        if frame.vlan is None:
            return self.stack.interfaces[port.name]
        return None

    def port_changed(self, port: Port) -> None:
        if not port.is_up:
            self.stack.interface_down(port.name)
            for sub in self.subinterfaces.values():
                if sub.port is port:
                    self.stack.interface_down(sub.name)
            if self.bridging is not None:
                self.bridging.port_down(port.name)
        self.stack.changed()
        super().port_changed(port)


def _up(port: Port):
    return lambda: port.is_up


class OverlapError(AddressError):
    """Another interface already has an address in this subnet."""

    def __init__(self, other: str, address: IPv4Interface) -> None:
        super().__init__('overlap')
        self.other = other
        self.address = address


class VlanInUseError(ValueError):
    """Another subinterface of the port already carries this VLAN."""

    def __init__(self, other: str, vlan: int) -> None:
        super().__init__('vlan-in-use')
        self.other = other
        self.vlan = vlan
