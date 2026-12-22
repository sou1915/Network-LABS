"""Network address translation of inside sources, as an IOS router does it.

Each interface is inside, outside or neither. A static rule maps an inside local address to
an inside global address; a dynamic rule gives the inside hosts an access list permits an
address from a pool or the address of an interface, alone or shared by many hosts (overload,
or PAT: then the ports, or the ICMP identifier, tell the hosts apart).

The table holds simple entries (an address for an address) and extended ones (one flow: a
protocol, addresses and ports). A packet from inside is translated after routing, when it
leaves by an outside interface; a packet from outside is translated before routing. An ICMP
error is translated with the packet it quotes. A packet that no rule takes is not translated.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from ipaddress import IPv4Address, IPv4Network
from typing import Iterator

from ..engine.scheduler import SECOND
from ..net.packets import (IP_MORE_FRAGMENTS, PROTO_ICMP, PROTO_TCP, PROTO_UDP, TCP_ACK, TCP_FIN,
                           TCP_RST, TCP_SYN, Icmp, Ipv4, Raw, Tcp, Udp, tcp_flags,
                           transport_ports)

INSIDE, OUTSIDE = 'inside', 'outside'
# IOS's icmp-, udp- and tcp-timeout
TIMEOUTS = {PROTO_ICMP: 60 * SECOND, PROTO_UDP: 300 * SECOND, PROTO_TCP: 24 * 3600 * SECOND}
TCP_SHORT = 60 * SECOND  # finrst-timeout and syn-timeout: a flow that opens or closes
TIMEOUT = 24 * 3600 * SECOND  # a simple dynamic entry: IOS's `timeout`, 24 hours
PORT_GROUPS = ((0, 511), (512, 1023), (1024, 65535))  # PAT keeps a new port in its group
FAILED = object()  # a rule takes the packet but has no address for it: the packet is dropped


@dataclass
class Pool:
    name: str
    start: IPv4Address
    end: IPv4Address
    network: IPv4Network
    prefix_typed: bool = False  # typed with prefix-length (else netmask): IOS writes it back so

    def addresses(self) -> Iterator[IPv4Address]:
        for value in range(int(self.start), int(self.end) + 1):
            yield IPv4Address(value)


@dataclass
class DynamicRule:
    """ip nat inside source list ACL (pool NAME | interface NAME) [overload]."""

    acl: str
    pool: str | None = None
    interface: str | None = None
    overload: bool = False


@dataclass
class StaticRule:
    """ip nat inside source static LOCAL GLOBAL."""

    local: IPv4Address
    outer: IPv4Address


@dataclass
class Translation:
    inside_local: IPv4Address
    inside_global: IPv4Address
    proto: int | None = None  # PROTO_ICMP, _UDP or _TCP; None: a simple entry
    local_port: int = 0
    global_port: int = 0
    outside: IPv4Address | None = None
    outside_port: int = 0
    rule: DynamicRule | StaticRule | None = None  # the rule that made it
    expires: int | None = None  # None: never (a static rule's own entry)
    closing: bool = False  # a TCP flow where a FIN or an RST went by


class Nat:
    def __init__(self, router) -> None:
        self.router = router
        self.roles: dict[str, str] = {}  # interface name: INSIDE or OUTSIDE
        self.pools: dict[str, Pool] = {}
        self.rules: list[DynamicRule] = []  # one per access list, in the order typed
        self.statics: list[StaticRule] = []
        self.table: list[Translation] = []

    @property
    def now(self) -> int:
        return self.router.fabric.clock.now

    def reset(self) -> None:
        self.roles.clear()
        self.pools.clear()
        self.rules.clear()
        self.statics.clear()
        self.table.clear()

    # ---- configuration ----

    def uses(self, rule) -> list[Translation]:
        """The translations RULE made (a pool's: the rules naming it)."""
        if isinstance(rule, Pool):
            return [t for t in self.table if isinstance(t.rule, DynamicRule)
                    and t.rule.pool == rule.name]
        return [t for t in self.table if t.rule is rule]

    def rule_for(self, acl: str) -> DynamicRule | None:
        return next((rule for rule in self.rules if rule.acl == acl), None)

    def set_rule(self, new: DynamicRule) -> None:
        """The rule for NEW's access list, replacing the one it had."""
        old = self.rule_for(new.acl)
        if old is None:
            self.rules.append(new)
        else:
            self.rules[self.rules.index(old)] = new
            self._forget(old)

    def remove_rule(self, rule) -> None:
        if isinstance(rule, StaticRule):
            self.statics.remove(rule)
        else:
            self.rules.remove(rule)
        self._forget(rule)

    def add_static(self, rule: StaticRule) -> None:
        self.statics.append(rule)
        self.table.append(Translation(rule.local, rule.outer, rule=rule))

    def static_for(self, local: IPv4Address, outer: IPv4Address) -> StaticRule | None:
        return next((r for r in self.statics if (r.local, r.outer) == (local, outer)), None)

    def clashing(self, local: IPv4Address, outer: IPv4Address) -> StaticRule | None:
        """A static rule for one of the two addresses already (IOS adds `extendable`)."""
        return next((r for r in self.statics if r.local == local or r.outer == outer), None)

    def is_alias(self, ip: IPv4Address, interface) -> bool:
        """Whether the router answers ARP for IP on INTERFACE, as IOS does for the inside
        global addresses of its static rules and pools in an outside interface's subnet."""
        if self.roles.get(interface.name) != OUTSIDE or ip not in interface.address.network:
            return False
        if any(rule.outer == ip for rule in self.statics):
            return True
        return any(pool.start <= ip <= pool.end for pool in self.pools.values())

    def clear(self) -> None:
        """clear ip nat translation *: every entry but the static rules' own."""
        self.table = [t for t in self.table if t.expires is None]

    def _forget(self, rule) -> None:
        self.table = [t for t in self.table if t.rule is not rule]

    def entries(self) -> list[Translation]:
        """The live entries, the flows first, as `show ip nat translations` lists them."""
        self._expire()
        return sorted(self.table, key=lambda t: t.proto is None)

    # ---- packets ----

    def outbound(self, packet: Ipv4, inbound, outbound) -> Ipv4 | None:
        """A packet routed from an inside interface out of an outside one: its source is
        translated (None: it is dropped)."""
        if self.roles.get(inbound.name) != INSIDE or self.roles.get(outbound.name) != OUTSIDE:
            return packet
        self._expire()
        body = packet.payload
        if isinstance(body, Icmp) and body.is_error and body.quoted is not None:
            return self._error_out(packet)
        entry = self._flow_out(packet)
        if entry is None:
            entry = self._new_flow(packet)
            if entry is FAILED:
                return None
            if entry is None:
                return packet  # no rule for this host: forwarded as it is
        self._used(entry, packet)
        self.router.note('nat.out', local=packet.src, translated=entry.inside_global)
        moved = replace(packet, src=entry.inside_global)
        return _set_port(moved, True, entry.global_port) if entry.proto is not None else moved

    def inbound(self, packet: Ipv4, interface) -> Ipv4:
        """A packet received on an outside interface: its destination is translated."""
        if self.roles.get(interface.name) != OUTSIDE or not self.table:
            return packet
        self._expire()
        body = packet.payload
        if isinstance(body, Icmp) and body.is_error and body.quoted is not None:
            return self._error_in(packet)
        entry = self._flow_in(packet)
        if entry is None:
            simple = self._simple(inside_global=packet.dst)
            if simple is None:
                return packet
            entry = self._extend(simple, packet, inside_is_source=False)
        self._used(entry, packet)
        self.router.note('nat.in', translated=packet.dst, local=entry.inside_local)
        moved = replace(packet, dst=entry.inside_local)
        return _set_port(moved, False, entry.local_port) if entry.proto is not None else moved

    def _flow_out(self, packet: Ipv4) -> Translation | None:
        ports = _ports(packet, True)
        for entry in self.table:
            if ports is not None and entry.proto == packet.proto and \
                    entry.inside_local == packet.src and entry.local_port == ports[0] and \
                    entry.outside == packet.dst and \
                    (packet.proto == PROTO_ICMP or entry.outside_port == ports[1]):
                return entry
        return None

    def _flow_in(self, packet: Ipv4) -> Translation | None:
        ports = _ports(packet, False)
        for entry in self.table:
            if ports is not None and entry.proto == packet.proto and \
                    entry.inside_global == packet.dst and entry.global_port == ports[0] and \
                    entry.outside == packet.src and entry.outside_port == ports[1]:
                return entry
        return None

    def _simple(self, inside_local=None, inside_global=None) -> Translation | None:
        for entry in self.table:
            if entry.proto is None and inside_local in (None, entry.inside_local) and \
                    inside_global in (None, entry.inside_global):
                return entry
        return None

    def _new_flow(self, packet: Ipv4):
        """The entry for a new flow from inside: a static rule's or an allocated address,
        through the first dynamic rule whose access list permits the source."""
        simple = self._simple(inside_local=packet.src)
        if simple is not None:
            return self._extend(simple, packet, inside_is_source=True)
        for rule in self.rules:
            acl = self.router.acls.get(rule.acl)
            if acl is not None and acl.admits(packet):
                return self._allocate(rule, packet)
        return None

    def _allocate(self, rule: DynamicRule, packet: Ipv4):
        addresses = self._addresses(rule)
        if addresses is None:
            return FAILED
        ports = _ports(packet, True)
        if rule.overload:
            for address in addresses:
                port = self._free_port(packet.proto, address, ports[0]) if ports else 0
                if port is not None:
                    return self._add_flow(packet, packet.src, address, port, rule, True)
            self.router.note('nat.exhausted', local=packet.src, pool=rule.pool or rule.interface)
            return FAILED
        taken = {t.inside_global for t in self.table if t.proto is None}
        for address in addresses:
            if address not in taken:
                simple = Translation(packet.src, address, rule=rule,
                                     expires=self.now + TIMEOUT)
                self.table.append(simple)
                return self._extend(simple, packet, inside_is_source=True)
        self.router.note('nat.exhausted', local=packet.src, pool=rule.pool or rule.interface)
        return FAILED

    def _addresses(self, rule: DynamicRule) -> list[IPv4Address] | None:
        if rule.interface is not None:
            interface = self.router.stack.interfaces.get(rule.interface)
            if interface is None or interface.address is None:
                self.router.note('nat.no-address', interface=rule.interface)
                return None
            return [interface.address.ip]
        pool = self.pools.get(rule.pool)
        if pool is None:
            self.router.note('nat.no-pool', pool=rule.pool)
            return None
        return list(pool.addresses())

    def _free_port(self, proto: int, address: IPv4Address, wanted: int) -> int | None:
        """WANTED when no flow of PROTO uses it on ADDRESS, else the first free port of its
        group (0-511, 512-1023, 1024-65535)."""
        used = {t.global_port for t in self.table
                if t.proto == proto and t.inside_global == address}
        if wanted not in used:
            return wanted
        low, high = next(group for group in PORT_GROUPS if group[0] <= wanted <= group[1])
        return next((port for port in range(low, high + 1) if port not in used), None)

    def _extend(self, simple: Translation, packet: Ipv4, inside_is_source: bool):
        """The flow of PACKET through SIMPLE's addresses, its ports kept."""
        ports = _ports(packet, inside_is_source)
        if ports is None:
            return simple
        return self._add_flow(packet, simple.inside_local, simple.inside_global, ports[0],
                              simple.rule, inside_is_source)

    def _add_flow(self, packet: Ipv4, local: IPv4Address, outer: IPv4Address, port: int, rule,
                  inside_is_source: bool) -> Translation:
        """A new entry: LOCAL seen outside as OUTER, its port (or identifier) as PORT."""
        ports = _ports(packet, inside_is_source)
        if ports is None:  # no port to tell the hosts apart: the address alone
            entry = Translation(local, outer, rule=rule, expires=self.now + TIMEOUT)
        else:
            outside = packet.dst if inside_is_source else packet.src
            outside_port = port if packet.proto == PROTO_ICMP else ports[1]
            entry = Translation(local, outer, packet.proto, ports[0], port, outside,
                                outside_port, rule, self.now + TIMEOUTS[packet.proto])
        self.table.append(entry)
        return entry

    def _used(self, entry: Translation, packet: Ipv4) -> None:
        """A packet went through ENTRY: its time starts again, and its address's."""
        if entry.expires is None:
            return
        if entry.proto is not None:
            entry.expires = self.now + _lifetime(entry, packet)
        simple = self._simple(entry.inside_local, entry.inside_global)
        if simple is not None and simple.expires is not None:
            simple.expires = self.now + TIMEOUT

    def _expire(self) -> None:
        now = self.now
        self.table = [t for t in self.table if t.expires is None or t.expires > now]

    # ---- ICMP errors: the packet they quote is translated too ----

    def _error_in(self, packet: Ipv4) -> Ipv4:
        """An error from outside about a packet sent from inside (a traceroute's time
        exceeded): the quoted packet's source is an inside global address."""
        quoted = packet.payload.quoted
        ports = _ports(quoted, True)
        entry = None
        for candidate in self.table:
            if ports is not None and candidate.proto == quoted.proto and \
                    candidate.inside_global == quoted.src and \
                    candidate.global_port == ports[0] and candidate.outside == quoted.dst:
                entry = candidate
                break
        entry = entry or self._simple(inside_global=quoted.src)
        if entry is None:
            return packet
        inner = replace(quoted, src=entry.inside_local)
        if entry.proto is not None:
            inner = _set_port(inner, True, entry.local_port)
        dst = entry.inside_local if packet.dst == entry.inside_global else packet.dst
        self.router.note('nat.in', translated=packet.dst, local=dst)
        return replace(packet, dst=dst, payload=replace(packet.payload, quoted=inner))

    def _error_out(self, packet: Ipv4) -> Ipv4:
        """An error an inside host sends about a packet that came from outside."""
        quoted = packet.payload.quoted
        entry = self._simple(inside_local=packet.src)
        if entry is None:
            return packet
        inner = replace(quoted, dst=entry.inside_global)
        self.router.note('nat.out', local=packet.src, translated=entry.inside_global)
        return replace(packet, src=entry.inside_global,
                       payload=replace(packet.payload, quoted=inner))


def _lifetime(entry: Translation, packet: Ipv4) -> int:
    """How long ENTRY stays after PACKET. A TCP flow: a minute while it opens (a SYN alone) or
    once it closes (a FIN or an RST), a day in between."""
    if entry.proto == PROTO_TCP:
        flags = tcp_flags(packet)
        opening = flags & (TCP_SYN | TCP_ACK) == TCP_SYN
        entry.closing = not opening and (entry.closing or bool(flags & (TCP_FIN | TCP_RST)))
        if opening or entry.closing:
            return TCP_SHORT
    return TIMEOUTS.get(entry.proto, TIMEOUT)


def _unread_tcp(packet: Ipv4) -> bool:
    """Whether PACKET is a TCP segment kept as bytes, its ports among them: the one an ICMP
    error quotes, or one whose checksum is wrong."""
    return (packet.proto == PROTO_TCP and isinstance(packet.payload, Raw)
            and not packet.flags & IP_MORE_FRAGMENTS and transport_ports(packet) is not None)


def _ports(packet: Ipv4, inside_is_source: bool) -> tuple[int, int] | None:
    """(the inside host's port, the outside host's port): a UDP datagram's or a TCP segment's
    ports, or an ICMP echo's identifier on both sides; None for any other packet."""
    body = packet.payload
    if isinstance(body, (Udp, Tcp)) or _unread_tcp(packet):
        sport, dport = transport_ports(packet)
        return (sport, dport) if inside_is_source else (dport, sport)
    if isinstance(body, Icmp) and not body.is_error:
        return body.ident, body.ident
    return None


def _set_port(packet: Ipv4, inside_is_source: bool, port: int) -> Ipv4:
    """PACKET with the inside host's port (or the ICMP identifier) set to PORT."""
    body = packet.payload
    if isinstance(body, (Udp, Tcp)):
        changed = replace(body, sport=port) if inside_is_source else replace(body, dport=port)
    elif _unread_tcp(packet):
        at = 0 if inside_is_source else 2
        changed = replace(body, data=body.data[:at] + port.to_bytes(2, 'big')
                          + body.data[at + 2:])
    elif isinstance(body, Icmp) and not body.is_error:
        changed = replace(body, ident=port)
    else:
        return packet
    return replace(packet, payload=changed)
