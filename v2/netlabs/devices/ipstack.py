"""The IPv4 stack every device runs: ARP, ICMP, routing and forwarding.

Where operating systems really differ, a `Profile` (profiles.py) says how this one behaves.
"""

from __future__ import annotations

from dataclasses import replace
from ipaddress import IPv4Address, IPv4Interface
from typing import Callable

from ..net.dhcp import CLIENT_PORT
from ..net.mac import BROADCAST, Mac, ip_multicast
from ..net.packets import (
    ARP_REPLY, ARP_REQUEST, ETHERTYPE_ARP, ETHERTYPE_IPV4, ICMP_ECHO_REPLY, ICMP_ECHO_REQUEST,
    ICMP_TIME_EXCEEDED, ICMP_UNREACHABLE, PROTO_ICMP, UNREACHABLE_ADMIN, UNREACHABLE_HOST,
    UNREACHABLE_NET, UNREACHABLE_PORT, Arp, Frame, Icmp, Ipv4, Raw, Udp,
)
from . import routing
from .arp import ArpEntry, ArpTable
from .profiles import Profile

ZERO_MAC = Mac(0)
BROADCAST_IP = IPv4Address('255.255.255.255')
QUEUE_PER_NEIGHBOUR = 3


class Interface:
    """An IPv4 interface: a router port, a switch VLAN interface or a PC's network card."""

    def __init__(self, name: str, mac: Mac, up: Callable[[], bool],
                 transmit: Callable[[Frame], bool]) -> None:
        self.name = name
        self.mac = mac
        self.address: IPv4Interface | None = None
        self.sink = False  # a loopback: what is routed out of it goes nowhere
        self.groups: set[Mac] = set()  # the multicast addresses it listens to (OSPF)
        self._up = up
        self._transmit = transmit

    def __repr__(self) -> str:
        return f'<Interface {self.name} {self.address}>'

    @property
    def is_up(self) -> bool:
        return self._up()

    def send(self, dst: Mac, ethertype: int, payload) -> bool:
        return self._transmit(Frame(dst, self.mac, ethertype, payload))


Listener = Callable[[Ipv4], bool]


class IpStack:
    """ARP, ICMP and IPv4 routing for one device."""

    def __init__(self, device, profile: Profile) -> None:
        self.device = device
        self.profile = profile
        self.interfaces: dict[str, Interface] = {}
        self.arp = ArpTable()
        self.statics: list[routing.StaticRoute] = []
        self.gateway: IPv4Address | None = None
        self.listeners: list[Listener] = []
        self.udp: dict[int, Callable[[Ipv4, Interface], None]] = {}
        self.protocols: dict[int, Callable[[Ipv4, Interface], None]] = {}  # by IP protocol
        self.learned: list[routing.Route] = []  # what a routing protocol installs (OSPF)
        self.watchers: list[Callable[[], None]] = []  # told when the table may have changed
        self.translator = None  # a router's NAT (devices/nat.py)
        self.filters = None  # a router's access lists on its interfaces (devices/acl.py)
        self.beyond: Callable[[Ipv4], None] | None = None  # where unrouted packets go (Internet)
        self._table: routing.RoutingTable | None = None
        self._ident = 0
        self._last_unreachable: int | None = None

    @property
    def clock(self):
        return self.device.fabric.clock

    def note(self, code: str, /, **data) -> None:
        self.device.note(code, **data)

    # ---- configuration ----

    def add_interface(self, interface: Interface) -> None:
        self.interfaces[interface.name] = interface
        self.changed()

    def changed(self) -> None:
        """Interfaces, addresses or routes changed: rebuild the routing table when next needed."""
        self._table = None
        for watcher in list(self.watchers):
            watcher()

    def interface_down(self, name: str) -> None:
        self.arp.forget_interface(name)
        self.changed()

    @property
    def table(self) -> routing.RoutingTable:
        if self._table is None:
            statics = list(self.statics)
            if self.gateway is not None:
                statics.append(routing.StaticRoute(routing.DEFAULT_NETWORK, self.gateway))
            interfaces = list(self.interfaces.values())
            self._table = routing.install(interfaces, statics, self.profile.local_routes,
                                          self.learned)
        return self._table

    def _loopback(self, ip: IPv4Address) -> bool:
        return self.profile.loopback and ip.is_loopback

    def owner(self, ip: IPv4Address) -> Interface | None:
        """The up interface holding address IP."""
        for interface in self.interfaces.values():
            if interface.address is not None and interface.address.ip == ip and interface.is_up:
                return interface
        return None

    # ---- sending ----

    def next_ident(self) -> int:
        self._ident = (self._ident + 1) & 0xFFFF
        return self._ident

    def send(self, dst: IPv4Address, proto: int, payload, src: IPv4Address | None = None,
             ttl: int | None = None) -> str:
        """Send a packet this device makes.

        Returns 'sent', 'queued' (waiting for ARP), 'dropped' (ARP started, packet dropped,
        as IOS does) or 'no-route'.
        """
        own = self.owner(dst)
        if own is not None or self._loopback(dst):
            ttl = ttl or self.profile.ttl
            packet = Ipv4(src or dst, dst, proto, payload, ttl, self.next_ident())
            self.clock.call_later(self.profile.reply_delay, self._deliver, packet, own)
            return 'sent'
        route = self.table.lookup(dst)
        if route is None:
            self.note('ip.no-route', dst=dst)
            return 'no-route'
        interface = self.interfaces[route.interface]
        if interface.address is None:
            return 'no-route'
        source = src or interface.address.ip
        packet = Ipv4(source, dst, proto, payload, ttl or self.profile.ttl, self.next_ident())
        return self._output(packet, route, interface)

    def send_on(self, interface: Interface, dst: IPv4Address, proto: int, payload) -> str:
        """Send a routing protocol's packet out of INTERFACE, to a multicast group or to a
        neighbour on its subnet: TTL 1 and precedence 6 (internetwork control)."""
        if interface.address is None or not interface.is_up:
            return 'no-route'
        packet = Ipv4(interface.address.ip, dst, proto, payload, 1, self.next_ident(), 0xC0)
        if dst.is_multicast:
            interface.send(ip_multicast(dst), ETHERTYPE_IPV4, packet)
            return 'sent'
        route = routing.Route(interface.address.network, routing.CONNECTED, 0, interface.name)
        return self._output(packet, route, interface, hold=True)

    def emit(self, packet: Ipv4) -> str:
        """Send PACKET as it is, whoever its source: what came back from the real Internet,
        passed on by the Internet node."""
        route = self.table.lookup(packet.dst)
        if route is None:
            self.note('ip.no-route', dst=packet.dst)
            return 'no-route'
        return self._output(packet, route, self.interfaces[route.interface])

    def _output(self, packet: Ipv4, route: routing.Route, interface: Interface,
                hold: bool = False) -> str:
        """Out of INTERFACE to the next hop of ROUTE. Until ARP answers, the packet waits if
        the system holds packets (or HOLD asks it to), else it is dropped."""
        target = route.next_hop or packet.dst
        if interface.address is None:
            return 'no-route'
        if interface.sink:
            self.note('ip.loopback', dst=packet.dst, interface=interface.name)
            return 'dropped'
        if packet.dst == interface.address.network.broadcast_address:
            interface.send(BROADCAST, ETHERTYPE_IPV4, packet)
            return 'sent'
        mac = self.arp.resolved(target)
        if mac is not None:
            interface.send(mac, ETHERTYPE_IPV4, packet)
            return 'sent'
        entry = self.arp.pending(target, interface.name)
        if entry.timer is None:
            self._ask(entry)
        if self.profile.queues_while_resolving or hold:
            if len(entry.waiting) >= QUEUE_PER_NEIGHBOUR:
                entry.waiting.pop(0)
            entry.waiting.append(packet)
            return 'queued'
        self.note('arp.drop', target=target, dst=packet.dst)
        return 'dropped'

    # ---- ARP ----

    def _ask(self, entry: ArpEntry) -> None:
        interface = self.interfaces[entry.interface]
        if not interface.is_up or interface.address is None:
            return
        entry.tries += 1
        request = Arp(ARP_REQUEST, interface.mac, interface.address.ip, ZERO_MAC, entry.ip)
        interface.send(BROADCAST, ETHERTYPE_ARP, request)
        self.note('arp.request', target=entry.ip, interface=interface.name)
        entry.timer = self.clock.call_later(self.profile.arp_interval, self._arp_timeout, entry)

    def _arp_timeout(self, entry: ArpEntry) -> None:
        entry.timer = None
        if entry.mac is not None:
            return
        if self.profile.queues_while_resolving and entry.tries < self.profile.arp_tries:
            self._ask(entry)
            return
        waiting = entry.waiting
        self.arp.forget(entry.ip)
        self.note('arp.failed', target=entry.ip)
        for packet in waiting:
            self._local_unreachable(packet)

    def _local_unreachable(self, packet: Ipv4) -> None:
        """ARP got no answer: tell the sender with a local ICMP host unreachable."""
        if self.owner(packet.src) is None:
            return
        error = Icmp(ICMP_UNREACHABLE, UNREACHABLE_HOST, quoted=packet)
        notice = Ipv4(packet.src, packet.src, PROTO_ICMP, error, self.profile.ttl)
        for listener in list(self.listeners):
            if listener(notice):
                return

    def _arp_in(self, arp: Arp, interface: Interface) -> None:
        if interface.address is None:
            return
        mine = arp.target_ip == interface.address.ip or self._alias(arp.target_ip, interface)
        answer = arp.op == ARP_REQUEST and (mine or self._proxies(arp, interface))
        known = self.arp.get(arp.sender_ip)
        if (mine or answer or known is not None) and arp.sender_ip in interface.address.network:
            entry = self.arp.learn(arp.sender_ip, arp.sender_mac, interface.name, self.clock.now)
            self.note('arp.learn', ip=arp.sender_ip, mac=arp.sender_mac, interface=interface.name)
            waiting, entry.waiting = entry.waiting, []
            for packet in waiting:
                interface.send(arp.sender_mac, ETHERTYPE_IPV4, packet)
        if answer:
            reply = Arp(ARP_REPLY, interface.mac, arp.target_ip, arp.sender_mac, arp.sender_ip)
            interface.send(arp.sender_mac, ETHERTYPE_ARP, reply)
            self.note('arp.reply', ip=arp.target_ip, to=arp.sender_ip, proxy=not mine)

    def _alias(self, ip: IPv4Address, interface: Interface) -> bool:
        """An inside global address of the router's NAT, in this interface's subnet."""
        return self.translator is not None and self.translator.is_alias(ip, interface)

    def _proxies(self, arp: Arp, interface: Interface) -> bool:
        """Proxy ARP: the target is routed out of another interface."""
        if not self.profile.proxy_arp or arp.sender_ip not in interface.address.network:
            return False
        if arp.target_ip in interface.address.network:
            return False
        route = self.table.lookup(arp.target_ip)
        return route is not None and route.interface != interface.name

    # ---- receiving ----

    def receive(self, frame: Frame, interface: Interface) -> None:
        if isinstance(frame.payload, Raw):
            return  # what the lab does not read (IPv6, LLDP...): ignored, like an unknown type
        if frame.ethertype == ETHERTYPE_ARP:
            self._arp_in(frame.payload, interface)
        elif frame.ethertype != ETHERTYPE_IPV4:
            return
        elif interface.address is not None:
            self._ip_in(frame.payload, interface)
        elif self._for_client(frame.payload):
            self._deliver(frame.payload, interface)  # a DHCP answer, before the card has an address
        elif frame.dst == interface.mac:  # broadcasts are ignored without a word, as usual
            self.note('ip.no-address', dst=frame.payload.dst, interface=interface.name)

    def _for_client(self, packet: Ipv4) -> bool:
        udp = packet.payload
        return isinstance(udp, Udp) and udp.dport == CLIENT_PORT and CLIENT_PORT in self.udp

    def _ip_in(self, packet: Ipv4, interface: Interface) -> None:
        if self._refused(packet, interface, 'in'):
            return
        if packet.dst.is_multicast:
            self._deliver(packet, interface)  # a routing protocol's group (OSPF)
            return
        if self.translator is not None:
            packet = self.translator.inbound(packet, interface)
            if packet is None:
                return  # a firewall dropped it
        if self.owner(packet.dst) is not None:
            self._deliver(packet, interface)
        elif packet.dst in (BROADCAST_IP, interface.address.network.broadcast_address):
            self._deliver(packet, interface)
        elif self.profile.forwards:
            self.clock.call_later(self.profile.forward_delay, self._forward, packet, interface)
        else:
            self.note('ip.not-mine', dst=packet.dst)

    def _forward(self, packet: Ipv4, inbound: Interface) -> None:
        if packet.ttl <= 1:
            self.note('ip.ttl-expired', dst=packet.dst)
            self._icmp_error(packet, ICMP_TIME_EXCEEDED, 0)
            return
        route = self.table.lookup(packet.dst)
        if route is None and self.beyond is not None:
            self.beyond(replace(packet, ttl=packet.ttl - 1))
            return
        if route is None:
            self.note('ip.no-route', dst=packet.dst)
            self._icmp_error(packet, ICMP_UNREACHABLE, UNREACHABLE_NET)
            return
        interface = self.interfaces[route.interface]
        received = packet
        if self.translator is not None:
            packet = self.translator.outbound(packet, inbound, interface)
            if packet is None:
                return
        if self._refused(packet, interface, 'out', received):
            return
        self.note('ip.forward', dst=packet.dst, network=route.network, interface=interface.name,
                  next_hop=route.next_hop)
        self._output(replace(packet, ttl=packet.ttl - 1), route, interface)

    def _refused(self, packet: Ipv4, interface: Interface, direction: str,
                 received: Ipv4 | None = None) -> bool:
        """Whether the access list INTERFACE applies in DIRECTION denies PACKET: the router
        drops it and tells the sender (about RECEIVED, the packet as it came before NAT)."""
        acl = self.filters and self.filters.refusing(packet, interface.name, direction)
        if not acl:
            return False
        self.note('acl.deny', acl=acl.name, interface=interface.name, direction=direction,
                  src=packet.src, dst=packet.dst)
        self._icmp_error(received or packet, ICMP_UNREACHABLE, UNREACHABLE_ADMIN)
        return True

    def _deliver(self, packet: Ipv4, interface: Interface | None) -> None:
        payload = packet.payload
        if isinstance(payload, Icmp) and payload.type == ICMP_ECHO_REQUEST:
            if self.owner(packet.dst) is None and not self._loopback(packet.dst):
                return  # no answer to a broadcast ping
            reply = Icmp(ICMP_ECHO_REPLY, 0, payload.ident, payload.seq, payload.data,
                         content=payload.content)  # RFC 792: the data comes back as it came
            self.note('icmp.echo-reply', to=packet.src)
            self.clock.call_later(self.profile.reply_delay, self.send, packet.src, PROTO_ICMP,
                                  reply, packet.dst)
            return
        for listener in list(self.listeners):
            if listener(packet):
                return
        protocol = self.protocols.get(packet.proto)
        if protocol is not None:
            protocol(packet, interface)
        elif isinstance(payload, Udp):
            handler = self.udp.get(payload.dport)
            if handler is not None:
                handler(packet, interface)
            elif self.owner(packet.dst) is not None or self._loopback(packet.dst):
                self._icmp_error(packet, ICMP_UNREACHABLE, UNREACHABLE_PORT)

    def _icmp_error(self, packet: Ipv4, kind: int, code: int) -> None:
        """Answer PACKET with an ICMP error, from the interface that leads back to its sender."""
        if isinstance(packet.payload, Icmp) and packet.payload.is_error:
            return
        if packet.src.is_unspecified or packet.dst.is_multicast or self._broadcast(packet.dst):
            return  # RFC 1812 (4.3.2.7): no error about a broadcast, nor to no one
        if self.owner(packet.src) is not None or self._loopback(packet.src):
            self.send(packet.src, PROTO_ICMP, Icmp(kind, code, quoted=packet), packet.dst)
            return  # our own packet: the answer stays here
        if kind == ICMP_UNREACHABLE and self._rate_limited():
            self.note('icmp.rate-limited', dst=packet.src)
            return
        route = self.table.lookup(packet.src)
        if route is None:
            return
        interface = self.interfaces[route.interface]
        error = Icmp(kind, code, quoted=packet)
        self.note('icmp.error', kind=kind, code=code, to=packet.src)
        reply = Ipv4(interface.address.ip, packet.src, PROTO_ICMP, error, self.profile.ttl,
                     self.next_ident())
        self._output(reply, route, interface)

    def _broadcast(self, ip: IPv4Address) -> bool:
        return ip == BROADCAST_IP or any(
            each.address is not None and each.address.network.prefixlen < 31
            and ip == each.address.network.broadcast_address for each in self.interfaces.values())

    def _rate_limited(self) -> bool:
        interval = self.profile.unreachable_interval
        now = self.clock.now
        if interval and self._last_unreachable is not None:
            if now - self._last_unreachable < interval:
                return True
        self._last_unreachable = now
        return False
