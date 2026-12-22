"""A FortiGate's sessions: the policy check, source NAT, and the traffic to the FortiGate.

The first packet of a flow is checked against the policies (firewall.py). An accepted packet
opens a session; the packets after it, in both directions, follow the session without
another check, so replies need no policy of their own. A refused packet is dropped without
a word (no ICMP error), and so is a TCP segment that belongs to no session and is not a SYN
(`tcp-session-without-syn` is disabled by default). With `nat enable`, the source becomes the
address of the outgoing interface, and the replies are translated back.

Traffic to the FortiGate's own addresses: an echo request or a new TCP connection gets through
only when the interface it is sent to allows it (`set allowaccess ping ssh`) and it came in by
that interface.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from ipaddress import IPv4Address
from typing import Callable

from ..engine.scheduler import SECOND
from ..net.packets import (ICMP_ECHO_REQUEST, PROTO_ICMP, PROTO_TCP, PROTO_UDP, Icmp, Ipv4, Tcp,
                           transport_ports)
from . import fw_tcp
from .firewall import IMPLICIT_DENY, Objects
from .nat import _ports, _set_port

TIMEOUTS = {PROTO_ICMP: 60 * SECOND, PROTO_UDP: 180 * SECOND}  # see docs/FIDELITY.md
TIMEOUT = 3600 * SECOND
Key = tuple  # (protocol, source, source port, destination, destination port)
Say = Callable[[str], None]


@dataclass
class Session:
    """One flow: as it came in (ORIGINAL), and how it leaves after source NAT."""

    serial: int
    proto: int
    src: IPv4Address
    sport: int
    dst: IPv4Address
    dport: int
    policy: int
    inbound: str
    outbound: str
    started: int
    expires: int
    nat_ip: IPv4Address | None = None
    nat_port: int = 0
    gateway: IPv4Address | None = None
    packets: tuple[int, int] = (0, 0)  # original direction, reply direction
    tcp: fw_tcp.Track = field(default_factory=fw_tcp.Track)  # a TCP session's state

    @property
    def original(self) -> Key:
        return self.proto, self.src, self.sport, self.dst, self.dport

    @property
    def leaving(self) -> Key:
        """The original direction as it leaves the FortiGate."""
        if self.nat_ip is None:
            return self.original
        dport = self.nat_port if self.proto == PROTO_ICMP else self.dport
        return self.proto, self.nat_ip, self.nat_port, self.dst, dport

    @property
    def reply(self) -> Key:
        """What a reply looks like when it comes back, before it is translated."""
        proto, src, sport, dst, dport = self.leaving
        return proto, dst, dport, src, sport

    @property
    def returning(self) -> Key:
        """A reply once translated back: to the host that opened the session."""
        if self.proto == PROTO_ICMP:
            return self.proto, self.dst, self.sport, self.src, self.sport
        return self.proto, self.dst, self.dport, self.src, self.sport


def key(packet: Ipv4) -> Key:
    ports = _ports(packet, True) or (0, 0)
    return packet.proto, packet.src, ports[0], packet.dst, ports[1]


class Firewall:
    """The FortiGate's IpStack translator: policies, sessions and source NAT."""

    def __init__(self, device) -> None:
        self.device = device
        self.objects = Objects()
        self.sessions: list[Session] = []
        self.allowaccess: dict[str, set[str]] = {}  # interface name: ping, https, ssh...
        self.serial = 0
        self.tracer: Callable[[Ipv4], Say | None] | None = None  # diagnose debug flow
        self._traces: dict[int, tuple[Ipv4, Say]] = {}

    @property
    def now(self) -> int:
        return self.device.clock.now

    @property
    def stack(self):
        return self.device.stack

    def reset(self) -> None:
        self.objects.reset()
        self.sessions.clear()
        self.allowaccess.clear()

    def is_alias(self, ip: IPv4Address, interface) -> bool:
        return False  # virtual IPs and IP pools are not simulated yet

    def live(self) -> list[Session]:
        now = self.now
        self.sessions = [s for s in self.sessions if s.expires > now]
        return self.sessions

    def clear(self) -> int:
        """diagnose sys session clear: how many sessions it removed."""
        count = len(self.live())
        self.sessions.clear()
        return count

    # ---- packets that come in ----

    def inbound(self, packet: Ipv4, interface) -> Ipv4 | None:
        """A packet received on INTERFACE, before routing: a reply is translated back; an
        echo request to the FortiGate that its interface does not allow is dropped."""
        say = self.tracer(packet) if self.tracer is not None else None
        if say is not None:
            say(f'vd-root:0 received a packet(proto={packet.proto}, {_flow(packet)}) '
                f'from {interface.name}.{_icmp_detail(packet)}')
        body = packet.payload
        if isinstance(body, Icmp) and body.is_error and body.quoted is not None:
            packet = self._error_in(packet)
        else:
            packet = self._reply_in(packet, say)
        own = self.stack.owner(packet.dst)
        if own is not None:
            return self._local_in(packet, interface, own)
        if say is not None:
            if len(self._traces) > 64:
                self._traces.clear()  # broadcasts, which are never routed
            self._traces[id(packet)] = (packet, say)
        return packet

    def _reply_in(self, packet: Ipv4, say: Say | None) -> Ipv4:
        session = self._find(key(packet), 'reply')
        if session is None or session.nat_ip is None:
            return packet
        if say is not None:
            say(f'Find an existing session, id-{session.serial:08x}, reply direction')
            say(f'DNAT {packet.dst}:{session.nat_port}->{session.src}:{session.sport}')
        moved = replace(packet, dst=session.src)
        return _set_port(moved, False, session.sport) if _ports(packet, True) else moved

    def _local_in(self, packet: Ipv4, interface, own) -> Ipv4 | None:
        body = packet.payload
        if packet.proto == PROTO_TCP:
            if isinstance(body, Tcp) and self.device.tcp.knows(packet):
                return packet  # a connection of the FortiGate's own
            _, port = transport_ports(packet) or (0, 0)
            service = fw_tcp.SERVICES.get(port, '') if fw_tcp.opens(packet) else ''
        elif isinstance(body, Icmp) and body.type == ICMP_ECHO_REQUEST:
            port, service = None, 'ping'
        else:
            return packet  # replies to the FortiGate's own pings, DNS answers...
        if own is interface and service and service in self.allowaccess.get(own.name, ()):
            return packet
        self.device.note('fw.local-deny', interface=interface.name, dst=packet.dst,
                         owner=own.name, service=service, port=port)
        return None

    def _error_in(self, packet: Ipv4) -> Ipv4:
        """An ICMP error about a packet that left with source NAT: back to the host."""
        quoted = packet.payload.quoted
        session = self._find(key(quoted), 'leaving')
        if session is None or session.nat_ip is None:
            return packet
        inner = _set_port(replace(quoted, src=session.src), True, session.sport)
        dst = session.src if packet.dst == session.nat_ip else packet.dst
        return replace(packet, dst=dst, payload=replace(packet.payload, quoted=inner))

    # ---- packets routed through ----

    def outbound(self, packet: Ipv4, inbound, outbound) -> Ipv4 | None:
        """A packet routed from INBOUND out of OUTBOUND: it follows its session, or opens one
        if a policy accepts it (None: it is dropped)."""
        _, say = self._traces.pop(id(packet), (None, None))
        body = packet.payload
        if isinstance(body, Icmp) and body.is_error and body.quoted is not None:
            return packet if self._related(body.quoted) else self._drop(packet, None, say)
        flow = key(packet)
        session = self._find(flow, 'original')
        if session is not None:
            return self._original(packet, session, say)
        session = self._find(flow, 'returning')
        if session is not None:
            self._used(session, 1, packet)
            return packet
        return self._new(packet, inbound.name, outbound.name, say)

    def _original(self, packet: Ipv4, session: Session, say: Say | None) -> Ipv4:
        self._used(session, 0, packet)
        if say is not None:
            say(f'Find an existing session, id-{session.serial:08x}, original direction')
        return self._translate(packet, session, say)

    def _new(self, packet: Ipv4, inbound: str, outbound: str, say: Say | None) -> Ipv4 | None:
        if not fw_tcp.opens(packet):
            if say is not None:
                say('no session matched')
            self.device.note('fw.no-session', src=packet.src, dst=packet.dst)
            return None
        route = self.stack.table.lookup(packet.dst)
        self.serial += 1
        if say is not None:
            say(f'allocate a new session-{self.serial:08x}')
            gateway = route.next_hop if route is not None and route.next_hop else packet.dst
            say(f'find a route: gw-{gateway} via {outbound}')
            say(f'Check policy between {inbound} -> {outbound}')
        policy = self.objects.match(packet, inbound, outbound)
        if policy is None or policy.action != 'accept':
            if policy is not None:
                policy.hits += 1
            return self._drop(packet, policy, say)
        policy.hits += 1
        _, src, sport, dst, dport = key(packet)
        session = Session(self.serial, packet.proto, src, sport, dst, dport, policy.policyid,
                          inbound, outbound, self.now, self.now,
                          gateway=route.next_hop if route is not None else None)
        if policy.nat:
            address = self.stack.interfaces[outbound].address
            session.nat_ip = address.ip
            session.nat_port = self._free_port(packet.proto, address.ip, sport)
            if say is not None:
                say(f'find SNAT: IP-{session.nat_ip}, port-{session.nat_port}')
        if say is not None:
            say(f'Allowed by Policy-{policy.policyid}:' + (' SNAT' if policy.nat else ''))
        self.sessions.append(session)
        self.device.note('fw.accept', policy=policy.policyid, src=src, dst=dst,
                         nat=session.nat_ip, inbound=inbound, outbound=outbound)
        self._used(session, 0, packet)
        return self._translate(packet, session, say)

    def _drop(self, packet: Ipv4, policy, say: Say | None) -> None:
        number = IMPLICIT_DENY if policy is None else policy.policyid
        if say is not None:
            say(f'Denied by forward policy check (policy {number})')
        self.device.note('fw.deny', policy=number, src=packet.src, dst=packet.dst)
        return None

    def _translate(self, packet: Ipv4, session: Session, say: Say | None) -> Ipv4:
        if session.nat_ip is None:
            return packet
        if say is not None:
            say(f'SNAT {session.src}->{session.nat_ip}:{session.nat_port}')
        moved = replace(packet, src=session.nat_ip)
        return _set_port(moved, True, session.nat_port) if _ports(packet, True) else moved

    def _related(self, quoted: Ipv4) -> bool:
        """Whether an ICMP error quotes a packet of a session (either way)."""
        flow = key(quoted)
        return any(self._find(flow, side) is not None
                   for side in ('original', 'returning', 'leaving', 'reply'))

    # ---- the table ----

    def _find(self, flow: Key, side: str) -> Session | None:
        for session in self.live():
            if getattr(session, side) == flow:
                return session
        return None

    def _used(self, session: Session, direction: int, packet: Ipv4) -> None:
        lifetime = TIMEOUTS.get(session.proto, TIMEOUT)
        if session.proto == PROTO_TCP:
            lifetime = session.tcp.saw(packet, direction)
        session.expires = self.now + lifetime
        counts = list(session.packets)
        counts[direction] += 1
        session.packets = (counts[0], counts[1])

    def _free_port(self, proto: int, ip: IPv4Address, wanted: int) -> int:
        """WANTED when no session of PROTO uses it on IP, else the next free port."""
        used = {s.nat_port for s in self.live() if s.proto == proto and s.nat_ip == ip}
        port = wanted
        while port in used:
            port = port + 1 if port < 65535 else 1024
        return port


def _flow(packet: Ipv4) -> str:
    """10.1.1.10:1->8.8.8.8:2048, as debug flow writes a packet: an ICMP packet's
    identifier, then its type and code as one number (type * 256 + code)."""
    body = packet.payload
    if isinstance(body, Icmp):
        return f'{packet.src}:{body.ident}->{packet.dst}:{body.type * 256 + body.code}'
    _, src, sport, dst, dport = key(packet)
    return f'{src}:{sport}->{dst}:{dport}'


def _icmp_detail(packet: Ipv4) -> str:
    """ type=8, code=0, id=1, seq=128. after an ICMP packet's line."""
    body = packet.payload
    if not isinstance(body, Icmp):
        return ''
    return f' type={body.type}, code={body.code}, id={body.ident}, seq={body.seq}.'
