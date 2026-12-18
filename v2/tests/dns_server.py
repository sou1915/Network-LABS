"""A DNS server for the tests, on a lab PC: it answers from a small zone of its own."""

from __future__ import annotations

from ipaddress import IPv4Address

from netlabs.net.dns import (A, AUTHORITATIVE, CNAME, DNS_PORT, NAME_ERROR, PTR,
                             RECURSION_AVAILABLE, RESPONSE, Dns, Record, reversed_address)
from netlabs.net.packets import PROTO_UDP, Udp


class DnsServer:
    """Answers A questions from ZONE (name: address, or name: 'alias:other-name' for a
    CNAME) and PTR questions from the same names (unless not REVERSE); NXDOMAIN for the rest.
    SILENT: hears but does not answer. AUTHORITY: its answers say they are authoritative."""

    def __init__(self, host, zone: dict[str, str], ttl: int = 300,
                 authority: bool = False, reverse: bool = True) -> None:
        self.stack = host.stack
        self.zone = {name.lower(): value for name, value in zone.items()}
        self.ttl = ttl
        self.authority = authority
        self.reverse = reverse
        self.silent = False
        self.asked: list[Dns] = []
        host.stack.udp[DNS_PORT] = self._question

    def _question(self, packet, interface) -> None:
        message = packet.payload.payload
        if not isinstance(message, Dns) or message.is_response or not message.questions:
            return
        self.asked.append(message)
        if self.silent:
            return
        question = message.questions[0]
        answers = self._answers(question.name, question.type)
        flags = RESPONSE | (message.flags & 0x0100) | RECURSION_AVAILABLE
        if self.authority:
            flags |= AUTHORITATIVE
        if not answers and not self._exists(question.name):
            flags |= NAME_ERROR  # a name it has, of another type: no error, no answer
        response = Dns(message.ident, flags, message.questions, tuple(answers))
        datagram = Udp(DNS_PORT, packet.payload.sport, response.size, response)
        self.stack.send(packet.src, PROTO_UDP, datagram)

    def _exists(self, name: str) -> bool:
        address = reversed_address(name)
        if address is not None:
            return self.reverse and str(address) in self.zone.values()
        return name.lower() in self.zone

    def _answers(self, name: str, kind: int) -> list[Record]:
        if kind == PTR:
            if not self.reverse:
                return []
            address = reversed_address(name)
            names = [n for n, value in self.zone.items() if value == str(address)]
            return [Record(name, PTR, self.ttl, names[0])] if names else []
        value = self.zone.get(name.lower())
        if value is None:
            return []
        if value.startswith('alias:'):
            other = value[len('alias:'):]
            return [Record(name, CNAME, self.ttl, other)] + self._answers(other, kind)
        return [Record(name, A, self.ttl, IPv4Address(value))] if kind == A else []
