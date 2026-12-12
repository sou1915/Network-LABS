"""The DHCP client of a Windows PC (RFC 2131).

How it behaves (docs/FIDELITY.md gives the sources, and what is not checked):
- An attempt sends DHCPDISCOVER, then again after about 4, 8 and 16 seconds (each wait moves
  by up to a second either way), and gives up about 32 seconds after the last one; while it
  has no lease, the PC starts a new attempt in the background every five minutes.
- The first attempt asks for unicast answers (broadcast flag off), the next ones for
  broadcast answers.
- A lease is renewed at half its time (T1) with a REQUEST sent to its server, then at 7/8
  (T2) with a broadcast REQUEST; when it runs out, the PC drops the address.
- When its cable comes back, a PC that holds a lease asks for its address again (INIT-REBOOT)
  and keeps it if no server answers.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Interface
from typing import Callable

from ..engine.scheduler import SECOND
from ..net.dhcp import (
    ACK, BOOTREPLY, BOOTREQUEST, BROADCAST_FLAG, CLIENT_PORT, DISCOVER, INFINITE, NAK, OFFER,
    RELEASE, REQUEST, SERVER_PORT, Dhcp,
)
from ..net.mac import BROADCAST
from ..net.packets import ETHERTYPE_IPV4, PROTO_UDP, Ipv4, Udp

DISCOVER_WAITS = (4, 8, 16, 32)  # seconds after each DISCOVER of an attempt, give or take one
BACKGROUND = 5 * 60  # seconds between two attempts while the PC has no lease
SHORTEST_RETRY = 60  # seconds: RFC 2131's shortest wait between two renewal requests
BROADCAST_IP = IPv4Address('255.255.255.255')


@dataclass
class Lease:
    """What the server gave: `ipconfig /all` shows it."""

    address: IPv4Interface
    server: IPv4Address
    obtained: int  # lab time
    seconds: int | None  # None: it never ends
    routers: tuple[IPv4Address, ...] = ()
    dns: tuple[IPv4Address, ...] = ()
    domain: str | None = None

    def at(self, share: float) -> int | None:
        """Lab time when SHARE of the lease has passed (None for a lease that never ends)."""
        if self.seconds is None:
            return None
        return self.obtained + round(self.seconds * share * SECOND)

    @property
    def expires(self) -> int | None:
        return self.at(1)


class DhcpClient:
    """Obtains, renews and gives back the address of a PC's card."""

    def __init__(self, host) -> None:
        self.host = host
        self.enabled = False
        # init, selecting, requesting, rebooting, bound, renewing, rebinding, released
        self.state = 'init'
        self.lease: Lease | None = None
        self.previous: IPv4Address | None = None  # asked for again (option 50)
        self.xid = 0
        self.flags = 0
        self.attempts = 0
        # An attempt went unanswered and no lease came since: Windows would then use a
        # 169.254.x.x address (APIPA), which the lab does not simulate.
        self.unanswered = False
        self._rng = random.Random(host.nic.mac.value)  # the same transaction IDs every run
        self._timers: list = []  # of the attempt or the renewal under way
        self._lease_timers: list = []  # T1, T2, end of lease
        self._waiting: list[Callable[[bool], None]] = []
        host.stack.udp[CLIENT_PORT] = self.receive

    @property
    def clock(self):
        return self.host.clock

    # ---- what the PC's settings and ipconfig do ----

    def enable(self) -> None:
        """Obtain an IP address automatically."""
        if self.enabled:
            return
        self.enabled, self.state, self.attempts, self.unanswered = True, 'init', 0, False
        self.host.set_ip(None)
        if self.host.nic.is_up:
            self._attempt()

    def disable(self) -> None:
        """A fixed address instead: forget the lease without telling the server."""
        self._cancel(self._timers)
        self._cancel(self._lease_timers)
        self.enabled, self.state, self.lease, self.unanswered = False, 'init', None, False
        self._tell(False)

    def link_up(self) -> None:
        """The cable is back: ask for the address held, or start again."""
        if not self.enabled or self.state == 'released':
            return
        self.attempts = 0
        if self.lease is not None:
            self._reboot()
        else:
            self._attempt()

    def renew(self, done: Callable[[bool], None]) -> None:
        """ipconfig /renew: DONE(True) once the PC holds a lease, DONE(False) if no server
        answered."""
        self._waiting.append(done)
        if self.state in ('selecting', 'requesting', 'rebooting'):
            return  # an attempt is under way
        if self.lease is not None:
            self._renew()
        else:
            self.attempts = 0
            self._attempt()

    def release(self, done: Callable[[], None]) -> None:
        """ipconfig /release: give the address back; DONE() when the card has none."""
        lease = self.lease
        self._cancel(self._timers)
        self._cancel(self._lease_timers)
        self.state, self.lease, self.unanswered = 'released', None, False
        self._tell(False)
        if lease is None or not self.host.nic.is_up:
            self._released(done)
            return
        message = Dhcp(BOOTREQUEST, RELEASE, self._rng.getrandbits(32), self.host.nic.mac,
                       ciaddr=lease.address.ip, client_id=True, server_id=lease.server)
        status = self.host.stack.send(lease.server, PROTO_UDP, _udp(message),
                                      src=lease.address.ip)
        if status == 'queued':  # it waits for the server's MAC address: keep the address
            self.clock.call_later(self.host.stack.profile.arp_interval, self._released, done)
        else:
            self._released(done)

    def _released(self, done: Callable[[], None]) -> None:
        if self.state == 'released':
            self.host.set_ip(None)
        done()

    # ---- obtaining a lease ----

    def _attempt(self) -> None:
        self._cancel(self._timers)
        self.state = 'selecting'
        self.xid = self._rng.getrandbits(32)
        self.flags = BROADCAST_FLAG if self.attempts else 0
        self.attempts += 1
        self._discover(0)

    def _discover(self, round_: int) -> None:
        if self.state not in ('selecting', 'requesting'):
            return
        self.state = 'selecting'  # an offer whose request got no answer is given up
        self._broadcast(self._message(DISCOVER, requested=self.previous))
        self._again(round_, self._discover, self._failed)

    def _again(self, round_: int, retry, give_up) -> None:
        """After message ROUND_ of an attempt: RETRY with the next one, or GIVE_UP."""
        wait = round((DISCOVER_WAITS[round_] + self._rng.uniform(-1, 1)) * SECOND)
        if round_ + 1 < len(DISCOVER_WAITS):
            self._later(wait, retry, round_ + 1)
        else:
            self._later(wait, give_up)

    def _failed(self) -> None:
        self.state, self.unanswered = 'init', True
        self.host.note('dhcp.no-answer')
        self._tell(False)
        self._later(BACKGROUND * SECOND, self._attempt)

    def receive(self, packet: Ipv4, interface) -> None:
        message = packet.payload.payload
        if not self.enabled or not isinstance(message, Dhcp) or message.op != BOOTREPLY:
            return
        if message.xid != self.xid or message.chaddr != self.host.nic.mac:
            return
        if message.kind == OFFER and self.state == 'selecting':
            self.state = 'requesting'
            self._broadcast(self._message(REQUEST, requested=message.yiaddr,
                                          server_id=message.server_id))
        elif message.kind == ACK and self.state in ASKING:
            self._bound(message)
        elif message.kind == NAK and self.state in ASKING:
            self.host.note('dhcp.refused')
            self._cancel(self._lease_timers)
            self.lease, self.previous = None, None
            self.host.set_ip(None)
            self._attempt()

    def _bound(self, message: Dhcp) -> None:
        seconds = None if message.lease in (None, INFINITE) else message.lease
        try:
            address = IPv4Interface(f'{message.yiaddr}/{message.mask}')
            lease = Lease(address, message.server_id, self.clock.now, seconds,
                          message.routers, message.dns, message.domain)
            if _settings(lease) != _settings(self.lease):
                self.host.set_ip(*_settings(lease))
        except ValueError:
            return  # an address or a gateway no PC can take
        self._cancel(self._timers)
        self._cancel(self._lease_timers)
        self.lease, self.previous, self.state = lease, address.ip, 'bound'
        self.unanswered = False
        self.host.note('dhcp.bound', ip=address.ip, server=lease.server)
        for share, step in ((0.5, self._renewing), (0.875, self._rebinding), (1, self._expired)):
            when = lease.at(share)
            if when is not None:
                self._lease_timers.append(self.clock.call_later(when - self.clock.now, step))
        self._tell(True)

    # ---- keeping it ----

    def _renew(self) -> None:
        """ipconfig /renew with a lease: ask its server, as an attempt asks (4, 8, 16, 32 s)."""
        self._cancel(self._timers)
        self.state, self.xid, self.flags = 'renewing', self._rng.getrandbits(32), 0
        self._ask_server(0)

    def _ask_server(self, round_: int) -> None:
        if self.state != 'renewing' or self.lease is None:
            return
        self._unicast(self._message(REQUEST, ciaddr=self.lease.address.ip))
        self._again(round_, self._ask_server, self._kept)

    def _reboot(self) -> None:
        """INIT-REBOOT (RFC 2131, 3.2): broadcast a request for the address held."""
        self._cancel(self._timers)
        self.state, self.xid, self.flags = 'rebooting', self._rng.getrandbits(32), 0
        self._ask_again(0)

    def _ask_again(self, round_: int) -> None:
        if self.state != 'rebooting' or self.lease is None:
            return
        self._broadcast(self._message(REQUEST, requested=self.lease.address.ip))
        self._again(round_, self._ask_again, self._kept)

    def _kept(self) -> None:
        """No server answered: the lease runs on, and its own timers with it."""
        self.state = 'bound'
        self._tell(False)

    def _renewing(self) -> None:
        self._cancel(self._timers)
        self.state, self.xid, self.flags = 'renewing', self._rng.getrandbits(32), 0
        self._keep(self._unicast, self.lease.at(0.875))

    def _rebinding(self) -> None:
        self._cancel(self._timers)
        self.state, self.xid, self.flags = 'rebinding', self._rng.getrandbits(32), 0
        self._keep(self._broadcast, self.lease.expires)

    def _keep(self, send, until: int) -> None:
        """Ask again after half the time left, but not sooner than a minute (RFC 2131)."""
        if self.lease is None:
            return
        send(self._message(REQUEST, ciaddr=self.lease.address.ip))
        wait = max((until - self.clock.now) // 2, SHORTEST_RETRY * SECOND)
        if self.clock.now + wait < until:
            self._later(wait, self._keep, send, until)

    def _expired(self) -> None:
        self._cancel(self._timers)
        self.lease = None
        self.host.set_ip(None)
        self.host.note('dhcp.lease-ended')
        self.attempts = 0
        self._attempt()

    # ---- sending ----

    def _message(self, kind: int, **fields) -> Dhcp:
        return Dhcp(BOOTREQUEST, kind, self.xid, self.host.nic.mac, flags=self.flags,
                    client_id=True, hostname=self.host.hostname, **fields)

    def _broadcast(self, message: Dhcp) -> None:
        stack = self.host.stack  # from 0.0.0.0, but from its address when it has one
        packet = Ipv4(message.ciaddr, BROADCAST_IP, PROTO_UDP, _udp(message), stack.profile.ttl,
                      stack.next_ident())
        self.host.interface.send(BROADCAST, ETHERTYPE_IPV4, packet)

    def _unicast(self, message: Dhcp) -> None:
        self.host.stack.send(self.lease.server, PROTO_UDP, _udp(message),
                             src=self.lease.address.ip)

    def _later(self, delay: int, callback, *args) -> None:
        self._timers.append(self.clock.call_later(delay, callback, *args))

    @staticmethod
    def _cancel(timers: list) -> None:
        for timer in timers:
            timer.cancel()
        timers.clear()

    def _tell(self, success: bool) -> None:
        waiting, self._waiting = self._waiting, []
        for done in waiting:
            done(success)


ASKING = ('requesting', 'rebooting', 'renewing', 'rebinding')  # states a DHCPACK ends


def _settings(lease: Lease | None) -> tuple:
    """The card's address, gateway and DNS server that LEASE gives."""
    if lease is None:
        return (None, None, None)
    return (lease.address, lease.routers[0] if lease.routers else None,
            lease.dns[0] if lease.dns else None)


def _udp(message: Dhcp) -> Udp:
    return Udp(CLIENT_PORT, SERVER_PORT, message.size, message)
