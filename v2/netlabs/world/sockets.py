"""Real probes through ICMP sockets, on Linux and macOS.

Linux gives ping sockets to ordinary users (the `net.ipv4.ping_group_range` setting, open on
most distributions): the kernel fills in the identifier, and ICMP errors about the probe
arrive in the socket's error queue (IP_RECVERR), with the address of the router that sent
them. A UDP socket gets its errors the same way, so a UDP probe needs no rights either.

macOS gives ordinary users an ICMP datagram socket that receives whole IP packets, like the
raw socket an administrator gets on Linux; `RawPing` reads those.
"""

from __future__ import annotations

import os
import random
import select
import socket
import struct
import sys
import time
from ipaddress import IPv4Address

from .probes import (EXCEEDED, REPLY, TIMEOUT, UNREACHABLE, Answer, Prober, echo_request)

IP_RECVERR = 11  # Linux: ICMP errors go to the socket's error queue
IP_RECVTTL = 12  # Linux: the TTL of what arrives, as ancillary data
IP_TTL_DATA = 2  # the ancillary data that carries it (IP_TTL)
ORIGIN_ICMP = 2  # SO_EE_ORIGIN_ICMP: the error came in an ICMP message
KINDS = {0: REPLY, 3: UNREACHABLE, 11: EXCEEDED}


def _wait(sock: socket.socket, deadline: float) -> bool:
    left = deadline - time.perf_counter()
    return left > 0 and bool(select.select([sock], [], [], left)[0])


class DatagramPing(Prober):
    """Linux's ping socket, and UDP sockets, with IP_RECVERR."""

    name = 'socket ping (Linux)'
    udp_probes = True

    def missing(self) -> str | None:
        if not sys.platform.startswith('linux'):
            return 'Linux seulement'
        try:
            socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_ICMP).close()
        except OSError as error:
            return error.strerror or str(error)
        return None

    def echo(self, dst, ttl, size, timeout) -> Answer:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_ICMP)
        seq = random.randrange(1, 0x10000)
        return self._probe(sock, echo_request(0, seq, size), (str(dst), 0), ttl, timeout,
                           lambda data: len(data) >= 8 and data[0] == 0 and
                           struct.unpack('!H', data[6:8])[0] == seq)

    def udp(self, dst, port, ttl, size, timeout) -> Answer:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        return self._probe(sock, bytes(size), (str(dst), port), ttl, timeout, lambda data: False)

    def _probe(self, sock, message: bytes, address, ttl: int, timeout: float, ours) -> Answer:
        with sock:
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_TTL, ttl)
            sock.setsockopt(socket.IPPROTO_IP, IP_RECVERR, 1)
            sock.setsockopt(socket.IPPROTO_IP, IP_RECVTTL, 1)
            start = time.perf_counter()
            sock.sendto(message, address)
            while _wait(sock, start + timeout):
                answer = self._error(sock, start) or self._reply(sock, start, ours)
                if answer is not None:
                    return answer
        return Answer(TIMEOUT)

    @staticmethod
    def _error(sock, start: float) -> Answer | None:
        try:
            flags = socket.MSG_ERRQUEUE | socket.MSG_DONTWAIT
            _, ancillary, _, _ = sock.recvmsg(2048, 1024, flags)
        except (BlockingIOError, InterruptedError):
            return None
        return read_error(ancillary, time.perf_counter() - start)

    @staticmethod
    def _reply(sock, start: float, ours) -> Answer | None:
        try:
            data, ancillary, _, address = sock.recvmsg(2048, 1024, socket.MSG_DONTWAIT)
        except (BlockingIOError, InterruptedError):
            return None
        except OSError:  # the error itself, reported once before the error queue is read
            return None
        if not ours(data):
            return None
        return Answer(REPLY, IPv4Address(address[0]), time.perf_counter() - start,
                      _ttl(ancillary))


def read_error(ancillary, rtt: float) -> Answer | None:
    """The answer an error queue entry tells of: the ICMP type and code, and the address of
    who sent it (struct sock_extended_err, then a sockaddr_in)."""
    error, ttl = None, _ttl(ancillary)
    for level, kind, data in ancillary:
        if level == socket.IPPROTO_IP and kind == IP_RECVERR and len(data) >= 24:
            error = data
    if error is None:
        return None
    _, origin, icmp_type, code, _, _, _ = struct.unpack('=IBBBBII', error[:16])
    if origin != ORIGIN_ICMP or icmp_type not in (3, 11):
        return None
    return Answer(KINDS[icmp_type], IPv4Address(error[20:24]), rtt, ttl, code)


def _ttl(ancillary) -> int | None:
    for level, kind, data in ancillary:
        if level == socket.IPPROTO_IP and kind == IP_TTL_DATA and len(data) >= 4:
            return struct.unpack('=i', data[:4])[0]
    return None


class RawPing(Prober):
    """An ICMP socket that receives whole IP packets: macOS's datagram socket, or a raw
    socket for an administrator elsewhere."""

    name = 'socket ICMP'

    def __init__(self) -> None:
        self.kind = socket.SOCK_DGRAM if sys.platform == 'darwin' else socket.SOCK_RAW

    def missing(self) -> str | None:
        try:
            socket.socket(socket.AF_INET, self.kind, socket.IPPROTO_ICMP).close()
        except OSError as error:
            return error.strerror or str(error)
        return None

    def echo(self, dst, ttl, size, timeout) -> Answer:
        ident = (os.getpid() ^ random.randrange(0x10000)) & 0xFFFF
        seq = random.randrange(1, 0x10000)
        with socket.socket(socket.AF_INET, self.kind, socket.IPPROTO_ICMP) as sock:
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_TTL, ttl)
            start = time.perf_counter()
            sock.sendto(echo_request(ident, seq, size), (str(dst), 0))
            while _wait(sock, start + timeout):
                data, _ = sock.recvfrom(4096)
                answer = read_packet(data, ident, seq, time.perf_counter() - start)
                if answer is not None:
                    return answer
        return Answer(TIMEOUT)


def read_packet(data: bytes, ident: int, seq: int, rtt: float) -> Answer | None:
    """What a received IP packet says about our echo request IDENT/SEQ, if it is about it:
    its echo reply, or an error that quotes it."""
    if len(data) < 28 or data[0] >> 4 != 4:
        return None
    header = (data[0] & 0x0F) * 4
    source, ttl = IPv4Address(data[12:16]), data[8]
    icmp = data[header:]
    if len(icmp) < 8 or icmp[0] not in KINDS:
        return None
    if icmp[0] == 0:
        mine = struct.unpack('!HH', icmp[4:8]) == (ident, seq)
        return Answer(REPLY, source, rtt, ttl) if mine else None
    quoted = icmp[8:]
    if len(quoted) < 28 or quoted[0] >> 4 != 4:
        return None
    inner = quoted[(quoted[0] & 0x0F) * 4:]
    if len(inner) < 8 or inner[0] != 8 or struct.unpack('!HH', inner[4:8]) != (ident, seq):
        return None
    return Answer(KINDS[icmp[0]], source, rtt, ttl, icmp[1])
