"""An OSPF neighbour: its state machine (RFC 2328, 10.3) and the database exchange with it
(10.6 to 10.9): DB Descriptions, then LS Requests until both databases are the same."""

from __future__ import annotations

from ipaddress import IPv4Address

from ...engine.scheduler import MILLISECOND, SECOND
from ...net.ospf import (
    INIT as INIT_BIT, LSA_HEADER, MASTER, MORE, MTU, NO_ROUTER, Ack, Dbd, Key, Lsa, Lsr, Lsu,
    compare,
)
from .config import RETRANSMIT, TRANSMIT_DELAY

DOWN, INIT, TWO_WAY, EXSTART, EXCHANGE, LOADING, FULL = range(7)
STATE_NAMES = ('DOWN', 'INIT', '2WAY', 'EXSTART', 'EXCHANGE', 'LOADING', 'FULL')
HEADERS_PER_DBD = (MTU - 20 - 24 - 8 - 12) // LSA_HEADER  # IP, OSPF, DBD and LLS headers
KEYS_PER_LSR = (MTU - 20 - 24) // 12


class Neighbor:
    """A router heard on one OSPF interface, known by its address there."""

    def __init__(self, iface, router_id: IPv4Address, address: IPv4Address) -> None:
        self.iface = iface
        self.process = iface.process
        self.router_id = router_id
        self.address = address
        self.priority = 0
        self.dr = NO_ROUTER  # what its Hellos declare: interface addresses
        self.bdr = NO_ROUTER
        self.state = DOWN
        self.changes = 0  # state changes, as `show ip ospf neighbor detail` counts them
        self.since = self.clock.now  # when it was first heard
        self.master = False  # whether this router is the master of the exchange
        self.dd_seq = 0
        self.summary: list[Lsa] = []  # what is still to describe in DB Descriptions
        self.requests: dict[Key, Lsa] = {}  # what it holds newer: to ask for
        self.retransmit: dict[Key, Lsa] = {}  # flooded to it, not yet acknowledged
        self.retransmissions = 0
        self._asked: set[Key] = set()  # the requests of the last LS Request sent
        self._received: tuple | None = None  # (flags, seq) of the last DBD it sent
        self._sent: Dbd | None = None  # the last DBD sent to it
        self._dead = None  # timers
        self._dbd_timer = None
        self._lsr_timer = None
        self._lsu_timer = None

    def __repr__(self) -> str:
        return f'<Neighbor {self.router_id} {STATE_NAMES[self.state]}>'

    @property
    def clock(self):
        return self.process.clock

    @property
    def state_name(self) -> str:
        return STATE_NAMES[self.state]

    @property
    def described(self) -> bool:
        """Whether this exchange took a DB Description from it (`show ip ospf neighbor
        detail` then gives the options of its DBDs)."""
        return self._received is not None

    def dead_due(self) -> int:
        """Microseconds until the dead timer expires."""
        return max(0, self._dead.when - self.clock.now) if self._dead else 0

    # ---- the state machine ----

    def _set(self, state: int, reason: str) -> None:
        old, self.state = self.state, state
        self.changes += 1
        self.process.neighbor_changed(self, old, state, reason)

    def hello_received(self) -> None:
        if self._dead is not None:
            self._dead.cancel()
        self._dead = self.clock.call_later(self.iface.dead * SECOND, self.kill,
                                           'Dead timer expired')
        if self.state == DOWN:
            self.since = self.clock.now
            self._set(INIT, 'Received Hello')

    def two_way_received(self) -> None:
        if self.state == INIT:
            self._set(TWO_WAY, '2-Way Received')
        if self.state == TWO_WAY and self.iface.wants_adjacency(self):
            self._start_exstart('AdjOK?')

    def one_way_received(self) -> None:
        if self.state >= TWO_WAY:
            self._forget()
            self._set(INIT, '1-Way')

    def adjacency_ok(self) -> None:
        """AdjOK?: after an election, start or end the adjacency."""
        wanted = self.iface.wants_adjacency(self)
        if self.state == TWO_WAY and wanted:
            self._start_exstart('AdjOK?')
        elif self.state >= EXSTART and not wanted:
            self._forget()
            self._set(TWO_WAY, 'AdjOK?')

    def restart(self, reason: str) -> None:
        """SeqNumberMismatch or BadLSReq: the exchange starts over."""
        if self.state >= EXCHANGE:
            self._forget()
            self._start_exstart(reason)

    def kill(self, reason: str) -> None:
        """The neighbour is gone: its dead timer expired, or the interface went down."""
        if self.state == DOWN and self not in self.iface.neighbors.values():
            return
        self._forget()
        if self._dead is not None:
            self._dead.cancel()
            self._dead = None
        self.iface.neighbors.pop(self.address, None)
        self._set(DOWN, reason)

    def _forget(self) -> None:
        """Drop what the exchange and the flooding hold (RFC 2328, 10.3: lists cleared)."""
        self.summary.clear()
        self.requests.clear()
        self.retransmit.clear()
        self._asked.clear()
        self._received = None
        self._sent = None
        for name in ('_dbd_timer', '_lsr_timer', '_lsu_timer'):
            timer = getattr(self, name)
            if timer is not None:
                timer.cancel()
            setattr(self, name, None)

    # ---- the database exchange ----

    def _start_exstart(self, reason: str) -> None:
        self._forget()
        self.master = True
        self.dd_seq = (self.clock.now // MILLISECOND) & 0x7FFFFFFF or 1
        self._set(EXSTART, reason)
        self._send_dbd(Dbd(INIT_BIT | MORE | MASTER, self.dd_seq))

    def _send_dbd(self, packet: Dbd) -> None:
        self._sent = packet
        self.process.send(self.iface, self.address, packet)
        if self._dbd_timer is not None:
            self._dbd_timer.cancel()
            self._dbd_timer = None
        if self.master:
            self._dbd_timer = self.clock.call_later(RETRANSMIT * SECOND, self._resend_dbd)

    def _resend_dbd(self) -> None:
        self._dbd_timer = None
        if self._sent is not None and self.state in (EXSTART, EXCHANGE):
            self.retransmissions += 1
            self._send_dbd(self._sent)

    def dbd_received(self, packet: Dbd) -> None:
        if self.state == INIT:
            self.two_way_received()
        if self.state < EXSTART:
            return
        received = (packet.flags, packet.seq)
        duplicate = received == self._received
        if self.state == EXSTART:
            self._negotiate(packet)
            return
        if duplicate:
            if not self.master and self._sent is not None:
                self.process.send(self.iface, self.address, self._sent)  # the slave answers
            return
        if self.state != EXCHANGE:
            self.restart('SeqNumberMismatch')
            return
        if packet.flags & INIT_BIT or bool(packet.flags & MASTER) == self.master:
            self.restart('SeqNumberMismatch')
            return
        expected = self.dd_seq if self.master else self.dd_seq + 1
        if packet.seq != expected:
            self.restart('SeqNumberMismatch')
            return
        self._received = received
        self._take(packet)

    def _negotiate(self, packet: Dbd) -> None:
        mine = self.process.router_id
        everything = INIT_BIT | MORE | MASTER
        if packet.flags & everything == everything and not packet.headers \
                and self.router_id > mine:
            self.master = False
            self.dd_seq = packet.seq
        elif not packet.flags & (INIT_BIT | MASTER) and packet.seq == self.dd_seq \
                and self.router_id < mine:
            self.master = True
        else:
            return
        self._received = (packet.flags, packet.seq)
        self.summary = self.process.summary_list(self)
        self._set(EXCHANGE, 'Negotiation Done')
        if self.master:
            self._take(packet)
        else:
            self._reply()

    def _take(self, packet: Dbd) -> None:
        """An accepted DB Description: ask for what it holds newer, then answer."""
        for header in packet.headers:
            held = self.process.lookup(self.iface.area, header.key)
            if held is None or compare(header, held) > 0:
                self.requests[header.key] = header
        if self.master:
            if self._dbd_timer is not None:
                self._dbd_timer.cancel()
                self._dbd_timer = None
            done = not packet.flags & MORE and not self._sent.flags & MORE
            self.dd_seq += 1
            if done:
                self._exchange_done()
            else:
                headers = self._next_headers()
                self._send_dbd(Dbd(self._more_flag() | MASTER, self.dd_seq, headers))
        else:
            self.dd_seq = packet.seq
            self._reply()
            if not packet.flags & MORE and not self._sent.flags & MORE:
                self._exchange_done()

    def _reply(self) -> None:
        """The slave's answer: the master's sequence number and its next headers."""
        headers = self._next_headers()
        self._send_dbd(Dbd(self._more_flag(), self.dd_seq, headers))

    def _next_headers(self) -> tuple[Lsa, ...]:
        chunk = self.summary[:HEADERS_PER_DBD]
        del self.summary[:HEADERS_PER_DBD]
        return tuple(chunk)

    def _more_flag(self) -> int:
        """M, while headers are left to describe (once the next ones are taken)."""
        return MORE if self.summary else 0

    def _exchange_done(self) -> None:
        if self.requests:
            self._set(LOADING, 'Exchange Done')
            self._send_lsr()
        else:
            self._set(FULL, 'Exchange Done')

    # ---- requests, updates and acknowledgements ----

    def _send_lsr(self) -> None:
        self._lsr_timer = None
        if self.state not in (EXCHANGE, LOADING) or not self.requests:
            return
        keys = tuple(list(self.requests)[:KEYS_PER_LSR])
        self._asked = set(keys)
        self.process.send(self.iface, self.address, Lsr(keys))
        self._lsr_timer = self.clock.call_later(RETRANSMIT * SECOND, self._send_lsr)

    def lsr_received(self, packet: Lsr) -> None:
        if self.state < EXCHANGE:
            return
        lsas = []
        for key in packet.keys:
            lsa = self.process.lookup(self.iface.area, key)
            if lsa is None:
                self.restart('BadLSReq')
                return
            lsas.append(lsa.aged(lsa.age + TRANSMIT_DELAY))
        if lsas:
            self.process.send(self.iface, self.address, Lsu(tuple(lsas)))

    def satisfied(self, lsa: Lsa) -> None:
        """LSA came in: a request for this instance (or an older one) is answered."""
        wanted = self.requests.get(lsa.key)
        if wanted is None or compare(lsa, wanted) < 0:
            return
        del self.requests[lsa.key]
        self._asked.discard(lsa.key)
        if self._asked or self.state != LOADING:
            return
        if self._lsr_timer is not None:
            self._lsr_timer.cancel()
            self._lsr_timer = None
        if self.requests:
            self._send_lsr()  # the next requests, now that these are answered
        else:
            self._set(FULL, 'Loading Done')

    def ack_received(self, packet: Ack) -> None:
        if self.state < EXCHANGE:
            return
        for header in packet.headers:
            listed = self.retransmit.get(header.key)
            if listed is not None and compare(header, listed) == 0:
                del self.retransmit[header.key]

    def flood_to(self, lsa: Lsa) -> None:
        """LSA was flooded to it: keep it until acknowledged, sent again every 5 s."""
        self.retransmit[lsa.key] = lsa
        if self._lsu_timer is None:
            self._lsu_timer = self.clock.call_later(RETRANSMIT * SECOND, self._resend_lsu)

    def _resend_lsu(self) -> None:
        self._lsu_timer = None
        if not self.retransmit or self.state < EXCHANGE:
            return
        lsas = []
        for key, listed in self.retransmit.items():
            held = self.process.lookup(self.iface.area, key)
            lsa = held if held is not None and compare(held, listed) == 0 else listed
            lsas.append(lsa.aged(lsa.age + TRANSMIT_DELAY))
        self.retransmissions += 1
        self.process.send(self.iface, self.address, Lsu(tuple(lsas)))
        self._lsu_timer = self.clock.call_later(RETRANSMIT * SECOND, self._resend_lsu)
