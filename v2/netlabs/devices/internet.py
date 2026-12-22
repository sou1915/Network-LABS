"""The Internet, seen from the lab: the provider's router at the far end of a cable.

It has one port and its own address (203.0.113.1/24 unless the student changes it). Like any
router it answers ARP and pings for that address, and sends a time exceeded when a packet's
TTL runs out on it. What it receives for a public address outside the lab, it passes to the
real Internet through this computer (a real echo request, or a real traceroute UDP probe,
with the TTL the packet still has) and it passes what came back into the lab after the real
time it took: the echo reply, or the time exceeded or unreachable of a real router on the
way. Where this computer sends only echo requests (Windows, macOS), a UDP probe goes out as
one, with the same TTL: the routers on the way answer it the same, and the destination's
echo reply comes back as the port unreachable that ends a traceroute.

Any other UDP datagram (a DNS question to 8.8.8.8…) leaves this computer as a real datagram
with the same data, from a socket of its own for each flow (world/datagrams.py); what the
destination sends back comes into the lab after the real time it took.

Like a real provider, it only carries what it can bring the answer back for: the source must
be in its own network (a private address needs NAT on the student's router), and the
destination must be a public address.
"""

from __future__ import annotations

import itertools
import queue
import time
from dataclasses import dataclass, replace
from ipaddress import IPv4Interface, IPv4Network

from ..engine.port import Port
from ..engine.scheduler import SECOND
from ..net import wire
from ..net.packets import (ICMP_ECHO_REPLY, ICMP_ECHO_REQUEST, ICMP_TIME_EXCEEDED,
                           ICMP_UNREACHABLE, PROTO_ICMP, PROTO_UDP, UNREACHABLE_PORT, Icmp,
                           Ipv4, Udp)
from ..world.datagrams import IDLE, Arrival, Refused
from ..world.probes import EXCEEDED, REPLY, TIMEOUT, UNREACHABLE, WAIT, World
from .base import Device
from .host import check_host_address
from .ipstack import Interface, IpStack
from .profiles import IOS_ROUTER
from .tcp import TcpStack

DEFAULT_ADDRESS = IPv4Interface('203.0.113.1/24')  # TEST-NET-3, kept for examples (RFC 5737)
PROVIDER = replace(IOS_ROUTER, proxy_arp=False)
PRIVATE = tuple(IPv4Network(text) for text in
                ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '100.64.0.0/10'))
STALE = WAIT + 5  # seconds after which a probe that never answered is forgotten
TRACEROUTE_PORTS = range(33434, 33535)  # where traceroute sends its UDP probes


@dataclass
class _Probe:
    packet: Ipv4  # as it left the lab, its TTL counted for this router
    started: int  # lab time
    wall: float  # time.monotonic() then
    waiting: bool = True  # an answer may still come (a flow: to its last datagram)


class Internet(Device):
    kind = 'internet'

    def __init__(self, fabric, name: str, model, macs, world: World | None = None) -> None:
        super().__init__(fabric, name, model, macs)
        self.hostname = name
        self.port = next(iter(self.ports.values()))
        self.stack = IpStack(self, PROVIDER)
        self.tcp = TcpStack(self.stack)
        self.interface = Interface(self.port.name, self.port.mac, lambda: self.port.is_up,
                                   self.port.send)
        self.interface.address = DEFAULT_ADDRESS
        self.stack.add_interface(self.interface)
        self.stack.beyond = self._relay
        self.world = world or World()
        self._pending: dict[int, _Probe] = {}
        self._flows: dict[tuple, _Probe] = {}  # UDP flows, by addresses and ports
        self._keys = itertools.count(1)
        self.clock.outside.append(self)

    @property
    def address(self) -> IPv4Interface:
        return self.interface.address

    def set_address(self, address: IPv4Interface) -> None:
        """Its address on the lab's side (AddressError when no router can take it)."""
        check_host_address(address)
        self.interface.address = address
        self.stack.arp.clear()
        self.stack.changed()

    def retire(self) -> None:
        """It leaves the lab: the clock stops waiting for its answers."""
        super().retire()
        if self in self.clock.outside:
            self.clock.outside.remove(self)
        self._pending.clear()
        self._flows.clear()
        self.world.datagrams.close()

    def receive(self, frame, port: Port) -> None:
        if frame.vlan is not None:  # as a router's port without a subinterface
            self.note('router.no-interface', port=port.name, vlan=frame.vlan)
            return
        if frame.dst == port.mac or frame.dst.is_broadcast:
            self.stack.receive(frame, self.interface)

    def port_changed(self, port: Port) -> None:
        if not port.is_up:
            self.stack.interface_down(port.name)
        self.stack.changed()
        super().port_changed(port)

    # ---- out to the real Internet ----

    def _relay(self, packet: Ipv4) -> None:
        """A packet for an address beyond its network, its TTL already counted."""
        if not self._carries(packet):
            return
        body = packet.payload
        if isinstance(body, Icmp) and body.type == ICMP_ECHO_REQUEST:
            kind, port, size = 'echo', 0, body.data
        elif isinstance(body, Udp) and body.dport in TRACEROUTE_PORTS:
            kind, port, size = 'udp', body.dport, body.data
        elif isinstance(body, Udp):
            self._datagram(packet)
            return
        else:
            self.note('internet.not-relayed', dst=packet.dst)
            return
        missing = self.world.missing()
        if missing is not None:
            self.note('internet.offline', reason=missing)
            return
        code = 'internet.out'
        if kind == 'udp' and not self.world.prober.udp_probes:
            kind, code = 'echo', 'internet.out-as-echo'
        key = next(self._keys)
        if not self.world.ask(key, kind, packet.dst, packet.ttl, size, port):
            self.note('internet.busy', dst=packet.dst)
            return
        self._pending[key] = _Probe(packet, self.clock.now, time.monotonic())
        self.note(code, dst=packet.dst, ttl=packet.ttl)

    def _datagram(self, packet: Ipv4) -> None:
        """A UDP datagram out to the real Internet, from this computer's own socket."""
        udp = packet.payload
        flow = (packet.src, udp.sport, packet.dst, udp.dport)
        why = self.world.datagrams.send(flow, packet.dst, udp.dport, wire.udp_data(udp),
                                        packet.ttl)
        if why == 'busy':
            self.note('internet.busy', dst=packet.dst)
            return
        if why is not None:
            self.note('internet.failed', dst=packet.dst, reason=why)
            return
        self._flows[flow] = _Probe(packet, self.clock.now, time.monotonic())
        self.note('internet.datagram', dst=packet.dst, dport=udp.dport)

    def _carries(self, packet: Ipv4) -> bool:
        network = self.interface.address.network
        if packet.src not in network:
            private = any(packet.src in block for block in PRIVATE)
            self.note('internet.private-source' if private else 'internet.no-way-back',
                      src=packet.src, network=network)
            return False
        if not packet.dst.is_global or packet.dst.is_multicast:
            self.note('internet.not-public', dst=packet.dst)
            return False
        return True

    # ---- back into the lab ----

    def settle(self, until: int | None, wait: bool = True) -> bool:
        """Put on the clock what the real Internet answered. While an answer may still come
        back before lab time UNTIL (None: whenever), wait for it in real time; with WAIT
        False, say so instead (True)."""
        while True:
            self._take()
            patience = self._patience(until)
            if patience <= 0:
                return False
            if not wait:
                return True
            try:
                key, answer = self.world.answers.get(timeout=patience)
            except queue.Empty:
                return False
            self._answered(key, answer)

    def _take(self) -> None:
        while True:
            try:
                key, answer = self.world.answers.get_nowait()
            except queue.Empty:
                return
            self._answered(key, answer)

    def _patience(self, until: int | None) -> float:
        """How long, in real time, the clock may still wait for an answer."""
        now = time.monotonic()
        longest = 0.0
        for key, flow in list(self._flows.items()):
            if now - flow.wall > IDLE:
                del self._flows[key]
            elif now - flow.wall > WAIT:
                flow.waiting = False
        waiting = [(None, flow) for flow in self._flows.values() if flow.waiting]
        for key, probe in list(self._pending.items()) + waiting:
            if key is not None and now - probe.wall > STALE:
                del self._pending[key]
                continue
            horizon = probe.wall + WAIT + 0.5  # the prober gives up by then
            if until is not None:
                horizon = min(horizon, probe.wall + (until - probe.started) / SECOND)
            longest = max(longest, horizon - now)
        return longest

    def _answered(self, key, answer) -> None:
        if isinstance(answer, (Arrival, Refused)):
            self._arrived(key, answer)
            return
        self.world.taken()
        probe = self._pending.pop(key, None)
        if probe is None:
            return
        packet = self._answer_packet(probe.packet, answer)
        if packet is None and answer.kind == TIMEOUT:
            self.note('internet.silent', dst=probe.packet.dst, seconds=f'{WAIT:g}')
            return
        if packet is None:
            self.note('internet.failed', dst=probe.packet.dst, reason=answer.reason)
            return
        due = probe.started + round(answer.rtt * SECOND)
        self.clock.call_later(max(0, due - self.clock.now), self._back, packet, answer)

    def _answer_packet(self, sent: Ipv4, answer) -> Ipv4 | None:
        """The packet the answer is, as this router passes it into the lab (its TTL counted)."""
        body = sent.payload
        if answer.kind == REPLY and isinstance(body, Icmp):
            message = Icmp(ICMP_ECHO_REPLY, 0, body.ident, body.seq, body.data,
                           content=body.content)
        elif answer.kind == REPLY:  # a UDP probe that went out as an echo request
            message = Icmp(ICMP_UNREACHABLE, UNREACHABLE_PORT, quoted=sent)
        elif answer.kind == EXCEEDED:
            message = Icmp(ICMP_TIME_EXCEEDED, answer.code, quoted=sent)
        elif answer.kind == UNREACHABLE:
            message = Icmp(ICMP_UNREACHABLE, answer.code, quoted=sent)
        else:
            return None
        ttl = max(1, (answer.ttl or PROVIDER.ttl) - 1)
        return Ipv4(answer.source, sent.src, PROTO_ICMP, message, ttl, self.stack.next_ident())

    def _arrived(self, key: tuple, answer) -> None:
        """What came back on a UDP flow: a datagram, or a port unreachable."""
        flow = self._flows.get(key)
        if flow is None:
            return
        flow.waiting = False
        sent = flow.packet
        udp = sent.payload
        if isinstance(answer, Refused):
            message = Icmp(ICMP_UNREACHABLE, UNREACHABLE_PORT, quoted=sent)
            packet = Ipv4(sent.dst, sent.src, PROTO_ICMP, message, PROVIDER.ttl - 1,
                          self.stack.next_ident())
        else:
            back = Udp(udp.dport, udp.sport, len(answer.data),
                       wire.udp_payload(udp.dport, udp.sport, answer.data))
            ttl = max(1, (answer.ttl or PROVIDER.ttl) - 1)
            packet = Ipv4(sent.dst, sent.src, PROTO_UDP, back, ttl, self.stack.next_ident())
        due = flow.started + round(answer.rtt * SECOND)
        self.clock.call_later(max(0, due - self.clock.now), self._back, packet, answer)

    def _back(self, packet: Ipv4, answer) -> None:
        self.note('internet.back', source=packet.src, dst=packet.dst,
                  rtt=f'{answer.rtt * 1000:.1f}'.replace('.', ','))
        self.stack.emit(packet)
