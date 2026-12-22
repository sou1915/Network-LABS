"""A FortiGate firewall in NAT mode: routed interfaces, static routes, and the firewall
(firewall.py, fw_sessions.py) between them.

Its interfaces leave the factory up (`set status up` is the default), with no address.
"""

from __future__ import annotations

from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Interface, IPv4Network

from ..engine.port import Port
from ..net.mac import MacPool
from . import routing
from .base import Device
from .catalogue import Model
from .fw_sessions import Firewall
from .fw_tcp import SERVICES
from .host import check_host_address
from .ipstack import Interface, IpStack
from .profiles import FORTIOS
from .router import OverlapError
from .tcp import TcpStack

STATIC_DISTANCE = 10  # config router static: distance 10 by default


@dataclass
class StaticEntry:
    """One line of config router static, as typed: it routes once it can."""

    seq: int
    dst: IPv4Network = routing.DEFAULT_NETWORK
    gateway: IPv4Address = IPv4Address(0)
    device: str = ''
    distance: int = STATIC_DISTANCE
    priority: int = 1
    status: str = 'enable'
    blackhole: bool = False
    comment: str = ''


class FortiGate(Device):
    """A FortiGate: a router whose forwarding goes through its firewall policies."""

    kind = 'firewall'

    def __init__(self, fabric, name: str, model: Model, macs: MacPool) -> None:
        super().__init__(fabric, name, model, macs)
        self.stack = IpStack(self, FORTIOS)
        self.tcp = TcpStack(self.stack, SERVICES)
        self.status: dict[str, str] = {}  # set status up/down, by interface
        for port in self.ports.values():
            self.status[port.name] = 'up'
            self.stack.add_interface(Interface(port.name, port.mac, _up(self, port), port.send))
        self.firewall = Firewall(self)
        self.stack.translator = self.firewall
        self.routes: list[StaticEntry] = []
        self.dns: list[IPv4Address] = []  # config system dns: primary, secondary

    def interface(self, name: str) -> Interface:
        return self.stack.interfaces[name]

    def set_address(self, name: str, address: IPv4Interface | None) -> None:
        """Give interface NAME an address (None: 0.0.0.0 0.0.0.0). No two interfaces share
        a subnet."""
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

    def set_status(self, name: str, status: str) -> None:
        self.status[name] = status
        port = self.ports[name]
        if status == 'down':
            self.stack.interface_down(name)
        self.stack.changed()
        self.port_changed(port)

    def set_routes(self, entries: list[StaticEntry]) -> None:
        """The static routes, as config router static holds them."""
        self.routes = list(entries)
        statics = []
        for entry in self.routes:
            if entry.status != 'enable' or entry.blackhole:
                continue
            gateway = entry.gateway if int(entry.gateway) else None
            if gateway is None and not entry.device:
                continue
            statics.append(routing.StaticRoute(entry.dst, gateway, entry.device or None,
                                               entry.distance))
        self.stack.statics = statics
        self.stack.changed()

    def factory_reset(self) -> None:
        """As the FortiGate boots on an empty configuration."""
        for name in self.status:
            self.status[name] = 'up'
            self.interface(name).address = None
        self.tcp.reset()
        self.firewall.reset()
        self.routes.clear()
        self.stack.statics.clear()
        self.stack.arp.clear()
        self.dns.clear()
        self.stack.changed()
        self.hostname = self.model.hostname

    def receive(self, frame, port: Port) -> None:
        if self.status.get(port.name) == 'down' or frame.vlan is not None:
            return
        interface = self.stack.interfaces[port.name]
        if frame.dst != interface.mac and not frame.dst.is_broadcast \
                and frame.dst not in interface.groups:
            return
        self.stack.receive(frame, interface)

    def port_changed(self, port: Port) -> None:
        if not port.is_up or self.status.get(port.name) == 'down':
            self.stack.interface_down(port.name)
        self.stack.changed()
        super().port_changed(port)


def _up(device: FortiGate, port: Port):
    return lambda: port.is_up and device.status.get(port.name) != 'down'
