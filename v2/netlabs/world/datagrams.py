"""Real UDP from this computer, for the lab's Internet node (a DNS question to 8.8.8.8…).

Each flow (the lab's source address and port, the destination address and port) gets its own
UDP socket, opened when its first datagram leaves and closed after IDLE seconds without
traffic, as a home router's NAT does. The socket is connected to the destination: only what
that address and port send back comes in, and a port unreachable that comes back is seen as
a refusal. Ordinary sockets are enough: no administrator rights.

What comes back waits in the world's `answers` queue, as (flow, Arrival or Refused), until
the lab takes it.
"""

from __future__ import annotations

import queue
import select
import socket
import sys
import threading
import time
from dataclasses import dataclass
from ipaddress import IPv4Address

IDLE = 30.0  # seconds a flow's socket stays open without a datagram either way
MOST_FLOWS = 64  # flows open at the same time; the lab drops a new one beyond
LARGEST = 65507  # bytes of data in one datagram over IPv4
IP_RECVTTL = 12  # Linux: the TTL of what arrives, as ancillary data
IP_TTL_DATA = 2


@dataclass(frozen=True)
class Arrival:
    """A datagram that came back: its data, the seconds since the flow's last datagram left,
    and its TTL when it reached this computer (None where the system does not say)."""

    data: bytes
    rtt: float
    ttl: int | None = None


@dataclass(frozen=True)
class Refused:
    """The destination answered with a port unreachable (nothing listens there)."""

    rtt: float


class _Flow:
    def __init__(self, sock: socket.socket) -> None:
        self.sock = sock
        self.sent = time.monotonic()  # when its last datagram left
        self.active = self.sent  # when a datagram last went either way
        self.closed = False


class Datagrams:
    """The flows open to the real Internet. REDIRECT maps a destination (address, port) to
    where its datagrams really go, for the tests' own server on this computer."""

    def __init__(self, answers: queue.Queue, redirect: dict | None = None) -> None:
        self.answers = answers
        self.redirect = dict(redirect or {})
        self._flows: dict = {}
        self._lock = threading.Lock()

    def send(self, flow, dst: IPv4Address, port: int, data: bytes, ttl: int) -> str | None:
        """Send DATA to DST:PORT for FLOW, with TTL. None when it left, else why not."""
        with self._lock:
            open_flow = self._flows.get(flow)
            if open_flow is None:
                if len(self._flows) >= MOST_FLOWS:
                    return 'busy'
                try:
                    open_flow = _Flow(self._open(dst, port))
                except OSError as error:
                    return error.strerror or str(error)
                self._flows[flow] = open_flow
                threading.Thread(target=self._read, args=(flow, open_flow), daemon=True).start()
        try:
            open_flow.sock.setsockopt(socket.IPPROTO_IP, socket.IP_TTL, ttl)
            open_flow.sent = open_flow.active = time.monotonic()
            open_flow.sock.send(data[:LARGEST])
        except OSError as error:
            return error.strerror or str(error)
        return None

    def _open(self, dst: IPv4Address, port: int) -> socket.socket:
        host, real_port = self.redirect.get((dst, port), (str(dst), port))
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            if sys.platform.startswith('linux'):
                sock.setsockopt(socket.IPPROTO_IP, IP_RECVTTL, 1)
            sock.connect((host, real_port))
        except OSError:
            sock.close()
            raise
        return sock

    def _read(self, flow, open_flow: _Flow) -> None:
        sock = open_flow.sock
        try:
            while not open_flow.closed and time.monotonic() - open_flow.active < IDLE:
                if not select.select([sock], [], [], 0.5)[0]:
                    continue
                answer = self._receive(sock, open_flow)
                if answer is not None:
                    open_flow.active = time.monotonic()
                    self.answers.put((flow, answer))
        except (OSError, ValueError):  # closed under it
            pass
        finally:
            with self._lock:
                if self._flows.get(flow) is open_flow:
                    del self._flows[flow]
            sock.close()

    @staticmethod
    def _receive(sock: socket.socket, open_flow: _Flow):
        try:
            if hasattr(sock, 'recvmsg'):
                data, ancillary, _, _ = sock.recvmsg(LARGEST + 1, 64)
            else:  # Windows
                data, ancillary = sock.recv(LARGEST + 1), []
        except ConnectionError:  # an ICMP port unreachable came back
            return Refused(time.monotonic() - open_flow.sent)
        except BlockingIOError:
            return None
        return Arrival(data, time.monotonic() - open_flow.sent, _ttl(ancillary))

    def close(self) -> None:
        """Close every flow (the Internet node leaves the lab)."""
        with self._lock:
            flows = list(self._flows.values())
            self._flows.clear()
        for open_flow in flows:
            open_flow.closed = True


def _ttl(ancillary) -> int | None:
    for level, kind, data in ancillary:
        if level == socket.IPPROTO_IP and kind == IP_TTL_DATA and len(data) >= 4:
            return int.from_bytes(data[:4], sys.byteorder)
    return None
