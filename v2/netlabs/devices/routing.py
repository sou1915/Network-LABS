"""IPv4 routes: the routing table a device builds from its interfaces and its configuration."""

from __future__ import annotations

from dataclasses import dataclass, field
from ipaddress import IPv4Address, IPv4Network

CONNECTED = 'connected'
LOCAL = 'local'
STATIC = 'static'
OSPF = 'ospf'

DISTANCE = {CONNECTED: 0, LOCAL: 0, STATIC: 1, OSPF: 110}

DEFAULT_NETWORK = IPv4Network('0.0.0.0/0')


@dataclass(frozen=True)
class StaticRoute:
    """A configured route: to a next hop, out of an interface, or both."""

    network: IPv4Network
    next_hop: IPv4Address | None = None
    interface: str | None = None
    distance: int = 1


@dataclass(frozen=True)
class Route:
    """An installed route. `interface` is where packets leave; `next_hop` None means on-link."""

    network: IPv4Network
    source: str
    distance: int
    interface: str
    next_hop: IPv4Address | None = None
    metric: int = 0
    configured: StaticRoute | None = None
    detail: object = field(default=None, compare=False)  # what the protocol knows of it


class RoutingTable:
    """Installed routes, looked up by longest prefix."""

    def __init__(self, routes: list[Route]) -> None:
        best: dict[IPv4Network, list[Route]] = {}
        for route in routes:
            held = best.get(route.network)
            if not held or route.distance < held[0].distance:
                best[route.network] = [route]
            elif route.distance == held[0].distance and route not in held:
                best[route.network].append(route)
        self._routes = best
        self._by_length = sorted(best, key=lambda network: -network.prefixlen)

    def __iter__(self):
        for network in sorted(self._routes, key=_order):
            yield from self._routes[network]

    def lookup(self, address: IPv4Address) -> Route | None:
        for network in self._by_length:
            if address in network:
                return self._routes[network][0]
        return None

    def exact(self, network: IPv4Network) -> list[Route]:
        return list(self._routes.get(network, []))


def _order(network: IPv4Network) -> tuple[int, int]:
    return int(network.network_address), network.prefixlen


def install(interfaces, statics: list[StaticRoute], with_local: bool,
            learned: list[Route] = ()) -> RoutingTable:
    """The routing table: connected (and local) routes of up interfaces, the routes a protocol
    LEARNED out of up interfaces, then the static routes whose next hop or interface is usable,
    resolved through the routes installed before them."""
    routes: list[Route] = []
    for interface in interfaces:
        if interface.address is None or not interface.is_up:
            continue
        network = interface.address.network
        routes.append(Route(network, CONNECTED, 0, interface.name))
        if with_local and network.prefixlen < 32:  # a /32 is its own connected route
            host = IPv4Network(f'{interface.address.ip}/32')
            routes.append(Route(host, LOCAL, 0, interface.name))
    up = {interface.name for interface in interfaces if interface.is_up}
    routes += [route for route in learned if route.interface in up]
    pending = list(statics)
    while pending:  # a static route may lean on another static route: install until none is added
        added = False
        table = RoutingTable(routes)
        for static in list(pending):
            route = _resolve(static, table, up)
            if route is not None:
                routes.append(route)
                pending.remove(static)
                added = True
        if not added:
            break
    return RoutingTable(routes)


def _resolve(static: StaticRoute, table: RoutingTable, up: set[str]) -> Route | None:
    if static.interface is not None:
        if static.interface not in up:
            return None
        return Route(static.network, STATIC, static.distance, static.interface, static.next_hop,
                     configured=static)
    via = table.lookup(static.next_hop)
    if via is None or via.network == static.network:
        return None  # no way to the next hop, or only through this very route
    next_hop = static.next_hop if via.next_hop is None else via.next_hop
    return Route(static.network, STATIC, static.distance, via.interface, next_hop,
                 configured=static)
