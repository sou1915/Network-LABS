"""The routing table OSPF computes (RFC 2328, section 16): a shortest-path tree for each area,
then the routes to other areas from summary-LSAs, then the routes out of the AS."""

from __future__ import annotations

import heapq
from dataclasses import dataclass, field
from ipaddress import IPv4Address, IPv4Network

from ...net.ospf import (
    ABR_BIT, ASBR_BIT, ASBR_SUMMARY_LSA, MAX_METRIC, NETWORK_LSA, POINT_TO_POINT, ROUTER_LSA,
    STUB, SUMMARY_LSA, TRANSIT,
)
from .config import MAX_PATHS

INTRA, INTER, E1, E2 = 'intra', 'inter', 'E1', 'E2'
RANK = {INTRA: 0, INTER: 1, E1: 2, E2: 3}
BACKBONE = IPv4Address('0.0.0.0')
ROUTER, NETWORK = 'router', 'network'  # the two kinds of vertex


@dataclass(frozen=True)
class Path:
    """One way to a destination: the next hop (None: on the link), its interface, and the
    router whose LSA gave the destination."""

    next_hop: IPv4Address | None
    interface: str
    adv: IPv4Address


@dataclass
class Entry:
    """The best way to one network: its kind, cost and equal-cost paths."""

    kind: str
    cost: int
    area: IPv4Address | None = None
    paths: list[Path] = field(default_factory=list)
    forward: int = 0  # type 2 externals: the cost to the ASBR, which breaks ties
    direct: bool = False  # a network of this router: the stack already has it as connected


@dataclass
class RouterEntry:
    """The way to an area border or AS boundary router."""

    cost: int
    hops: frozenset
    area: IPv4Address
    abr: bool
    asbr: bool
    inter: bool = False  # known from a type 4 summary-LSA


@dataclass
class Result:
    networks: dict[IPv4Network, Entry] = field(default_factory=dict)
    routers: dict[IPv4Address, list[RouterEntry]] = field(default_factory=dict)


def calculate(process) -> Result:
    result = Result()
    if process.router_id is None:
        return result
    for area in process.areas.values():
        _intra(process, area, result)
    if process.is_abr() and BACKBONE in process.areas:
        examined = [process.areas[BACKBONE]]  # an ABR only believes the backbone's summaries
    else:
        examined = list(process.areas.values())
    for area in examined:
        _inter(process, area, result)
    _external(process, result)
    return result


def network_of(address: IPv4Address, mask: IPv4Address) -> IPv4Network:
    return IPv4Network(f'{address}/{mask}', strict=False)


def ordered(hops) -> list:
    """Next hops in a steady order: on-link first, then by address."""
    return sorted(hops, key=lambda hop: (hop[0] is not None, int(hop[0] or 0), hop[1]))


# ---- intra-area: the shortest-path tree (16.1) ----

def _intra(process, area, result: Result) -> None:
    rid = process.router_id
    routers = {lsa.id: lsa for lsa in area.db.lsas(ROUTER_LSA) if not lsa.is_max_age}
    networks = {lsa.id: lsa for lsa in area.db.lsas(NETWORK_LSA) if not lsa.is_max_age}
    if rid not in routers:
        return
    root = (ROUTER, rid)
    dist = {root: 0}
    hops = {root: frozenset()}
    done = set()
    heap = [(0, 0, root)]
    order = 0
    while heap:
        cost, _, vertex = heapq.heappop(heap)
        if vertex in done:
            continue
        done.add(vertex)
        for target, metric, link in _edges(vertex, routers, networks):
            if target in done or not _back(target, vertex, routers, networks):
                continue
            total = cost + metric
            found = _next_hops(area, vertex, target, link, hops, routers, root)
            if not found:
                continue  # no way to it from here (a neighbour not yet known)
            if target not in dist or total < dist[target]:
                dist[target] = total
                hops[target] = found
                order += 1
                heapq.heappush(heap, (total, order, target))
            elif total == dist[target]:
                hops[target] = frozenset(ordered(hops[target] | found)[:MAX_PATHS])
    for vertex, cost in dist.items():
        if vertex[0] == ROUTER:
            _router(vertex, cost, hops[vertex], routers[vertex[1]], root, area, result)
        else:
            lsa = networks[vertex[1]]
            direct = all(next_hop is None for next_hop, _ in hops[vertex])
            paths = [Path(hop, name, lsa.router) for hop, name in ordered(hops[vertex])]
            _offer(result, network_of(lsa.id, lsa.body.mask),
                   Entry(INTRA, cost, area.id, [] if direct else paths, direct=direct))


def _router(vertex, cost, hops, lsa, root, area, result: Result) -> None:
    """A router of the tree: the way to it, and its stub networks (16.1, stage 2)."""
    if vertex != root:
        flags = lsa.body.flags
        result.routers.setdefault(vertex[1], []).append(
            RouterEntry(cost, hops, area.id, bool(flags & ABR_BIT), bool(flags & ASBR_BIT)))
    for link in lsa.body.links:
        if link.type != STUB:
            continue
        network = network_of(link.id, link.data)
        if vertex == root:
            _offer(result, network, Entry(INTRA, link.metric, area.id, direct=True))
        else:
            paths = [Path(hop, name, vertex[1]) for hop, name in ordered(hops)]
            _offer(result, network, Entry(INTRA, cost + link.metric, area.id, paths))


def _edges(vertex, routers, networks):
    kind, ident = vertex
    if kind == ROUTER:
        for link in routers[ident].body.links:
            if link.type == POINT_TO_POINT and link.id in routers:
                yield (ROUTER, link.id), link.metric, link
            elif link.type == TRANSIT and link.id in networks:
                yield (NETWORK, link.id), link.metric, link
    else:
        for router in networks[ident].body.routers:
            if router in routers:
                yield (ROUTER, router), 0, None


def _back(target, vertex, routers, networks) -> bool:
    """Whether TARGET links back to VERTEX: only two-way links count."""
    kind, ident = target
    if kind == NETWORK:
        return vertex[1] in networks[ident].body.routers
    wanted = POINT_TO_POINT if vertex[0] == ROUTER else TRANSIT
    return any(link.type == wanted and link.id == vertex[1]
               for link in routers[ident].body.links)


def _next_hops(area, vertex, target, link, hops, routers, root) -> frozenset:
    """RFC 2328, 16.1.1: from the root, the interface (and the neighbour); through a network
    the root is on, the target's own address there; further away, the parent's hops."""
    if vertex == root:
        iface = area.interface_with(link.data)
        if iface is None:
            return frozenset()
        if target[0] == NETWORK:
            return frozenset({(None, iface.name)})
        for neighbor in iface.neighbors.values():
            if neighbor.router_id == target[1]:
                return frozenset({(neighbor.address, iface.name)})
        return frozenset()
    parent = hops[vertex]
    if vertex[0] == NETWORK and parent and all(hop is None for hop, _ in parent):
        for other in routers[target[1]].body.links:
            if other.type == TRANSIT and other.id == vertex[1]:
                return frozenset({(other.data, name) for _, name in parent})
        return frozenset()
    return parent


# ---- inter-area (16.2) and external (16.4) routes ----

def _inter(process, area, result: Result) -> None:
    rid = process.router_id
    for lsa in area.db.lsas():
        if lsa.type not in (SUMMARY_LSA, ASBR_SUMMARY_LSA) or lsa.is_max_age or lsa.router == rid:
            continue
        if lsa.body.metric >= MAX_METRIC:
            continue
        border = [entry for entry in result.routers.get(lsa.router, [])
                  if entry.area == area.id and entry.abr and not entry.inter]
        if not border:
            continue
        cost = border[0].cost + lsa.body.metric
        if lsa.type == ASBR_SUMMARY_LSA:
            result.routers.setdefault(lsa.id, []).append(
                RouterEntry(cost, border[0].hops, area.id, False, True, inter=True))
            continue
        network = network_of(lsa.id, lsa.body.mask)
        held = result.networks.get(network)
        if held is not None and held.kind == INTRA:
            continue
        paths = [Path(hop, name, lsa.router) for hop, name in ordered(border[0].hops)]
        _offer(result, network, Entry(INTER, cost, area.id, paths))


def _external(process, result: Result) -> None:
    rid = process.router_id
    for lsa in process.externals.lsas():
        if lsa.is_max_age or lsa.router == rid or lsa.body.metric >= MAX_METRIC:
            continue
        asbr = asbr_entry(result, lsa.router)
        if asbr is None:
            continue
        network = network_of(lsa.id, lsa.body.mask)
        held = result.networks.get(network)
        if held is not None and held.kind in (INTRA, INTER):
            continue
        paths = [Path(hop, name, lsa.router) for hop, name in ordered(asbr.hops)]
        if lsa.body.e2:
            entry = Entry(E2, lsa.body.metric, None, paths, forward=asbr.cost)
        else:
            entry = Entry(E1, asbr.cost + lsa.body.metric, None, paths)
        _offer(result, network, entry)


def asbr_entry(result: Result, router: IPv4Address) -> RouterEntry | None:
    """The way to an AS boundary router: inside an area if it can, the cheapest."""
    entries = result.routers.get(router, [])
    pool = [entry for entry in entries if entry.asbr and not entry.inter]
    pool = pool or [entry for entry in entries if entry.inter]
    return min(pool, key=lambda entry: entry.cost) if pool else None


def _offer(result: Result, network: IPv4Network, entry: Entry) -> None:
    """Keep ENTRY if it is better than the one held; add its paths if it is as good."""
    held = result.networks.get(network)
    if held is None or _rank(entry) < _rank(held):
        result.networks[network] = entry
    elif _rank(entry) == _rank(held) and not held.direct:
        known = set(held.paths)
        held.paths += [path for path in entry.paths if path not in known]
        del held.paths[MAX_PATHS:]


def _rank(entry: Entry) -> tuple:
    """Smaller is better: intra-area, inter-area, E1, E2; then the cost (an E2's forward cost
    after its own); a network of this router before anything else."""
    second = entry.forward if entry.kind == E2 else 0
    return RANK[entry.kind], entry.cost, second, not entry.direct
