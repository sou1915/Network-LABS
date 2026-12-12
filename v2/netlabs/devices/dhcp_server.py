"""The DHCP server of a Cisco IOS router (RFC 2131), as `ip dhcp pool` configures it.

How it behaves (docs/FIDELITY.md gives the sources):
- The pool used is the first whose network holds the address of the interface the request
  came in on. Excluded ranges, the router's own addresses and addresses found in use are
  never given.
- Before offering an address it does not know, it pings it twice (500 ms each), then lets
  the ARP request those pings started run out; an answer makes the address a conflict and
  the next one is tried.
- New addresses are searched from the pool's current index upwards, and the index moves
  past the address given.
- An answer is broadcast when the client asks for it (broadcast flag) or is refused (NAK);
  otherwise it goes to the client's MAC address and new IP address.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from ipaddress import IPv4Address, IPv4Network
from typing import Any

from ..engine.scheduler import MILLISECOND, SECOND
from ..net.dhcp import (
    ACK, BOOTREPLY, BOOTREQUEST, CLIENT_PORT, DECLINE, DISCOVER, INFINITE, NAK, NO_ADDRESS,
    OFFER, RELEASE, REQUEST, SERVER_PORT, Dhcp,
)
from ..net.mac import BROADCAST, Mac
from ..net.packets import ETHERTYPE_IPV4, PROTO_UDP, Ipv4, Udp
from .apps import Ping

PING_PACKETS = 2  # ip dhcp ping packets
PING_TIMEOUT = 500 * MILLISECOND  # ip dhcp ping timeout
DEFAULT_LEASE = (1, 0, 0)  # days, hours, minutes
BROADCAST_IP = IPv4Address('255.255.255.255')


@dataclass
class Pool:
    """An `ip dhcp pool`. `options` keeps default-router, dns-server and domain-name in the
    order they were first set, the order `show running-config` writes them."""

    name: str
    network: IPv4Network | None = None
    options: dict[str, Any] = field(default_factory=dict)
    lease: tuple[int, int, int] | None = DEFAULT_LEASE  # None: infinite
    index: IPv4Address | None = None  # where the search for a new address starts

    @property
    def routers(self) -> tuple[IPv4Address, ...]:
        return tuple(self.options.get('default-router', ()))

    @property
    def dns(self) -> tuple[IPv4Address, ...]:
        return tuple(self.options.get('dns-server', ()))

    @property
    def domain(self) -> str | None:
        return self.options.get('domain-name')

    @property
    def seconds(self) -> int | None:
        """The lease in seconds; None when it never ends."""
        if self.lease is None:
            return None
        days, hours, minutes = self.lease
        return ((days * 24 + hours) * 60 + minutes) * 60

    @property
    def first(self) -> IPv4Address | None:
        """The first address it can give (None without a network that has hosts)."""
        if self.network is None or self.network.num_addresses < 4:
            return None
        return self.network.network_address + 1

    @property
    def last(self) -> IPv4Address | None:
        if self.first is None:
            return None
        return self.network.broadcast_address - 1

    @property
    def current(self) -> IPv4Address | None:
        """`show ip dhcp pool`'s current index."""
        return self.index if self.index is not None else self.first


@dataclass
class Binding:
    """An address given to a client: `show ip dhcp binding`."""

    ip: IPv4Address
    mac: Mac
    pool: str
    expires: int | None  # lab time; None: never
    timer: Any = None


class DhcpServer:
    """The DHCP server of one router: pools, excluded ranges, bindings."""

    def __init__(self, device) -> None:
        self.device = device
        self.pools: dict[str, Pool] = {}
        self.excluded: list[tuple[IPv4Address, IPv4Address]] = []
        self.bindings: dict[IPv4Address, Binding] = {}
        self.offers: dict[Mac, IPv4Address] = {}  # offered, until the client's REQUEST
        self.checking: dict[Mac, IPv4Address] = {}  # being pinged before an offer
        self.conflicts: dict[IPv4Address, int] = {}  # found in use, with when
        device.stack.udp[SERVER_PORT] = self.receive

    @property
    def clock(self):
        return self.device.clock

    def note(self, code: str, /, **data) -> None:
        self.device.note(code, **data)

    # ---- configuration ----

    def pool(self, name: str) -> Pool:
        if name not in self.pools:
            self.pools[name] = Pool(name)
        return self.pools[name]

    def remove_pool(self, name: str) -> bool:
        if self.pools.pop(name, None) is None:
            return False
        for binding in [b for b in self.bindings.values() if b.pool == name]:
            self.unbind(binding.ip)
        return True

    def set_network(self, pool: Pool, network: IPv4Network | None) -> None:
        pool.network, pool.index = network, None
        for binding in [b for b in self.bindings.values() if b.pool == pool.name]:
            if network is None or binding.ip not in network:
                self.unbind(binding.ip)

    def exclude(self, low: IPv4Address, high: IPv4Address) -> None:
        if (low, high) not in self.excluded:
            self.excluded.append((low, high))

    def include(self, low: IPv4Address, high: IPv4Address) -> None:
        if (low, high) in self.excluded:
            self.excluded.remove((low, high))

    def unbind(self, ip: IPv4Address) -> None:
        binding = self.bindings.pop(ip, None)
        if binding is not None and binding.timer is not None:
            binding.timer.cancel()

    def reset(self) -> None:
        """As the router boots: no pool, no binding."""
        for ip in list(self.bindings):
            self.unbind(ip)
        self.pools.clear()
        self.excluded.clear()
        self.offers.clear()
        self.checking.clear()
        self.conflicts.clear()

    def leased(self, pool: Pool) -> int:
        return sum(1 for binding in self.bindings.values() if binding.pool == pool.name)

    # ---- messages ----

    def receive(self, packet: Ipv4, interface) -> None:
        message = packet.payload.payload
        if not isinstance(message, Dhcp) or message.op != BOOTREQUEST:
            return
        if message.giaddr != NO_ADDRESS or interface is None or interface.address is None:
            return  # a relayed request: relays are not simulated
        pool = next((pool for pool in self.pools.values()
                     if pool.network is not None and interface.address.ip in pool.network),
                    None)
        self.note('dhcp.received', message=message.name, client=message.chaddr,
                  interface=interface.name)
        if pool is None:
            self.note('dhcp.no-pool', interface=interface.name, network=interface.address.network)
        elif message.kind == DISCOVER:
            self._discover(message, interface, pool)
        elif message.kind == REQUEST:
            self._request(message, interface, pool)
        elif message.kind == RELEASE:
            binding = self.bindings.get(message.ciaddr)
            if binding is not None and binding.mac == message.chaddr:
                self.unbind(message.ciaddr)
                self.note('dhcp.released', ip=message.ciaddr)
        elif message.kind == DECLINE and message.requested is not None:
            self.unbind(message.requested)
            self.conflicts[message.requested] = self.clock.now

    def _discover(self, message: Dhcp, interface, pool: Pool) -> None:
        mac = message.chaddr
        if mac in self.checking:
            return  # its address is still being checked
        self.offers.pop(mac, None)
        bound = next((b for b in self.bindings.values() if b.mac == mac and b.pool == pool.name),
                     None)
        if bound is not None:
            self._offer(message, interface, pool, bound.ip)
            return
        wanted = message.requested
        if wanted is not None and self._free(wanted, pool, mac):
            self._check(message, interface, pool, wanted)
        else:
            self._check(message, interface, pool, self._next_free(pool, mac))

    def _check(self, message: Dhcp, interface, pool: Pool, ip: IPv4Address | None) -> None:
        """Ping IP before offering it."""
        if ip is None:
            self.checking.pop(message.chaddr, None)
            self.note('dhcp.exhausted', pool=pool.name)
            return
        self.checking[message.chaddr] = ip
        ping = Ping(self.device.stack, ip, count=PING_PACKETS, timeout=PING_TIMEOUT)

        def answered(probe) -> None:
            if probe.outcome == 'reply':
                ping.abort()

        ping.on_probe = answered
        ping.on_done = lambda: self._checked(message, interface, pool, ip, ping)
        self.note('dhcp.ping', ip=ip)
        ping.start()

    def _checked(self, message: Dhcp, interface, pool: Pool, ip: IPv4Address, ping) -> None:
        if any(probe.outcome == 'reply' for probe in ping.probes):
            self.conflicts[ip] = self.clock.now
            self.note('dhcp.conflict', ip=ip)
            self._check(message, interface, pool, self._next_free(pool, message.chaddr))
            return
        entry = self.device.stack.arp.get(ip)
        if entry is not None and entry.mac is None and entry.timer is not None:
            wait = entry.timer.when - self.clock.now
            if wait > 0:  # the pings' ARP request is still waiting for an answer
                self.clock.call_later(wait, self._checked, message, interface, pool, ip, ping)
                return
        self.checking.pop(message.chaddr, None)
        if pool.network is None or ip not in pool.network:
            return  # the pool changed meanwhile
        following = ip + 1
        pool.index = following if following <= pool.last else pool.first
        self._offer(message, interface, pool, ip)

    def _offer(self, message: Dhcp, interface, pool: Pool, ip: IPv4Address) -> None:
        self.offers[message.chaddr] = ip
        self._answer(OFFER, message, interface, pool, ip)

    def _request(self, message: Dhcp, interface, pool: Pool) -> None:
        mac, own = message.chaddr, interface.address
        if message.server_id is not None:  # the client chose an offer
            if message.server_id != own.ip:
                self.offers.pop(mac, None)  # not ours
            elif self.offers.get(mac) != message.requested:
                self._answer(NAK, message, interface, pool, None)
            else:
                self._bind(mac, message.requested, pool)
                self._answer(ACK, message, interface, pool, message.requested)
            return
        wanted = message.requested or message.ciaddr  # its address: rebooting, renewing
        if wanted == NO_ADDRESS:
            return
        if wanted not in own.network:
            self._answer(NAK, message, interface, pool, None)
            return
        binding = self.bindings.get(wanted)
        if binding is None or binding.mac != mac:
            return  # no record of this client: say nothing (RFC 2131, 4.3.2)
        self._bind(mac, wanted, pool)
        self._answer(ACK, message, interface, pool, wanted)

    def _bind(self, mac: Mac, ip: IPv4Address, pool: Pool) -> None:
        for old in [b for b in self.bindings.values() if b.mac == mac and b.pool == pool.name]:
            self.unbind(old.ip)
        self.unbind(ip)
        seconds = pool.seconds
        expires = timer = None
        if seconds is not None:
            expires = self.clock.now + seconds * SECOND
            timer = self.clock.call_later(seconds * SECOND, self._expire, ip)
        self.bindings[ip] = Binding(ip, mac, pool.name, expires, timer)
        self.offers.pop(mac, None)

    def _expire(self, ip: IPv4Address) -> None:
        self.bindings.pop(ip, None)
        self.note('dhcp.expired', ip=ip)

    def _answer(self, kind: int, message: Dhcp, interface, pool: Pool,
                ip: IPv4Address | None) -> None:
        own, stack = interface.address, self.device.stack
        if kind == NAK:
            reply = Dhcp(BOOTREPLY, NAK, message.xid, message.chaddr, flags=message.flags,
                         server_id=own.ip)
        else:
            seconds = pool.seconds
            reply = Dhcp(BOOTREPLY, kind, message.xid, message.chaddr, flags=message.flags,
                         ciaddr=message.ciaddr, yiaddr=ip, server_id=own.ip,
                         lease=INFINITE if seconds is None else seconds,
                         mask=pool.network.netmask, routers=pool.routers, dns=pool.dns,
                         domain=pool.domain)
        udp = Udp(SERVER_PORT, CLIENT_PORT, reply.size, reply)
        self.note('dhcp.sent', message=reply.name, client=message.chaddr, ip=ip)
        if kind != NAK and message.ciaddr != NO_ADDRESS:
            stack.send(message.ciaddr, PROTO_UDP, udp, src=own.ip)  # renewing: plain unicast
            return
        broadcast = kind == NAK or message.broadcast
        dst, mac = (BROADCAST_IP, BROADCAST) if broadcast else (ip, message.chaddr)
        interface.send(mac, ETHERTYPE_IPV4,
                       Ipv4(own.ip, dst, PROTO_UDP, udp, stack.profile.ttl, stack.next_ident()))

    # ---- free addresses ----

    def _next_free(self, pool: Pool, mac: Mac) -> IPv4Address | None:
        first, last = pool.first, pool.last
        if first is None:
            return None
        start = pool.current if first <= pool.current <= last else first
        for low, high in ((int(start), int(last)), (int(first), int(start) - 1)):
            value = low
            while value <= high:
                end = self._excluded_end(value)
                if end is not None:
                    value = end + 1
                    continue
                if not self._taken(IPv4Address(value), mac):
                    return IPv4Address(value)
                value += 1
        return None

    def _free(self, ip: IPv4Address, pool: Pool, mac: Mac) -> bool:
        if pool.first is None or not pool.first <= ip <= pool.last:
            return False
        return self._excluded_end(int(ip)) is None and not self._taken(ip, mac)

    def _excluded_end(self, value: int) -> int | None:
        ends = [int(high) for low, high in self.excluded if int(low) <= value <= int(high)]
        return max(ends) if ends else None

    def _taken(self, ip: IPv4Address, mac: Mac) -> bool:
        binding = self.bindings.get(ip)
        if binding is not None and binding.mac != mac:
            return True
        for table in (self.offers, self.checking):
            if any(other != mac and held == ip for other, held in table.items()):
                return True
        if ip in self.conflicts:
            return True
        return any(interface.address is not None and interface.address.ip == ip
                   for interface in self.device.stack.interfaces.values())
