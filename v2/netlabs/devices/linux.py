"""A Linux server (Ubuntu 24.04): the kernel's addresses, routes and neighbours on its card,
and what systemd-networkd does with the card's settings (netplan).

What the kernel does, as captured on the real system (tests/fixtures/linux_ubuntu.json):
- an address on an up card brings its prefix route, "proto kernel scope link src ADDRESS"
  (with the address's metric);
- taking the card down (`ip link set down`) removes every route through it, not its address;
- deleting an address removes the routes whose gateway it reached;
- a neighbour ARP gave up on stays, FAILED.

What networkd does with the settings (DHCP, or an address, a gateway and a DNS server):
- with the card up and its cable in, it adds the address (with its broadcast) and the
  default route "proto static"; from a DHCP lease, the address "dynamic" with metric 100,
  the default route "proto dhcp src ADDRESS metric 100", and routes to the gateway and to
  each DNS server (through the gateway when the server is not on the subnet);
- when the card comes up again it adds what is missing (an address already there stays as
  it is);
- when the cable goes, every address of the card goes, and its routes; when it comes back,
  networkd configures the card again.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from ipaddress import IPv4Address, IPv4Interface, IPv4Network

from ..engine.port import Port
from ..engine.scheduler import SECOND
from . import routing
from .host import Host, check_host_address
from .profiles import LINUX

DHCP_METRIC = 100  # netplan's route metric for DHCP on an Ethernet card (RouteMetric=100)
REACHABLE = 30 * SECOND  # base_reachable_time_ms 30000 (the kernel picks 15 to 45 s)
DEFAULT = IPv4Network('0.0.0.0/0')


@dataclass
class Address:
    """An IPv4 address on the card. ORIGIN: 'manual' (ip addr add), 'static' or 'dhcp'
    (networkd)."""

    interface: IPv4Interface
    broadcast: bool = True
    origin: str = 'manual'

    @property
    def metric(self) -> int:
        return DHCP_METRIC if self.origin == 'dhcp' else 0


@dataclass(frozen=True)
class Route:
    """A route of the main table. PROTO: 'boot' (typed), 'static' and 'dhcp' (networkd),
    'kernel' (an address's prefix route)."""

    network: IPv4Network
    gateway: IPv4Address | None = None
    proto: str = 'boot'
    src: IPv4Address | None = None
    metric: int = 0

    @property
    def scope(self) -> str:
        return 'link' if self.gateway is None else 'global'


@dataclass
class Netplan:
    """The card's settings, as the netplan file gives them to networkd."""

    dhcp: bool = True
    address: IPv4Interface | None = None
    gateway: IPv4Address | None = None
    dns: list[IPv4Address] = field(default_factory=list)


class LinuxHost(Host):
    """A server running Ubuntu: one card, managed by networkd."""

    profile = LINUX

    def __init__(self, fabric, name, model, macs) -> None:
        self.admin_up = True  # IFF_UP: `ip link set up/down`
        super().__init__(fabric, name, model, macs)
        self.addresses: list[Address] = []
        self.routes: list[Route] = []  # besides the prefix routes of the addresses
        self.netplan = Netplan()
        self.asked: set[IPv4Address] = set()  # neighbours this host sent an ARP request to
        self.failed: dict[IPv4Address, int] = {}  # neighbours ARP gave up on: FAILED
        self.dhcp.enable()  # the installer's default: DHCP on the card

    def _interface_up(self) -> bool:
        return self.admin_up and self.nic.is_up

    def note(self, code: str, /, **data) -> None:
        if code == 'arp.request':
            self.asked.add(data['target'])
        elif code == 'arp.failed':
            self.failed[data['target']] = self.clock.now
            self.asked.discard(data['target'])
        elif code == 'arp.learn':
            self.failed.pop(data['ip'], None)
        super().note(code, **data)
        if code == 'dhcp.bound':  # the lease is kept now: its routes, every DNS server's too
            self._networkd()

    # ---- the kernel's tables ----

    def table(self) -> list[Route]:
        """The main table as `ip route` lists it: by destination, then metric."""
        routes = list(self.routes)
        if self.admin_up:
            for address in self.addresses:
                network = address.interface.network
                if network.prefixlen < 32:
                    routes.append(Route(network, None, 'kernel', address.interface.ip,
                                        address.metric))
        return sorted(routes, key=lambda route: (int(route.network.network_address),
                                                 route.network.prefixlen, route.metric))

    def neighbours(self) -> list[tuple[IPv4Address, object, str]]:
        """(address, MAC or None, state) of each neighbour, as `ip neigh` shows them."""
        rows = []
        now = self.clock.now
        for entry in self.stack.arp:
            if entry.mac is None:
                rows.append((entry.ip, None, 'INCOMPLETE'))
            elif entry.ip in self.asked and now - entry.learned < REACHABLE:
                rows.append((entry.ip, entry.mac, 'REACHABLE'))
            else:
                rows.append((entry.ip, entry.mac, 'STALE'))
        rows += [(ip, None, 'FAILED') for ip in self.failed if self.stack.arp.get(ip) is None]
        return sorted(rows, key=lambda row: row[0])

    def lease_left(self) -> int | None:
        """Seconds left on the DHCP lease (valid_lft), None without one."""
        lease = self.dhcp.lease if self.dhcp.enabled else None
        if lease is None or lease.expires is None:
            return None
        return max(0, (lease.expires - self.clock.now) // SECOND)

    # ---- what `ip` changes (each returns None, or the key of the kernel's refusal) ----

    def add_address(self, interface: IPv4Interface, broadcast: bool = False,
                    origin: str = 'manual') -> str | None:
        if any(each.interface.ip == interface.ip for each in self.addresses):
            return 'address-exists'
        if self.addresses:
            return 'one-address'  # the lab's limit, said as such
        self.addresses.append(Address(interface, broadcast, origin))
        self._sync()
        return None

    def delete_address(self, interface: IPv4Interface | None) -> str | None:
        """Delete INTERFACE (None: every address, `ip addr flush`)."""
        gone = [each for each in self.addresses
                if interface is None or each.interface == interface]
        if not gone and interface is not None:
            return 'address-not-found'
        for address in gone:
            self.addresses.remove(address)
            network = address.interface.network
            self.routes = [route for route in self.routes
                           if route.gateway not in network and route.src != address.interface.ip]
        self._sync()
        return None

    def add_route(self, route: Route) -> str | None:
        if any(each.network == route.network and each.metric == route.metric
               for each in self.table()):
            return 'route-exists'
        if route.gateway is not None and not self._on_link(route.gateway):
            return 'invalid-gateway'
        if not self.admin_up:
            return 'invalid-gateway'
        self.routes.append(route)
        self._sync()
        return None

    def delete_route(self, network: IPv4Network, gateway: IPv4Address | None = None,
                     metric: int | None = None) -> str | None:
        for route in self.table():
            if route.network != network or gateway is not None and route.gateway != gateway:
                continue
            if metric is not None and route.metric != metric:
                continue
            if route.proto == 'kernel':
                return 'kernel-route'  # the lab keeps an address's prefix route: it says so
            self.routes.remove(route)
            self._sync()
            return None
        return 'no-such-route'

    def set_link(self, up: bool) -> None:
        if up == self.admin_up:
            return
        self.admin_up = up
        self.note('port.up' if up else 'port.down', port=self.nic.name, admin=not up)
        if up:
            self._networkd()
        else:
            self.routes = []
            self.stack.interface_down(self.interface.name)
        self._sync()

    def _on_link(self, ip: IPv4Address) -> bool:
        return any(ip in route.network and route.gateway is None for route in self.table())

    def _sync(self) -> None:
        """Give the IPv4 stack the card's address and the routes."""
        self.interface.address = self.addresses[0].interface if self.addresses else None
        self.stack.gateway = None
        self.stack.statics = [
            routing.StaticRoute(route.network, None, self.nic.name, route.metric)
            if route.gateway is None else
            routing.StaticRoute(route.network, route.gateway, None, route.metric)
            for route in self.routes]
        self.stack.changed()

    # ---- networkd ----

    def configure(self, address: IPv4Interface | None, gateway: IPv4Address | None = None,
                  dns: IPv4Address | None = None) -> None:
        """Fixed settings (an address, a gateway, a DNS server), applied at once."""
        if address is not None:
            check_host_address(address)
        self.dhcp.disable()
        self.netplan = Netplan(False, address, gateway, [dns] if dns is not None else [])
        self.dns = dns
        self._reset()

    def use_dhcp(self) -> None:
        self.netplan = Netplan()
        self.dns = None
        self._reset()
        self.dhcp.disable()
        self.dhcp.enable()

    def _reset(self) -> None:
        """New settings: the card's configuration starts again from them."""
        self.addresses, self.routes = [], []
        self._sync()
        self._networkd()

    def _networkd(self) -> None:
        """Configure the card from its settings, adding only what is missing."""
        if not (self.admin_up and self.nic.is_up):
            return
        if self.netplan.dhcp:
            lease = self.dhcp.lease
            if lease is not None and self.dhcp.state != 'rebooting':
                self._from_lease(*_settings(lease))
                self._sync()
            return
        plan = self.netplan
        if plan.address is not None and not any(
                each.interface.ip == plan.address.ip for each in self.addresses):
            if not self.addresses:
                self.addresses.append(Address(plan.address, True, 'static'))
        self._sync()
        if plan.gateway is not None and self._on_link(plan.gateway) and not any(
                route.network == DEFAULT for route in self.routes):
            self.routes.append(Route(DEFAULT, plan.gateway, 'static'))
        self._sync()

    def set_ip(self, address: IPv4Interface | None, gateway: IPv4Address | None = None,
               dns: IPv4Address | None = None) -> None:
        """What the DHCP client obtained (None: the lease is gone)."""
        if address is not None:
            check_host_address(address)
        self.addresses = [each for each in self.addresses if each.origin != 'dhcp']
        self.routes = [route for route in self.routes if route.proto != 'dhcp']
        if address is not None and not self.addresses:
            self._from_lease(address, gateway, [dns] if dns is not None else [])
        self.stack.arp.clear()
        self._sync()

    def _from_lease(self, address: IPv4Interface, gateway: IPv4Address | None,
                    servers: list[IPv4Address]) -> None:
        if not any(each.interface.ip == address.ip for each in self.addresses):
            self.addresses.append(Address(address, True, 'dhcp'))
        own = address.ip
        wanted = []
        if gateway is not None:
            wanted.append(Route(DEFAULT, gateway, 'dhcp', own, DHCP_METRIC))
            wanted.append(Route(IPv4Network(f'{gateway}/32'), None, 'dhcp', own, DHCP_METRIC))
        for server in servers:
            host = IPv4Network(f'{server}/32')
            if server == gateway or any(route.network == host for route in wanted):
                continue
            via = None if server in address.network else gateway
            if server in address.network or gateway is not None:
                wanted.append(Route(host, via, 'dhcp', own, DHCP_METRIC))
        self.routes += [route for route in wanted if route not in self.routes]

    def port_changed(self, port: Port) -> None:
        if port.is_up:
            super().port_changed(port)
            if not self.netplan.dhcp:
                self._networkd()
            return
        self.addresses, self.routes = [], []  # networkd: the cable went
        self._sync()
        super().port_changed(port)


def _settings(lease) -> tuple:
    return (lease.address, lease.routers[0] if lease.routers else None, list(lease.dns))
