"""A Layer 2 switch: VLAN-aware learning bridge, DTP, and VLAN interfaces for management."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, replace
from ipaddress import IPv4Interface

from ..engine.port import Port
from ..engine.scheduler import SECOND
from ..net.mac import Mac, MacPool
from .base import Device
from .catalogue import Model
from .host import check_host_address
from .ipstack import Interface, IpStack
from .profiles import IOS_SWITCH
from .tcp import TcpStack
from .tcp_profiles import IOS_SERVICES

MAC_AGING = 300 * SECOND  # Catalyst default
ALL_VLANS = frozenset(range(1, 4095))
RESERVED_VLANS = {1002: 'fddi-default', 1003: 'token-ring-default', 1004: 'fddinet-default',
                  1005: 'trnet-default'}
LOOP_MEMORY = 512


@dataclass
class Switchport:
    """A switch port's Layer 2 settings, as `switchport ...` commands set them."""

    mode: str = 'dynamic auto'  # 'access', 'trunk', 'dynamic auto' or 'dynamic desirable'
    access_vlan: int = 1
    native_vlan: int = 1
    allowed: frozenset = ALL_VLANS
    nonegotiate: bool = False


@dataclass
class MacEntry:
    port: str
    learned: int


class Switch(Device):
    """A Catalyst-like switch. Ports leave the factory up, in `dynamic auto` mode, in VLAN 1."""

    kind = 'switch'

    def __init__(self, fabric, name: str, model: Model, macs: MacPool) -> None:
        super().__init__(fabric, name, model, macs)
        self.base_mac = macs.take(model.oui)
        self.vlans: dict[int, str] = {1: 'default'}
        self.switchports = {port: Switchport() for port in self.ports}
        self.mac_table: dict[tuple[int, Mac], MacEntry] = {}
        self.stack = IpStack(self, IOS_SWITCH)
        self.tcp = TcpStack(self.stack, IOS_SERVICES)
        self.svi_shutdown: dict[int, bool] = {}
        self._seen: OrderedDict[int, object] = OrderedDict()
        self.add_svi(1)

    def macs(self) -> list[Mac]:
        """One per port, then the one its VLAN interfaces share."""
        return super().macs() + [self.base_mac]

    # ---- VLANs and ports ----

    def add_vlan(self, vlan: int, name: str | None = None) -> None:
        if vlan in RESERVED_VLANS or not 1 <= vlan <= 4094:
            raise ValueError(vlan)
        self.vlans[vlan] = name or self.vlans.get(vlan) or f'VLAN{vlan:04d}'

    def remove_vlan(self, vlan: int) -> None:
        if vlan == 1 or vlan in RESERVED_VLANS:
            raise ValueError(vlan)
        self.vlans.pop(vlan, None)
        for key in [key for key in self.mac_table if key[0] == vlan]:
            del self.mac_table[key]

    def set_switchport(self, port: str, **changes) -> None:
        self.switchports[port] = replace(self.switchports[port], **changes)
        self._flush(port)
        peer = self.ports[port].peer
        if peer is not None and isinstance(peer.device, Switch):
            peer.device._flush(peer.name)  # DTP: the other end may change mode too

    def factory_reset(self, shut: bool = True) -> None:
        """As the switch boots: ports back to their defaults, other VLAN interfaces gone, and
        Vlan1 shut down when there is no configuration to read (SHUT). The VLANs stay: a
        Catalyst keeps them in flash (vlan.dat)."""
        self.tcp.reset()
        for vlan in [v for v in self.svi_shutdown if v != 1]:
            self.remove_svi(vlan)
        self.stack.interfaces['Vlan1'].address = None
        self.svi_shutdown[1] = shut
        for name, port in self.ports.items():
            self.switchports[name] = Switchport()
            port.shutdown = False  # unlike a router's, a switch's ports always start up
        self.stack.gateway = None
        self.stack.arp.clear()
        self.stack.changed()
        self._flush()
        self.hostname = self.model.hostname

    def mode(self, port: str) -> str:
        """The port's operating mode: 'trunk' or 'access', after DTP when it negotiates."""
        own = self.switchports[port]
        if own.mode in ('access', 'trunk'):
            return own.mode
        peer = self.ports[port].peer
        if peer is None or not isinstance(peer.device, Switch):
            return 'access'
        other = peer.device.switchports[peer.name]
        if other.nonegotiate or other.mode == 'access':
            return 'access'
        if own.mode == 'dynamic desirable' or other.mode in ('trunk', 'dynamic desirable'):
            return 'trunk'
        return 'access'

    def carries(self, port: str, vlan: int) -> bool:
        """Whether PORT sends and receives frames of VLAN."""
        if vlan not in self.vlans or not self.ports[port].is_up:
            return False
        settings = self.switchports[port]
        if self.mode(port) == 'trunk':
            return vlan in settings.allowed
        return vlan == settings.access_vlan

    def vlan_ports(self, vlan: int) -> list[str]:
        return [port for port in self.ports if self.carries(port, vlan)]

    # ---- the bridge ----

    def receive(self, frame, port: Port) -> None:
        vlan = self._ingress_vlan(frame, port.name)
        if vlan is None:
            self.note('switch.wrong-vlan', port=port.name, vlan=frame.vlan)
            return
        if self._looped(frame):
            self.note('switch.loop', port=port.name)
            return
        self._learn(frame.src, vlan, port.name)
        self._forward(replace(frame, vlan=None), vlan, port.name)

    def _ingress_vlan(self, frame, port: str) -> int | None:
        settings = self.switchports[port]
        if self.mode(port) == 'trunk':
            vlan = settings.native_vlan if frame.vlan is None else frame.vlan
        elif frame.vlan is None:
            vlan = settings.access_vlan
        else:
            return None  # an access port drops tagged frames
        return vlan if self.carries(port, vlan) else None

    def _looped(self, frame) -> bool:
        """A frame coming back to this switch: there is a loop (no spanning tree yet)."""
        key = id(frame.payload)
        if key in self._seen:
            return True
        self._seen[key] = frame.payload  # holding it keeps its id unique
        if len(self._seen) > LOOP_MEMORY:
            self._seen.popitem(last=False)
        return False

    def _learn(self, mac: Mac, vlan: int, port: str) -> None:
        if mac.is_multicast:
            return
        entry = self.mac_table.get((vlan, mac))
        if entry is None or entry.port != port:
            self.note('switch.learn', mac=mac, vlan=vlan, port=port)
        self.mac_table[(vlan, mac)] = MacEntry(port, self.clock.now)

    def lookup(self, mac: Mac, vlan: int) -> str | None:
        entry = self.mac_table.get((vlan, mac))
        if entry is None:
            return None
        if self.clock.now - entry.learned > MAC_AGING:
            del self.mac_table[(vlan, mac)]
            return None
        return entry.port

    def _forward(self, frame, vlan: int, ingress: str | None) -> None:
        svi = self.stack.interfaces.get(f'Vlan{vlan}')
        from_cpu = ingress is None
        if svi is not None and not from_cpu and svi.is_up:
            if frame.dst == svi.mac or frame.dst.is_multicast:
                self.stack.receive(frame, svi)
            if frame.dst == svi.mac:
                return
        out = None if frame.dst.is_multicast else self.lookup(frame.dst, vlan)
        if out is None:
            ports = [port for port in self.vlan_ports(vlan) if port != ingress]
            self.note('switch.flood', vlan=vlan, ports=ports, dst=frame.dst)
            for port in ports:
                self._egress(frame, vlan, port)
        elif out == ingress:
            self.note('switch.filter', port=out)
        elif self.carries(out, vlan):
            self.note('switch.forward', port=out, dst=frame.dst)
            self._egress(frame, vlan, out)

    def _egress(self, frame, vlan: int, port: str) -> None:
        settings = self.switchports[port]
        tagged = self.mode(port) == 'trunk' and vlan != settings.native_vlan
        self.ports[port].send(replace(frame, vlan=vlan if tagged else None))

    def _flush(self, port: str | None = None) -> None:
        for key in [k for k, e in self.mac_table.items() if port is None or e.port == port]:
            del self.mac_table[key]

    def port_changed(self, port: Port) -> None:
        if not port.is_up:
            self._flush(port.name)
        self.stack.changed()
        super().port_changed(port)

    # ---- VLAN interfaces (SVI) ----

    def add_svi(self, vlan: int) -> Interface:
        name = f'Vlan{vlan}'
        if name not in self.stack.interfaces:
            self.svi_shutdown[vlan] = vlan == 1  # interface Vlan1 leaves the factory shut down
            interface = Interface(name, self.base_mac, lambda: self._svi_up(vlan),
                                  lambda frame: self._svi_send(frame, vlan))
            self.stack.add_interface(interface)
        return self.stack.interfaces[name]

    def remove_svi(self, vlan: int) -> None:
        self.stack.interfaces.pop(f'Vlan{vlan}', None)
        self.svi_shutdown.pop(vlan, None)
        self.stack.changed()

    def set_svi_address(self, vlan: int, address: IPv4Interface | None) -> None:
        if address is not None:
            check_host_address(address)
        self.add_svi(vlan).address = address
        self.stack.arp.clear()
        self.stack.changed()

    def _svi_up(self, vlan: int) -> bool:
        """Up when not shut down, its VLAN exists, and a port carries the VLAN."""
        if self.svi_shutdown.get(vlan, True) or vlan not in self.vlans:
            return False
        return bool(self.vlan_ports(vlan))

    def _svi_send(self, frame, vlan: int) -> bool:
        if not self._svi_up(vlan):
            return False
        self._forward(frame, vlan, None)
        return True
