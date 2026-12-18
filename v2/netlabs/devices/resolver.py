"""Name lookups as a device's stub resolver makes them: one DNS question in a UDP datagram to
a server, asked again when no answer comes in time (RFC 1035, 7.2).

The question leaves from a port of its own, with an identifier of its own; a try that gets
no answer is sent again, the same, after the time each system waits. The answer is the first
response from the server, to that port, with that identifier and that question.
"""

from __future__ import annotations

import random
import weakref
from dataclasses import dataclass
from ipaddress import IPv4Address
from typing import Callable

from ..net.dns import CNAME, DNS_PORT, A, Dns, query
from ..net.mac import BROADCAST as BROADCAST_MAC
from ..net.packets import ETHERTYPE_IPV4, PROTO_UDP, Ipv4, Udp
from .ipstack import IpStack

EPHEMERAL = (49152, 65535)  # IANA's dynamic ports, where a client takes its own
BROADCAST = IPv4Address('255.255.255.255')  # where IOS asks when it knows no name server
_RANDOMS: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


def _random(stack: IpStack) -> random.Random:
    """The device's own random numbers: the same ports and identifiers every run."""
    if stack not in _RANDOMS:
        _RANDOMS[stack] = random.Random(f'dns {stack.device.name}')
    return _RANDOMS[stack]


@dataclass
class Result:
    outcome: str  # 'answer', 'timeout' (no try got one) or 'no-route'
    message: Dns | None = None  # the server's response
    tries: int = 0


class Lookup:
    """One question (NAME, KIND) to SERVER. TIMEOUTS: how long, in lab time, each try waits.
    `on_timeout(index)` after each try that got nothing; `on_done(Result)` at the end."""

    def __init__(self, stack: IpStack, server: IPv4Address, name: str, kind: int = A,
                 timeouts: tuple[int, ...] = (), on_timeout: Callable | None = None,
                 on_done: Callable[[Result], None] | None = None) -> None:
        self.stack = stack
        self.server = server
        self.name = name
        self.kind = kind
        self.timeouts = timeouts
        self.on_timeout = on_timeout
        self.on_done = on_done
        rng = _random(stack)
        self.port = rng.randint(*EPHEMERAL)
        while self.port in stack.udp:
            self.port = rng.randint(*EPHEMERAL)
        self.question = query(rng.randrange(0x10000), name, kind)
        self.done = False
        self.result: Result | None = None
        self._tries = 0
        self._timer = None

    @property
    def clock(self):
        return self.stack.clock

    def start(self) -> Lookup:
        self.stack.udp[self.port] = self._receive
        self._send()
        return self

    def abort(self) -> None:
        self._finish(Result('timeout', tries=self._tries), tell=False)

    def _send(self) -> None:
        message = self.question
        datagram = Udp(self.port, DNS_PORT, message.size, message)
        if self.server == BROADCAST:
            status = self._broadcast(datagram)
        else:
            status = self.stack.send(self.server, PROTO_UDP, datagram)
        self._tries += 1
        if status == 'no-route':
            self._finish(Result('no-route', tries=self._tries))
            return
        self._timer = self.clock.call_later(self.timeouts[self._tries - 1], self._expired)

    def _expired(self) -> None:
        self._timer = None
        if self.on_timeout is not None:
            self.on_timeout(self._tries - 1)
        if self.done:
            return
        if self._tries < len(self.timeouts):
            self._send()
        else:
            self._finish(Result('timeout', tries=self._tries))

    def _receive(self, packet, interface) -> None:
        datagram = packet.payload
        message = datagram.payload
        if (not isinstance(message, Dns) or not message.is_response
                or datagram.sport != DNS_PORT or message.ident != self.question.ident
                or message.questions[:1] != self.question.questions):
            return
        if packet.src != self.server and self.server != BROADCAST:
            return  # an answer to a broadcast question comes from whoever answers
        self._finish(Result('answer', message, self._tries))

    def _broadcast(self, datagram: Udp) -> str:
        """Out of every interface that is up and has an address, to everyone on its link."""
        sent = 'no-route'
        for interface in self.stack.interfaces.values():
            if interface.address is None or not interface.is_up:
                continue
            packet = Ipv4(interface.address.ip, BROADCAST, PROTO_UDP, datagram,
                          self.stack.profile.ttl, self.stack.next_ident())
            interface.send(BROADCAST_MAC, ETHERTYPE_IPV4, packet)
            sent = 'sent'
        return sent

    def _finish(self, result: Result, tell: bool = True) -> None:
        if self.done:
            return
        self.done = True
        self.result = result
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        if self.stack.udp.get(self.port) == self._receive:
            del self.stack.udp[self.port]
        if tell and self.on_done is not None:
            self.on_done(result)


def answer_of(message, asked: str, kind: int = A) -> tuple[str, list, list[str], int]:
    """(canonical name, addresses of KIND, aliases, shortest TTL) of a response: the CNAME
    chain is followed from ASKED."""
    canonical, aliases = asked, []
    names = {record.name.lower(): record for record in message.answers
             if record.type == CNAME}
    while canonical.lower() in names and len(aliases) < 16:
        record = names[canonical.lower()]
        aliases.append(record.name)
        canonical = record.data
    records = [record for record in message.answers
               if record.type == kind and record.name.lower() == canonical.lower()]
    ttl = min((record.ttl for record in records), default=0)
    return canonical, [record.data for record in records], aliases, ttl
