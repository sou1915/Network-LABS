"""The LSAs a router originates (RFC 2328, 12.4): its router-LSA in each area, a network-LSA
where it is the designated router, summary-LSAs as an area border router, and the default
route as an AS boundary router (`default-information originate`)."""

from __future__ import annotations

from ipaddress import IPv4Address

from ...net.ospf import (
    ABR_BIT, ASBR_BIT, ASBR_SUMMARY_LSA, EXTERNAL_LSA, EXTERNAL_OPTIONS, LSA_OPTIONS, NETWORK_LSA,
    POINT_TO_POINT as P2P_LINK, ROUTER_LSA, STUB, SUMMARY_LSA, TRANSIT, ExternalBody, Link,
    NetworkBody, RouterBody, SummaryBody,
)
from .interface import DOWN, DR, LOOPBACK, POINT_TO_POINT, WAITING
from .neighbor import FULL
from .spf import BACKBONE, INTER, INTRA, asbr_entry

HOST_MASK = IPv4Address('255.255.255.255')
NO_MASK = IPv4Address('0.0.0.0')


def wanted(process) -> dict:
    """{(area id or None, LSA key): (options, body)}: what the router must originate now."""
    found = {}
    rid = process.router_id
    if rid is None:
        return found
    for area in process.areas.values():
        found[(area.id, (ROUTER_LSA, rid, rid))] = (LSA_OPTIONS, router_body(process, area))
        for iface in area.ordered():
            body = network_body(process, iface)
            if body is not None:
                found[(area.id, (NETWORK_LSA, iface.address.ip, rid))] = (LSA_OPTIONS, body)
    if process.is_abr():
        found.update(summaries(process))
    default = process.config.default_route
    if default is not None and (default.always or process.has_default()):
        body = ExternalBody(NO_MASK, default.e2, default.cost, NO_MASK, process.pid)
        found[(None, (EXTERNAL_LSA, NO_MASK, rid))] = (EXTERNAL_OPTIONS, body)
    return found


def router_body(process, area) -> RouterBody:
    """12.4.1: a link for each interface that is up, loopbacks first."""
    links = []
    for iface in area.ordered():
        if iface.state == DOWN:
            continue
        ip, cost = iface.address, iface.cost
        if iface.state == LOOPBACK:
            links.append(Link(ip.ip, HOST_MASK, STUB, cost))
        elif iface.state == POINT_TO_POINT:
            for neighbor in iface.neighbors.values():
                if neighbor.state == FULL:
                    links.append(Link(neighbor.router_id, ip.ip, P2P_LINK, cost))
            links.append(Link(ip.network.network_address, ip.netmask, STUB, cost))
        elif iface.state != WAITING and _transit(iface):
            links.append(Link(iface.dr, ip.ip, TRANSIT, cost))
        else:
            links.append(Link(ip.network.network_address, ip.netmask, STUB, cost))
    flags = (ABR_BIT if process.is_abr() else 0) | (ASBR_BIT if process.is_asbr() else 0)
    return RouterBody(flags, tuple(links))


def _transit(iface) -> bool:
    """Whether the network is a transit one: fully adjacent with its designated router (or,
    being it, with someone)."""
    if iface.state == DR:
        return any(neighbor.state == FULL for neighbor in iface.neighbors.values())
    dr = iface.neighbors.get(iface.dr)
    return dr is not None and dr.state == FULL


def network_body(process, iface) -> NetworkBody | None:
    """12.4.2: the designated router lists itself, then its full neighbours."""
    if iface.state != DR:
        return None
    full = sorted(neighbor.router_id for neighbor in iface.neighbors.values()
                  if neighbor.state == FULL)
    if not full:
        return None
    return NetworkBody(iface.address.netmask, (process.router_id, *full))


def summaries(process) -> dict:
    """12.4.3: into each area, the routes of the others (only intra-area ones into the
    backbone), never back where their next hops are; type 4 for AS boundary routers."""
    found = {}
    result = process.spf
    rid = process.router_id
    for area in process.areas.values():
        if not area.active:
            continue
        hops_here = {iface.name for iface in area.interfaces.values()}
        for network, entry in result.networks.items():
            if entry.kind not in (INTRA, INTER) or entry.area == area.id:
                continue
            if entry.kind == INTER and area.id == BACKBONE:
                continue
            if entry.paths and all(path.interface in hops_here for path in entry.paths):
                continue
            key = (SUMMARY_LSA, network.network_address, rid)
            found[(area.id, key)] = (LSA_OPTIONS, SummaryBody(network.netmask, entry.cost))
        for router in result.routers:
            best = asbr_entry(result, router)
            if best is None or best.area == area.id or router == rid:
                continue
            if best.inter and area.id == BACKBONE:
                continue
            key = (ASBR_SUMMARY_LSA, router, rid)
            found[(area.id, key)] = (LSA_OPTIONS, SummaryBody(NO_MASK, best.cost))
    return found
