"""When OSPF computes its routes (the SPF throttle of each release), and the routes it then
gives the routing table: [110/cost], each path with the router it came from and its age."""

from __future__ import annotations

from dataclasses import dataclass
from ipaddress import IPv4Address

from ...engine.scheduler import SECOND
from .. import routing
from . import spf
from .spf import E1, E2, INTER, INTRA
from .throttle import Throttle

CODES = {INTRA: 'O', INTER: 'O IA', E1: 'O E1', E2: 'O E2'}  # show ip route
TYPES = {INTRA: 'intra area', INTER: 'inter area', E1: 'extern 1', E2: 'extern 2'}


@dataclass(frozen=True)
class Learned:
    """What OSPF knows of a route it installed (Route.detail)."""

    pid: int
    kind: str
    adv: IPv4Address  # the router whose LSA gave the destination: `from` in show ip route
    since: int  # when this path was installed (lab time)
    forward: int = 0  # type 2 externals: the cost to the AS boundary router

    @property
    def code(self) -> str:
        return CODES[self.kind]


class Calculation:
    """The SPF runs of one process, and the routes they give."""

    def __init__(self, process) -> None:
        self.process = process
        timers = process.timers
        self.throttle = Throttle(timers.spf_start, timers.spf_hold, timers.spf_max)
        self.routes: list[routing.Route] = []
        self.runs = 0
        self._timer = None
        self._since: dict = {}  # (network, next hop, interface): (kind, cost, installed)

    @property
    def clock(self):
        return self.process.clock

    def reset(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
        self._timer = None
        timers = self.process.timers
        self.throttle = Throttle(timers.spf_start, timers.spf_hold, timers.spf_max)
        self.routes = []
        self._since.clear()

    def schedule(self) -> None:
        """The database changed: SPF runs when the throttle lets it."""
        if self._timer is not None:
            return
        now = self.clock.now
        self._timer = self.clock.call_later(self.throttle.due(now) - now, self.run)

    def due(self) -> int | None:
        """Microseconds until the SPF run scheduled, None if none is."""
        return None if self._timer is None else max(0, self._timer.when - self.clock.now)

    def run(self) -> None:
        self._timer = None
        process = self.process
        now = self.clock.now
        self.throttle.ran(now)
        process.spf = spf.calculate(process)
        self.runs += 1
        for area in process.areas.values():
            area.spf_runs += 1
            area.last_spf = now
        routes = self._routes(process.spf, now)
        process.note('ospf.spf', routes=len({route.network for route in routes}))
        changed = _described(routes) != _described(self.routes)
        self.routes = routes
        if changed:
            process.routes_changed()
        process.originate()  # summaries follow the routes

    def _routes(self, result: spf.Result, now: int) -> list[routing.Route]:
        routes = []
        seen = {}
        pid = self.process.pid
        for network in sorted(result.networks, key=lambda net: (int(net.network_address),
                                                                net.prefixlen)):
            entry = result.networks[network]
            if entry.direct or not entry.paths:
                continue
            rows = []
            for path in entry.paths:
                slot = (network, path.next_hop, path.interface)
                kept = self._since.get(slot)
                since = kept[2] if kept is not None and kept[:2] == (entry.kind, entry.cost) \
                    else now
                seen[slot] = (entry.kind, entry.cost, since)
                detail = Learned(pid, entry.kind, path.adv, since, entry.forward)
                route = routing.Route(network, routing.OSPF, routing.DISTANCE[routing.OSPF],
                                      path.interface, path.next_hop, entry.cost, detail=detail)
                rows.append((since, -int(path.next_hop or 0), route))
            routes += [row[2] for row in sorted(rows, key=lambda row: row[:2])]
        self._since = seen
        return routes


def _described(routes: list[routing.Route]) -> list:
    return [(route, route.detail) for route in routes]


def age(route: routing.Route, now: int) -> int:
    """Seconds since the path was installed."""
    return (now - route.detail.since) // SECOND
