"""Ping and traceroute as a device's stack runs them. Each system prints the results its own way."""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from ipaddress import IPv4Address
from typing import Callable

from ..engine.scheduler import SECOND
from ..net.packets import (
    ICMP_ECHO_REPLY, ICMP_ECHO_REQUEST, ICMP_TIME_EXCEEDED, ICMP_UNREACHABLE, PROTO_ICMP,
    PROTO_UDP, UNREACHABLE_PORT, Icmp, Ipv4, Udp,
)
from .ipstack import IpStack

_IDENTS = itertools.count(1)


@dataclass
class Probe:
    """One echo request or traceroute probe, and what came back for it."""

    seq: int
    sent: int
    ttl: int | None = None
    outcome: str = 'pending'
    received: int | None = None
    source: IPv4Address | None = None
    reply_ttl: int | None = None
    code: int | None = None

    @property
    def rtt(self) -> int | None:
        """Round-trip time in microseconds."""
        return None if self.received is None else self.received - self.sent


ProbeHandler = Callable[[Probe], None]


class _Job:
    """Probes sent one after the other; each waits for its answer or its timeout."""

    def __init__(self, stack: IpStack, dst: IPv4Address, timeout: int, interval: int,
                 on_probe: ProbeHandler | None) -> None:
        self.stack = stack
        self.dst = dst
        self.timeout = timeout
        self.interval = interval
        self.on_probe = on_probe
        self.ident = next(_IDENTS) & 0xFFFF
        self.probes: list[Probe] = []
        self.done = False
        self.on_done: Callable[[], None] | None = None
        self._current: Probe | None = None
        self._timer = None

    @property
    def clock(self):
        return self.stack.clock

    def start(self):
        self.stack.listeners.append(self._listen)
        self._send()
        return self

    def abort(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
        self._stop()

    def _stop(self) -> None:
        if self.done:
            return
        if self._listen in self.stack.listeners:
            self.stack.listeners.remove(self._listen)
        self.done = True
        if self.on_done is not None:
            self.on_done()

    def _launch(self, probe: Probe, proto: int, payload, ttl: int | None, wait_on_failure: bool):
        self.probes.append(probe)
        self._current = probe
        status = self.stack.send(self.dst, proto, payload, ttl=ttl)
        if status == 'no-route' and not wait_on_failure:
            self._finish(probe, 'no-route')
            return
        outcome = 'no-route' if status == 'no-route' else 'timeout'
        self._timer = self.clock.call_later(self.timeout, self._expire, probe, outcome)

    def _expire(self, probe: Probe, outcome: str) -> None:
        if probe is self._current:
            self._finish(probe, outcome)

    def _finish(self, probe: Probe, outcome: str, packet: Ipv4 | None = None) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        self._current = None
        probe.outcome = outcome
        probe.received = self.clock.now
        if packet is not None:
            probe.source = packet.src
            probe.reply_ttl = packet.ttl
            if isinstance(packet.payload, Icmp):
                probe.code = packet.payload.code
        if self.on_probe is not None:
            self.on_probe(probe)  # it may abort the job
        if not self.done:
            self._next()

    def _error_outcome(self, packet: Ipv4) -> str:
        icmp = packet.payload
        if icmp.type == ICMP_TIME_EXCEEDED:
            return 'ttl-exceeded'
        if packet.src == packet.dst:
            return 'host-unreachable'  # this device's own stack: ARP got no answer
        return 'unreachable'

    def _listen(self, packet: Ipv4) -> bool:
        raise NotImplementedError

    def _send(self) -> None:
        raise NotImplementedError

    def _next(self) -> None:
        raise NotImplementedError


class Ping(_Job):
    """COUNT echo requests to DST."""

    def __init__(self, stack: IpStack, dst: IPv4Address, *, count: int = 5,
                 timeout: int = 2 * SECOND, data: int = 72, interval: int = 0,
                 ttl: int | None = None, wait_on_failure: bool = True,
                 on_probe: ProbeHandler | None = None, pattern: bytes | None = None) -> None:
        super().__init__(stack, dst, timeout, interval, on_probe)
        self.count = count
        self.data = data
        # the data's bytes: PATTERN repeated (None: zeros)
        self.content = (pattern * (data // len(pattern) + 1))[:data] if pattern else None
        self.ttl = ttl
        self.wait_on_failure = wait_on_failure

    def _send(self) -> None:
        if self.done:
            return
        seq = len(self.probes)
        echo = Icmp(ICMP_ECHO_REQUEST, 0, self.ident, seq, self.data, content=self.content)
        probe = Probe(seq, self.clock.now, self.ttl)
        self._launch(probe, PROTO_ICMP, echo, self.ttl, self.wait_on_failure)

    def _next(self) -> None:
        if len(self.probes) >= self.count:
            self._stop()
        else:
            self.clock.call_later(self.interval, self._send)

    def _listen(self, packet: Ipv4) -> bool:
        icmp = packet.payload
        probe = self._current
        if not isinstance(icmp, Icmp) or probe is None:
            return False
        if icmp.type == ICMP_ECHO_REPLY:
            if icmp.ident == self.ident and icmp.seq == probe.seq:
                self._finish(probe, 'reply', packet)
                return True
            return False
        quoted = icmp.quoted.payload if icmp.quoted is not None else None
        if icmp.is_error and isinstance(quoted, Icmp) and quoted.type == ICMP_ECHO_REQUEST:
            if quoted.ident == self.ident and quoted.seq == probe.seq:
                self._finish(probe, self._error_outcome(packet), packet)
                return True
        return False


class Traceroute(_Job):
    """Probes with TTL 1, 2, 3... until DST answers. IOS sends UDP probes, Windows ICMP echoes."""

    def __init__(self, stack: IpStack, dst: IPv4Address, *, method: str = 'udp',
                 probes: int = 3, max_ttl: int = 30, timeout: int = 3 * SECOND,
                 wait_on_failure: bool = True, on_probe: ProbeHandler | None = None,
                 on_hop: Callable[[int, list[Probe]], None] | None = None) -> None:
        super().__init__(stack, dst, timeout, 0, on_probe)
        self.method = method
        self.wait_on_failure = wait_on_failure
        self.per_hop = probes
        self.max_ttl = max_ttl
        self.on_hop = on_hop
        self.hop = 1
        self.sport = 49152 + self.ident % 16384
        self.reached = False

    def _send(self) -> None:
        if self.done:
            return
        seq = len(self.probes)
        if self.method == 'udp':
            proto, payload = PROTO_UDP, Udp(self.sport, 33434 + seq)
        else:
            proto, payload = PROTO_ICMP, Icmp(ICMP_ECHO_REQUEST, 0, self.ident, seq, 64)
        probe = Probe(seq, self.clock.now, self.hop)
        self._launch(probe, proto, payload, self.hop, self.wait_on_failure)

    def _next(self) -> None:
        current = [p for p in self.probes if p.ttl == self.hop]
        if len(current) < self.per_hop:
            self._send()
            return
        if self.on_hop is not None:
            self.on_hop(self.hop, current)
        finished = any(p.outcome in ('arrived', 'unreachable', 'host-unreachable') for p in current)
        self.reached = any(p.outcome == 'arrived' for p in current)
        if finished or self.hop >= self.max_ttl:
            self._stop()
            return
        self.hop += 1
        self._send()

    def _listen(self, packet: Ipv4) -> bool:
        icmp = packet.payload
        probe = self._current
        if not isinstance(icmp, Icmp) or probe is None:
            return False
        if icmp.type == ICMP_ECHO_REPLY and self.method == 'icmp':
            if icmp.ident == self.ident and icmp.seq == probe.seq:
                self._finish(probe, 'arrived', packet)
                return True
            return False
        if not icmp.is_error or icmp.quoted is None or not self._mine(icmp.quoted, probe):
            return False
        outcome = self._error_outcome(packet)
        if icmp.type == ICMP_UNREACHABLE and icmp.code == UNREACHABLE_PORT:
            outcome = 'arrived'
        self._finish(probe, outcome, packet)
        return True

    def _mine(self, quoted: Ipv4, probe: Probe) -> bool:
        inner = quoted.payload
        if self.method == 'udp':
            if not isinstance(inner, Udp):
                return False
            return inner.sport == self.sport and inner.dport == 33434 + probe.seq
        return isinstance(inner, Icmp) and inner.ident == self.ident and inner.seq == probe.seq
