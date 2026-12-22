"""TCP on a device (RFC 9293): the ports it listens on, its connections, and the answers to
segments that belong to none.

A service calls `listen(port, accept)`; `accept(connection)` is called once a client's
handshake is over. A client calls `connect(address, port, ...)`. What a connection then does
is in tcp_connection.py, and what differs from one system to another in tcp_profiles.py.

It is plugged into the IPv4 stack from outside: the stack hands it every TCP packet for the
device, and shows it the ICMP errors.
"""

from __future__ import annotations

import random
from ipaddress import IPv4Address
from typing import Callable

from ..net.packets import (ICMP_UNREACHABLE, IP_DONT_FRAGMENT, PROTO_TCP, TCP_ACK, TCP_FIN,
                           TCP_RST, TCP_SYN, Icmp, Ipv4, Raw, Tcp, transport_ports)
from .tcp_connection import Connection
from .tcp_sender import MODULUS

LOCAL_MSS = 1460  # an Ethernet MTU of 1500 without the two headers
Key = tuple[IPv4Address, int, IPv4Address, int]  # our address and port, theirs


class TcpStack:
    """One device's TCP."""

    def __init__(self, stack, unsimulated: dict[int, str] | None = None) -> None:
        self.stack = stack
        self.profile = stack.profile.tcp
        self.listeners: dict[int, Callable[[Connection], None]] = {}
        self.connections: dict[Key, Connection] = {}
        self.unsimulated = unsimulated or {}  # ports of services the lab does not have yet
        # the same ports and sequence numbers every run
        self.random = random.Random(f'tcp {stack.device.name}')
        stack.protocols[PROTO_TCP] = self._receive
        stack.listeners.append(self._heard)

    @property
    def clock(self):
        return self.stack.clock

    def note(self, code: str, /, **data) -> None:
        self.stack.note(code, **data)

    def reset(self) -> None:
        """The device restarts or leaves the lab: nothing is left, and nobody is told."""
        for connection in list(self.connections.values()):
            connection.forget()
        self.connections.clear()
        self.listeners.clear()

    # ---- opening ----

    def listen(self, port: int, accept: Callable[[Connection], None]) -> None:
        self.listeners[port] = accept

    def unlisten(self, port: int) -> None:
        """No new connection on PORT; those that are open go on."""
        self.listeners.pop(port, None)

    def connect(self, dst: IPv4Address, port: int, src: IPv4Address | None = None,
                **handlers) -> Connection:
        """Open a connection to DST; HANDLERS: on_open, on_data, on_finish, on_close (see
        Connection). It is told of everything later, never before this returns."""
        local = src or self._source(dst)
        sport = self._free_port(local, dst, port)
        connection = Connection(self, (local, sport, dst, port), **handlers)
        self.connections[connection.key] = connection
        connection.open()
        return connection

    def _source(self, dst: IPv4Address) -> IPv4Address:
        """The address a packet to DST leaves from: DST itself when it is ours."""
        if self._mine(dst):
            return dst
        route = self.stack.table.lookup(dst)
        interface = self.stack.interfaces[route.interface] if route is not None else None
        if interface is None or interface.address is None:
            return IPv4Address(0)
        return interface.address.ip

    def _free_port(self, local: IPv4Address, dst: IPv4Address, port: int) -> int:
        while True:
            sport = self.random.randint(*self.profile.ports)
            if (local, sport, dst, port) not in self.connections \
                    and sport not in self.listeners:
                return sport

    def _mine(self, ip: IPv4Address) -> bool:
        return self.stack.owner(ip) is not None or \
            (self.stack.profile.loopback and ip.is_loopback)

    # ---- sending ----

    def mss(self, dst: IPv4Address) -> int:
        """The largest segment this device says it takes from DST."""
        route = self.stack.table.lookup(dst)
        if self._mine(dst) or route is None or route.next_hop is None:
            return LOCAL_MSS
        return self.profile.remote_mss

    def send(self, src: IPv4Address, dst: IPv4Address, segment: Tcp) -> bool:
        """Send SEGMENT; False when there is no route."""
        stack = self.stack
        if self._mine(dst):
            return stack.send(dst, PROTO_TCP, segment, src) != 'no-route'
        flags = IP_DONT_FRAGMENT if self.profile.dont_fragment else 0
        packet = Ipv4(src, dst, PROTO_TCP, segment, stack.profile.ttl, stack.next_ident(),
                      flags=flags)
        return stack.emit(packet) != 'no-route'

    # ---- receiving ----

    def knows(self, packet: Ipv4) -> bool:
        """Whether PACKET belongs to a connection of this device."""
        ports = transport_ports(packet)
        return ports is not None and \
            (packet.dst, ports[1], packet.src, ports[0]) in self.connections

    def _receive(self, packet: Ipv4, interface) -> None:
        segment = packet.payload
        if not isinstance(segment, Tcp) or not self._mine(packet.dst):
            return  # a fragment, a wrong checksum, or a broadcast: dropped without a word
        key = (packet.dst, segment.dport, packet.src, segment.sport)
        connection = self.connections.get(key)
        if connection is not None:
            connection.receive(segment)
            return
        if segment.flags & TCP_RST:
            return
        asks = segment.flags & (TCP_SYN | TCP_ACK) == TCP_SYN
        if asks and segment.dport in self.listeners:
            connection = Connection(self, key, accept=self.listeners[segment.dport])
            self.connections[key] = connection
            connection.answer(segment)
            return
        if asks and segment.dport in self.unsimulated:
            self.note('tcp.not-simulated', port=segment.dport, src=packet.src,
                      service=self.unsimulated[segment.dport])
            return
        if asks:
            self.note('tcp.closed-port', port=segment.dport, src=packet.src)
        self._refuse(packet, segment)

    def _refuse(self, packet: Ipv4, segment: Tcp) -> None:
        """RFC 9293, 3.5.2: the RST that answers a segment of no connection."""
        reset = refusal(segment)
        self.clock.call_later(self.stack.profile.reply_delay, self.send, packet.dst, packet.src,
                              reset)

    def _heard(self, packet: Ipv4) -> bool:
        """An ICMP error about a segment we sent goes to its connection."""
        error = packet.payload
        if not isinstance(error, Icmp) or not error.is_error or error.quoted is None \
                or error.quoted.proto != PROTO_TCP:
            return False
        quoted = error.quoted
        sport, dport = transport_ports(quoted) or (0, 0)
        connection = self.connections.get((quoted.src, sport, quoted.dst, dport))
        if connection is not None and error.type == ICMP_UNREACHABLE:
            connection.unreachable(error.code, _sequence(quoted))
        return True


def refusal(segment: Tcp) -> Tcp:
    if segment.flags & TCP_ACK:
        return Tcp(segment.dport, segment.sport, segment.ack, flags=TCP_RST)
    length = len(segment.data) + bool(segment.flags & TCP_SYN) + bool(segment.flags & TCP_FIN)
    return Tcp(segment.dport, segment.sport, 0, (segment.seq + length) % MODULUS,
               TCP_RST | TCP_ACK)


def _sequence(quoted: Ipv4) -> int | None:
    """The sequence number of the segment an ICMP error quotes."""
    body = quoted.payload
    if isinstance(body, Raw):
        return int.from_bytes(body.data[4:8], 'big') if len(body.data) >= 8 else None
    return body.seq
