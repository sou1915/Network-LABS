"""One TCP connection (RFC 9293): the handshake, what arrives put in order, and the ways it
ends. What it sends is in tcp_sender.py.

Its owner gives it handlers, all optional:
    on_open(connection)         the handshake is over
    on_data(connection, bytes)  data arrived, in order
    on_finish(connection)       the other side has nothing more to send; without this handler
                                the connection closes its own side too
    on_close(connection, why)   it is over: 'closed', 'refused', 'reset', 'timeout',
                                'unreachable' (`code` has the ICMP code), 'no-route' or
                                'aborted' (abort() was called)
"""

from __future__ import annotations

import struct
from typing import Callable

from ..engine.scheduler import MILLISECOND
from ..net import wire_tcp
from ..net.packets import TCP_ACK, TCP_FIN, TCP_RST, TCP_SYN, Tcp
from .tcp_sender import DEFAULT_MSS, MODULUS, Sender, after

CLOSED, SYN_SENT, SYN_RECEIVED = 'CLOSED', 'SYN_SENT', 'SYN_RECEIVED'
ESTABLISHED, CLOSE_WAIT, LAST_ACK = 'ESTABLISHED', 'CLOSE_WAIT', 'LAST_ACK'
FIN_WAIT_1, FIN_WAIT_2, CLOSING = 'FIN_WAIT_1', 'FIN_WAIT_2', 'CLOSING'
TIME_WAIT = 'TIME_WAIT'
SENDING = (ESTABLISHED, CLOSE_WAIT, FIN_WAIT_1, CLOSING, LAST_ACK)
SACK_THEN_STAMP = b'\x01\x01\x04\x02\x01\x01\x08\x0a', b'\x04\x02\x08\x0a'


class Connection:
    def __init__(self, tcp, key: tuple, accept: Callable | None = None,
                 on_open: Callable | None = None, on_data: Callable | None = None,
                 on_finish: Callable | None = None, on_close: Callable | None = None) -> None:
        self.tcp = tcp
        self.key = key
        self.local, self.port, self.peer, self.peer_port = key
        self.on_open, self.on_data = accept or on_open, on_data
        self.on_finish, self.on_close = on_finish, on_close
        self.state = CLOSED
        self.why: str | None = None  # how it ended
        self.code: int | None = None  # the ICMP code, when unreachable
        self.timer = None
        self.sender = Sender(self, tcp.random.randrange(MODULUS))
        self._waits: tuple[int, ...] = ()  # the handshake's (see TcpProfile)
        self._refused = 0
        self._room = 0  # what we offer to receive
        self._next = 0  # the next byte we expect
        self._early: dict[int, tuple[bytes, bool]] = {}  # what came ahead of a hole
        self._must_answer = False
        self._offered = wire_tcp.Options()  # by the peer's SYN
        self._scale_out = self._scale_in = 0
        self._stamps = False
        self._echo = 0
        self._stamp_base = tcp.random.randrange(MODULUS)

    def __repr__(self) -> str:
        return f'<Connection {self.local}:{self.port} {self.peer}:{self.peer_port} {self.state}>'

    @property
    def clock(self):
        return self.tcp.clock

    @property
    def profile(self):
        return self.tcp.profile

    # ---- what its owner asks ----

    def send(self, data: bytes) -> None:
        """Send DATA, now or as soon as the connection and the peer's window allow."""
        if self.sender.closing or self.why is not None:
            raise ValueError(f'nothing more can be sent on {self!r}')
        self.sender.data += data
        self._push()

    def close(self) -> None:
        """Nothing more to send: a FIN follows the data (nothing to say yet: it ends here)."""
        if self.state == SYN_SENT and not self.sender.data:
            self.end('closed')
        elif not self.sender.closing and self.why is None:
            self.sender.closing = True
            self._push()

    def abort(self) -> None:
        """Drop the connection at once: the peer gets an RST."""
        if self.state not in (CLOSED, SYN_SENT, TIME_WAIT):
            self.emit(TCP_RST | TCP_ACK, self.sender.place())
        self.end('aborted')

    def forget(self) -> None:
        """Stop without a word to anyone."""
        self.cancel()
        self.state = CLOSED
        self.why = self.why or 'aborted'

    # ---- the handshake ----

    def open(self) -> None:
        self.state = SYN_SENT
        self._waits, self._room = self.profile.syn_waits, self.profile.window
        self.tcp.note('tcp.connect', dst=self.peer, port=self.peer_port)
        if not self._ask():
            self.wait(0, self.end, 'no-route')

    def answer(self, syn: Tcp) -> None:
        """A client's SYN on a port we listen on."""
        self.state = SYN_RECEIVED
        self._waits, self._room = self.profile.answer_waits, self.profile.answer_window
        self._agree(syn)
        self._ask()

    def _ask(self) -> bool:
        """Send our SYN (or SYN-ACK), and wait for its answer. False: no route."""
        self.sender.asked()
        self.wait(self._waits[self.sender.tries], self._ask_again)
        return self._syn()

    def _syn(self) -> bool:
        if self.state == SYN_SENT:
            return self.emit(TCP_SYN, self.sender.first, options=self._syn_options(None))
        return self.emit(TCP_SYN | TCP_ACK, self.sender.first,
                         options=self._syn_options(self._offered))

    def _ask_again(self) -> None:
        self.sender.tries += 1
        if self.sender.tries >= len(self._waits):
            self.end('timeout')
            return
        self.sender.lost()
        self._ask()

    def _syn_options(self, offered: wire_tcp.Options | None) -> bytes:
        """The options of our SYN; in a SYN-ACK, only those the peer's SYN had (OFFERED)."""
        options = struct.pack('!BBH', wire_tcp.MSS, 4, self.tcp.mss(self.peer))
        for name in self.profile.options:
            if name == 'scale' and (offered is None or offered.scale is not None):
                options += bytes((wire_tcp.NOP, wire_tcp.SCALE, 3, self.profile.scale))
            elif name == 'sack' and (offered is None or offered.sack):
                options += bytes((wire_tcp.NOP, wire_tcp.NOP, wire_tcp.SACK_PERMITTED, 2))
            elif name == 'stamp' and (offered is None or offered.stamp is not None):
                options += self._stamp()
        return options.replace(*SACK_THEN_STAMP)  # side by side they need no padding (Linux)

    def _agree(self, syn: Tcp) -> None:
        """What the peer's SYN says: its first number, its window and its options."""
        self._next = (syn.seq + 1) % MODULUS
        offered = self._offered = wire_tcp.read_options(syn.options)
        if offered.stamp is not None and 'stamp' in self.profile.options:
            self._stamps, self._echo = True, offered.stamp[0]
        if offered.scale is not None and 'scale' in self.profile.options:
            self._scale_out, self._scale_in = offered.scale, self.profile.scale
        mss = min(offered.mss or DEFAULT_MSS, self.tcp.mss(self.peer))
        self.sender.opened(mss - (len(self._stamp()) if self._stamps else 0), syn.window)

    def _established(self) -> None:
        self.cancel()
        self.sender.tries = 0
        self.sender.measure()
        self.state = ESTABLISHED
        self.tcp.note('tcp.open', peer=self.peer, port=self.peer_port, local=self.port)
        if self.on_open is not None:
            self.on_open(self)

    # ---- sending ----

    def _stamp(self) -> bytes:
        return struct.pack('!BBBBII', wire_tcp.NOP, wire_tcp.NOP, wire_tcp.TIMESTAMPS, 10,
                           self._stamp_clock(), self._echo)

    def _stamp_clock(self) -> int:
        return (self._stamp_base + self.clock.now // MILLISECOND) % MODULUS

    def emit(self, flags: int, seq: int, data: bytes = b'', options: bytes = b'') -> bool:
        """Send one segment. False: no route."""
        window = self._room
        if not flags & TCP_SYN:
            window = -(-window >> self._scale_in)  # rounded up, as Linux does
            options = self._stamp() if self._stamps else b''
        if flags & TCP_RST:
            window = 0
        if flags & TCP_ACK:
            self._must_answer = False
        if flags & TCP_FIN and self.state in (ESTABLISHED, CLOSE_WAIT):
            self.state = FIN_WAIT_1 if self.state == ESTABLISHED else LAST_ACK
        segment = Tcp(self.port, self.peer_port, seq, self._next if flags & TCP_ACK else 0,
                      flags, window, data, options)
        return self.tcp.send(self.local, self.peer, segment)

    def _push(self) -> None:
        if self.state in SENDING:
            self.sender.push()

    def _acknowledge(self) -> None:
        self.emit(TCP_ACK, self.sender.place())

    def _reject(self, ack: int) -> None:
        """An RST for a segment that acknowledges what we never sent."""
        self.tcp.send(self.local, self.peer, Tcp(self.port, self.peer_port, ack, flags=TCP_RST))

    # ---- receiving ----

    def receive(self, segment: Tcp) -> None:
        if self.state == SYN_SENT:
            self._answered(segment)
        elif self._acceptable(segment) and self._acknowledged(segment):
            self._take(segment)
            if self._must_answer and self.state != CLOSED:
                self._acknowledge()

    def _answered(self, segment: Tcp) -> None:
        """What answers our SYN."""
        flags = segment.flags
        if flags & TCP_ACK and segment.ack != self.sender.nxt:
            if not flags & TCP_RST:
                self._reject(segment.ack)
            return
        if flags & TCP_RST:
            if flags & TCP_ACK:
                self._was_refused()
            return
        if not flags & TCP_SYN:
            return
        self._agree(segment)
        if not flags & TCP_ACK:  # both sides asked at once
            self.state = SYN_RECEIVED
            self._syn()
            return
        self.sender.una = segment.ack
        self._acknowledge()
        self._established()
        self._push()

    def _was_refused(self) -> None:
        waits = self.profile.refused_waits
        if self._refused == len(waits):
            self.end('refused')
            return
        self.wait(waits[self._refused], self._ask_refused)
        self._refused += 1

    def _ask_refused(self) -> None:
        self.sender.lost()
        self._ask()

    def _acceptable(self, segment: Tcp) -> bool:
        """RFC 9293, 3.10.7.4: whether it is in the window; an RST or a SYN ends here."""
        flags = segment.flags
        if self.state == SYN_RECEIVED and flags & (TCP_SYN | TCP_RST) == TCP_SYN \
                and (segment.seq + 1) % MODULUS == self._next:
            if not flags & TCP_ACK:
                self._syn()  # the client did not get our SYN-ACK
            return bool(flags & TCP_ACK)  # both sides had asked at once
        ahead = (segment.seq - self._next) % MODULUS
        length = len(segment.data) + bool(flags & TCP_FIN)
        inside = ahead < self._room or 1 <= (ahead + length) % MODULUS <= self._room \
            or ahead == length == 0  # a shut window still lets acknowledgments in
        if flags & TCP_RST:
            if ahead == 0:
                self.end('refused' if self.state == SYN_RECEIVED else 'reset')
            elif inside:
                self._acknowledge()  # RFC 5961: a real peer will say it again, exactly
            return False
        if inside and not flags & TCP_SYN:
            return bool(flags & TCP_ACK)
        self._acknowledge()
        if self.state == TIME_WAIT:
            self.wait(self.profile.time_wait, self.end, 'closed')
        return False

    def _acknowledged(self, segment: Tcp) -> bool:
        """The acknowledgment and the window; False when the segment stops here."""
        sender, ack = self.sender, segment.ack
        window = segment.window << self._scale_out
        if self.state == SYN_RECEIVED:
            if ack != sender.nxt:
                self._reject(ack)
                return False
            sender.una, sender.window = ack, window
            self._established()
        if after(ack, sender.max):
            self._acknowledge()
            return False
        stamp = wire_tcp.read_options(segment.options).stamp if self._stamps else None
        if stamp is not None:  # (the peer's clock, ours when it heard us): RFC 7323, 4
            sender.echoed = (self._stamp_clock() - stamp[1]) % MODULUS * MILLISECOND
            if not after(segment.seq, self._next) and not after(self._echo, stamp[0]):
                self._echo = stamp[0]
        plain = not segment.data and not segment.flags & TCP_FIN
        if sender.acknowledge(ack, window, plain):
            self._fin_acknowledged()
        self._push()
        return self.state != CLOSED

    def _fin_acknowledged(self) -> None:
        """Our FIN is acknowledged."""
        if self.state == FIN_WAIT_1:
            self.state = FIN_WAIT_2
            if self.on_data is None:  # nobody reads what may still come: a limited wait
                self.wait(self.profile.time_wait, self.end, 'timeout')
        elif self.state == CLOSING:
            self._linger()
        elif self.state == LAST_ACK:
            self.end('closed')

    def _take(self, segment: Tcp) -> None:
        """The data, put in order, and the peer's FIN."""
        fin = bool(segment.flags & TCP_FIN)
        if not segment.data and not fin:
            return
        self._must_answer = True
        if self.state not in (ESTABLISHED, FIN_WAIT_1, FIN_WAIT_2):
            return  # its FIN already came: nothing new can follow
        known = self._early.get(segment.seq, (b'', False))
        if len(segment.data) + fin >= len(known[0]) + known[1]:
            self._early[segment.seq] = segment.data, fin
        while self.why is None:
            seq = next((s for s in self._early if not after(s, self._next)), None)
            if seq is None:
                break
            data, fin = self._early.pop(seq)
            end = (seq + len(data)) % MODULUS
            if after(end, self._next):
                fresh = data[(self._next - seq) % MODULUS:]
                self._next = end
                if self.on_data is not None:
                    self.on_data(self, fresh)
            if fin and end == self._next and self.why is None:
                self._finished()
                break

    def _finished(self) -> None:
        """The peer's FIN, in its place."""
        self._next = (self._next + 1) % MODULUS
        self._must_answer = True
        self._early.clear()
        if self.state == ESTABLISHED:
            self.state = CLOSE_WAIT
            if self.on_finish is not None:
                self.on_finish(self)
            else:
                self.close()
        elif self.state == FIN_WAIT_1:
            self.state = CLOSING
        elif self.state == FIN_WAIT_2:
            self._linger()

    def unreachable(self, code: int, seq: int | None) -> None:
        """An ICMP unreachable about a segment of ours. On most systems it ends a connection
        that is opening; an open one goes on, sending again until an answer or the end."""
        if self.state == SYN_SENT and seq == self.sender.first \
                and self.profile.unreachable_ends:
            self.code = code
            self.end('unreachable')

    def told_again(self, number: int) -> None:
        self.tcp.note('tcp.again', dst=self.peer, port=self.peer_port, number=number)

    # ---- the end ----

    def _linger(self) -> None:
        """Both FINs are acknowledged: only a late segment may still come."""
        if self._must_answer:
            self._acknowledge()
        self.state = TIME_WAIT
        self.wait(self.profile.time_wait, self.end, 'closed')
        self._tell('closed')

    def end(self, why: str) -> None:
        self.cancel()
        self.state = CLOSED
        self.tcp.connections.pop(self.key, None)
        self._tell(why)

    def _tell(self, why: str) -> None:
        if self.why is not None:
            return
        self.why = why
        self.tcp.note('tcp.end', peer=self.peer, port=self.peer_port, why=why)
        if self.on_close is not None:
            self.on_close(self, why)

    # ---- one timer: the handshake's, the data's or the end's ----

    def wait(self, delay: int, callback: Callable, *args) -> None:
        self.cancel()
        self.timer = self.clock.call_later(delay, self._ring, callback, args)

    def _ring(self, callback: Callable, args: tuple) -> None:
        self.timer = None
        callback(*args)

    def cancel(self) -> None:
        if self.timer is not None:
            self.timer.cancel()
            self.timer = None
