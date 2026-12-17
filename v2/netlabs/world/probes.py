"""What a real probe brings back, the probers' common shape, and the world they run in."""

from __future__ import annotations

import queue
import struct
import sys
import threading
from dataclasses import dataclass
from ipaddress import IPv4Address

from .datagrams import Datagrams

REPLY = 'reply'  # the destination answered the echo request
EXCEEDED = 'ttl-exceeded'  # a router on the way: time exceeded in transit
UNREACHABLE = 'unreachable'  # a router or the destination: destination unreachable
TIMEOUT = 'timeout'  # nothing came back in time
ERROR = 'error'  # this computer could not send the probe

WAIT = 4.0  # seconds a probe waits for its answer (Windows ping's default timeout)
MOST_AT_ONCE = 32  # probes in flight at the same time; the lab drops what comes beyond
LARGEST = 1472  # bytes of data in one probe: an Ethernet frame, without fragments


@dataclass(frozen=True)
class Answer:
    kind: str
    source: IPv4Address | None = None  # who answered
    rtt: float = 0.0  # seconds from the request to the answer
    ttl: int | None = None  # the answer's TTL when it reached this computer
    code: int = 0  # an unreachable's ICMP code
    reason: str = ''  # why a probe could not be sent


class Unsupported(Exception):
    """This prober cannot send that kind of probe on this computer."""


class Prober:
    """One way to send real probes. `missing()` says why it cannot work here (None: it can).
    Most send only echo requests; `udp_probes` says when it sends traceroute's UDP probes."""

    name = 'prober'
    udp_probes = False

    def missing(self) -> str | None:
        raise NotImplementedError

    def echo(self, dst: IPv4Address, ttl: int, size: int, timeout: float) -> Answer:
        raise NotImplementedError

    def udp(self, dst: IPv4Address, port: int, ttl: int, size: int, timeout: float) -> Answer:
        raise Unsupported(self.name)


class Nowhere(Prober):
    """No prober works on this computer: REASONS say why each could not."""

    name = 'none'

    def __init__(self, reasons: list[str]) -> None:
        self.reasons = reasons

    def missing(self) -> str:
        return '; '.join(self.reasons)

    def echo(self, dst, ttl, size, timeout) -> Answer:
        return Answer(ERROR, reason=self.missing())


def best() -> Prober:
    """The first prober that can work on this computer."""
    if sys.platform == 'win32':
        from .windows import IcmpApi
        candidates = [IcmpApi()]
    else:
        from .command import PingCommand
        from .sockets import DatagramPing, RawPing
        candidates = [DatagramPing(), RawPing(), PingCommand()]
    reasons = []
    for prober in candidates:
        reason = prober.missing()
        if reason is None:
            return prober
        reasons.append(f'{prober.name} : {reason}')
    return Nowhere(reasons)


class World:
    """Runs probes, one thread each; their answers wait in `answers`, as (key, Answer), until
    the lab takes them. THREADS False runs each probe at once (tests use a fake prober).
    Real datagrams (`datagrams`) put what comes back in the same queue; REDIRECT sends those
    for an (address, port) elsewhere (the tests' own DNS server on this computer)."""

    def __init__(self, prober: Prober | None = None, threads: bool = True,
                 redirect: dict | None = None) -> None:
        self._prober = prober
        self.threads = threads
        self.answers: queue.Queue = queue.Queue()
        self.datagrams = Datagrams(self.answers, redirect)  # real UDP (DNS...)
        self._lock = threading.Lock()
        self._missing: tuple[str | None] | None = None
        self.flying = 0

    @property
    def prober(self) -> Prober:
        with self._lock:
            if self._prober is None:
                self._prober = best()
            return self._prober

    def missing(self) -> str | None:
        """Why real probes cannot be sent from this computer, or None (asked once)."""
        if self._missing is None:
            self._missing = (self.prober.missing(),)
        return self._missing[0]

    def ask(self, key, kind: str, dst: IPv4Address, ttl: int, size: int,
            port: int = 0, timeout: float = WAIT) -> bool:
        """Send one probe (KIND 'echo' or 'udp'); False when too many are in flight."""
        if self.flying >= MOST_AT_ONCE:
            return False
        self.flying += 1
        work = (key, kind, dst, ttl, min(size, LARGEST), port, timeout)
        if self.threads:
            threading.Thread(target=self._probe, args=work, daemon=True).start()
        else:
            self._probe(*work)
        return True

    def _probe(self, key, kind, dst, ttl, size, port, timeout) -> None:
        prober = self.prober
        try:
            if kind == 'udp':
                answer = prober.udp(dst, port, ttl, size, timeout)
            else:
                answer = prober.echo(dst, ttl, size, timeout)
        except Unsupported:
            answer = Answer(ERROR, reason='unsupported')
        except Exception as error:  # the probe must always answer, or the lab waits for it
            answer = Answer(ERROR, reason=str(error) or type(error).__name__)
        self.answers.put((key, answer))

    def taken(self) -> None:
        """The lab took one answer."""
        self.flying = max(0, self.flying - 1)


# ---- ICMP messages as bytes, for the probers that build or read them ----

def checksum(data: bytes) -> int:
    """The Internet checksum (RFC 1071)."""
    if len(data) % 2:
        data += b'\0'
    total = sum(struct.unpack(f'!{len(data) // 2}H', data))
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return ~total & 0xFFFF


def echo_request(ident: int, seq: int, size: int) -> bytes:
    """An ICMP echo request with SIZE bytes of data, as Windows fills them (abcd…)."""
    data = bytes(0x61 + index % 23 for index in range(size))
    header = struct.pack('!BBHHH', 8, 0, 0, ident, seq)
    return struct.pack('!BBHHH', 8, 0, checksum(header + data), ident, seq) + data
