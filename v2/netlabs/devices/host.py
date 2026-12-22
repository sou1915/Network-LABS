"""A PC or a server: one network card and an IPv4 stack."""

from __future__ import annotations

from ipaddress import IPv4Address, IPv4Interface

from ..engine.port import Port
from ..net.mac import MacPool
from .base import Device
from .catalogue import Model
from .dhcp_client import DhcpClient
from .ipstack import Interface, IpStack
from .profiles import WINDOWS
from .tcp import TcpStack


BROADCAST_IP = IPv4Address('255.255.255.255')


class AddressError(ValueError):
    """An address a PC cannot take."""


class Host(Device):
    """A PC: it answers pings, it does not forward."""

    kind = 'pc'
    profile = WINDOWS  # how its system's IPv4 stack behaves

    def __init__(self, fabric, name: str, model: Model, macs: MacPool) -> None:
        super().__init__(fabric, name, model, macs)
        self.hostname = name
        self.nic = next(iter(self.ports.values()))
        self.stack = IpStack(self, self.profile)
        self.tcp = TcpStack(self.stack)
        self.interface = Interface(self.nic.name, self.nic.mac, self._interface_up,
                                   self.nic.send)
        self.stack.add_interface(self.interface)
        self.dns: IPv4Address | None = None
        self.dhcp = DhcpClient(self)

    def _interface_up(self) -> bool:
        return self.nic.is_up

    @property
    def address(self) -> IPv4Interface | None:
        return self.interface.address

    @property
    def gateway(self) -> IPv4Address | None:
        return self.stack.gateway

    def configure(self, address: IPv4Interface | None, gateway: IPv4Address | None = None,
                  dns: IPv4Address | None = None) -> None:
        """Fixed settings: the card's address, the default gateway and the DNS server (None
        clears them). DHCP stops."""
        self.set_ip(address, gateway, dns)
        self.dhcp.disable()

    def use_dhcp(self) -> None:
        """Obtain the settings automatically."""
        self.dhcp.enable()

    def set_ip(self, address: IPv4Interface | None, gateway: IPv4Address | None = None,
               dns: IPv4Address | None = None) -> None:
        """Put settings on the card, typed or from DHCP. Refused (AddressError) before
        anything changes when no PC can take them."""
        if address is not None:
            check_host_address(address)
        if gateway is not None and gateway == getattr(address, 'ip', None):
            raise AddressError('gateway-is-self')
        self.interface.address = address
        self.stack.gateway = gateway
        self.dns = dns
        self.stack.arp.clear()
        self.stack.changed()

    def receive(self, frame, port: Port) -> None:
        if frame.vlan is not None:
            self.note('nic.tagged', vlan=frame.vlan)
            return
        if frame.dst != self.nic.mac and not frame.dst.is_broadcast:
            self.note('nic.not-mine', dst=frame.dst)
            return
        self.stack.receive(frame, self.interface)

    def port_changed(self, port: Port) -> None:
        if not port.is_up:
            self.stack.interface_down(self.interface.name)
        self.stack.changed()
        super().port_changed(port)
        if port.is_up:
            self.dhcp.link_up()


def check_host_address(address: IPv4Interface) -> None:
    """Refuse what no host can hold: the network or broadcast address of its subnet, or an
    address that is not unicast."""
    ip = address.ip
    if ip.is_multicast or ip.is_unspecified or ip.is_loopback or ip == BROADCAST_IP:
        raise AddressError('not-unicast')
    network = address.network
    if network.prefixlen < 31 and ip in (network.network_address, network.broadcast_address):
        raise AddressError('network-or-broadcast')
