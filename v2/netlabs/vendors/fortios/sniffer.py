"""What diagnose sniffer packet reads and writes: its filter (in the words of tcpdump, which
it takes: host, src, dst, net, port, icmp, udp, tcp, arp, and, or, not) and one line per
packet."""

from __future__ import annotations

from ipaddress import IPv4Address, IPv4Network

from ...net.packets import (
    ARP_REQUEST, ETHERTYPE_ARP, ETHERTYPE_IPV4, ICMP_ECHO_REPLY, ICMP_ECHO_REQUEST,
    ICMP_TIME_EXCEEDED, ICMP_UNREACHABLE, PROTO_ICMP, PROTO_TCP, PROTO_UDP, TCP_ACK, TCP_FIN,
    TCP_PSH, TCP_RST, TCP_SYN, Arp, Icmp, Ipv4, Tcp, Udp, transport_ports,
)

PROTOCOLS = {'icmp': PROTO_ICMP, 'udp': PROTO_UDP, 'tcp': PROTO_TCP}


class FilterError(ValueError):
    """A filter the lab does not read; the message is the word it stopped at."""


class Filter:
    """A filter as typed between quotes ('none': every packet)."""

    def __init__(self, text: str) -> None:
        self.words = [] if text.strip() in ('', 'none') else text.split()
        self.position = 0
        self.tree = self._or() if self.words else None
        if self.position != len(self.words):
            raise FilterError(self.words[self.position])

    def admits(self, frame) -> bool:
        return self.tree is None or _test(self.tree, frame)

    # ---- reading: or, and, not, then a primitive ----

    def _peek(self) -> str | None:
        return self.words[self.position] if self.position < len(self.words) else None

    def _take(self) -> str:
        word = self._peek()
        if word is None:
            raise FilterError(self.words[-1] if self.words else '')
        self.position += 1
        return word

    def _or(self):
        node = self._and()
        while self._peek() == 'or':
            self._take()
            node = ('or', node, self._and())
        return node

    def _and(self):
        node = self._not()
        while self._peek() == 'and':
            self._take()
            node = ('and', node, self._not())
        return node

    def _not(self):
        if self._peek() == 'not':
            self._take()
            return ('not', self._not())
        return self._primitive()

    def _primitive(self):
        word = self._take()
        if word in PROTOCOLS or word == 'arp':
            return ('proto', word)
        side = 'any'
        if word in ('src', 'dst'):
            side, word = word, self._take()
        try:
            if word == 'host':
                return ('host', side, IPv4Address(self._take()))
            if word == 'net':
                return ('net', side, IPv4Network(self._take(), strict=False))
            if word == 'port':
                return ('port', side, int(self._take()))
            if side != 'any':
                return ('host', side, IPv4Address(word))  # src 10.1.1.1
        except ValueError:
            raise FilterError(self.words[self.position - 1]) from None
        raise FilterError(word)


def _addresses(frame) -> tuple[IPv4Address | None, IPv4Address | None]:
    body = frame.payload
    if isinstance(body, Ipv4):
        return body.src, body.dst
    if isinstance(body, Arp):
        return body.sender_ip, body.target_ip
    return None, None


def _test(node, frame) -> bool:
    kind = node[0]
    if kind == 'or':
        return _test(node[1], frame) or _test(node[2], frame)
    if kind == 'and':
        return _test(node[1], frame) and _test(node[2], frame)
    if kind == 'not':
        return not _test(node[1], frame)
    body = frame.payload
    if kind == 'proto':
        if node[1] == 'arp':
            return frame.ethertype == ETHERTYPE_ARP
        return isinstance(body, Ipv4) and body.proto == PROTOCOLS[node[1]]
    src, dst = _addresses(frame)
    side = node[1]
    if kind in ('host', 'net'):
        wanted = (lambda ip: ip == node[2]) if kind == 'host' else (lambda ip: ip in node[2])
        sides = {'src': [src], 'dst': [dst], 'any': [src, dst]}[side]
        return any(ip is not None and wanted(ip) for ip in sides)
    ports = transport_ports(body) if isinstance(body, Ipv4) else None
    if ports is None:
        return False
    return node[2] in {'src': ports[:1], 'dst': ports[1:], 'any': ports}[side]


def summary(frame) -> str | None:
    """The packet's line after its time (None: a frame the sniffer does not show)."""
    body = frame.payload
    if frame.ethertype == ETHERTYPE_ARP and isinstance(body, Arp):
        if body.op == ARP_REQUEST:
            return f'arp who-has {body.target_ip} tell {body.sender_ip}'
        return f'arp reply {body.sender_ip} is-at {body.sender_mac}'
    if frame.ethertype != ETHERTYPE_IPV4 or not isinstance(body, Ipv4):
        return None
    inner = body.payload
    if isinstance(inner, Icmp):
        return f'{body.src} -> {body.dst}: icmp: {_icmp(inner)}'
    if isinstance(inner, Udp):
        return f'{body.src}.{inner.sport} -> {body.dst}.{inner.dport}: udp {inner.data}'
    if isinstance(inner, Tcp):
        return f'{body.src}.{inner.sport} -> {body.dst}.{inner.dport}: {_tcp(inner)}'
    return f'{body.src} -> {body.dst}: ip-proto-{body.proto}'


def _tcp(tcp: Tcp) -> str:
    """syn 761714898, syn 3291168205 ack 2057246591, psh 2057246591 ack 3291168206, ack 7: a
    segment that only acknowledges shows no sequence number."""
    words = [f'{name} {tcp.seq}' for flag, name in
             ((TCP_SYN, 'syn'), (TCP_FIN, 'fin'), (TCP_RST, 'rst'), (TCP_PSH, 'psh'))
             if tcp.flags & flag][:1]
    if tcp.flags & TCP_ACK:
        words.append(f'ack {tcp.ack}')
    return ' '.join(words)


def _icmp(icmp: Icmp) -> str:
    if icmp.type == ICMP_ECHO_REQUEST:
        return 'echo request'
    if icmp.type == ICMP_ECHO_REPLY:
        return 'echo reply'
    if icmp.type == ICMP_TIME_EXCEEDED:
        return 'time exceeded in-transit'
    if icmp.type == ICMP_UNREACHABLE and icmp.quoted is not None:
        return f'{icmp.quoted.dst} unreachable'
    return f'type-#{icmp.type}'
