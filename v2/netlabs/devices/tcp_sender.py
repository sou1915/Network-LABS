"""What a TCP connection sends: its data until it is acknowledged, within the window the peer
offers and the one the network seems to bear (RFC 5681), and again when it is lost, after a
wait that follows the time answers take (RFC 6298).
"""

from __future__ import annotations

from ..engine.scheduler import SECOND
from ..net.packets import TCP_ACK, TCP_FIN, TCP_PSH

MODULUS = 1 << 32  # sequence numbers start again from zero after 2^32 - 1
DEFAULT_MSS = 536  # what a side that gives no MSS takes (RFC 9293, 3.7.1)
INITIAL_SEGMENTS = 10  # sent before the first acknowledgment (RFC 6928)
LONGEST_RTO = 120 * SECOND
DUPLICATES = 3  # acknowledgments of the same byte that mean a segment is lost (RFC 5681)


def after(a: int, b: int) -> bool:
    """Whether sequence number A comes after B, around 2^32 too."""
    return 0 < (a - b) % MODULUS < MODULUS // 2


class Sender:
    """One direction of CONNECTION. Between `una` and `nxt`, bytes are on their way."""

    def __init__(self, connection, first: int) -> None:
        self.connection = connection
        self.first = first  # our SYN's number
        self.una = self.nxt = self.max = first  # the oldest not acknowledged, next, highest
        self.data = bytearray()  # from una on, sent or not
        self.closing = False  # a FIN follows the data
        self.finished = False  # and it is acknowledged
        self.window = 0  # the peer's
        self.mss = DEFAULT_MSS
        self.tries = 0  # how many times the same bytes were sent again
        self.congestion, self.threshold = 0, MODULUS
        self._duplicates = 0
        self._timed: tuple[int, int] | None = None  # (what must be acknowledged, sent when)
        self.echoed: int | None = None  # the time an answer took, by its timestamp
        self._smoothed: int | None = None
        self._variance = 0
        self.rto = SECOND

    @property
    def now(self) -> int:
        return self.connection.clock.now

    def asked(self) -> None:
        """Our SYN goes out: it counts for one number."""
        self.nxt = self.max = (self.first + 1) % MODULUS
        self._timed = (self.nxt, self.now) if self.tries == 0 else None

    def opened(self, mss: int, window: int) -> None:
        self.mss, self.window = mss, window
        self.congestion = INITIAL_SEGMENTS * mss

    def flying(self) -> int:
        return (self.nxt - self.una) % MODULUS

    def waiting(self) -> bool:
        """Whether something sent is not acknowledged."""
        return self.una != self.max

    def place(self) -> int:
        """The number of a segment without data: the highest (the peer would take a lower one
        for a late segment and not read it), but not past the window: a probe went there."""
        end = (self.una + self.window) % MODULUS
        return end if after(self.max, end) else self.max

    def push(self) -> None:
        """Send what the windows allow, then the FIN."""
        connection = self.connection
        fin = self.closing and not self.finished
        while self.flying() < len(self.data) + fin:
            start = self.flying()
            room = max(0, min(self.mss, min(self.window, self.congestion) - start))
            data = bytes(self.data[start:start + room])
            if not data and start < len(self.data):
                break  # no room
            self._transmit(data)
        if connection.timer is None and (self.data or fin):
            connection.wait(self.rto, self._again)  # for an answer, or for the window to open

    def _transmit(self, data: bytes) -> None:
        """Send DATA from `nxt` on, with the FIN when it ends what we have to say."""
        flags, start = TCP_ACK, self.nxt
        last = self.flying() + len(data) == len(self.data)
        if data and last:
            flags |= TCP_PSH
        if last and self.closing:
            flags |= TCP_FIN
        self.nxt = (start + len(data) + bool(flags & TCP_FIN)) % MODULUS
        if after(self.nxt, self.max):
            if self._timed is None and self.max == start:
                self._timed = (self.nxt, self.now)
            self.max = self.nxt
        self.connection.emit(flags, start, data)

    def _again(self) -> None:
        """No acknowledgment in time: start again from the oldest byte."""
        connection = self.connection
        self.tries += 1
        if self.tries > connection.profile.retries:
            connection.end('timeout')
            return
        self.rto = min(self.rto * 2, LONGEST_RTO)
        self.threshold = max((self.max - self.una) % MODULUS // 2, 2 * self.mss)
        self.congestion = self.mss
        self.nxt = self.una
        self._duplicates = 0
        if self.window == 0 and self.data:
            self._transmit(bytes(self.data[:1]))  # is it still shut? (RFC 9293, 3.8.6.1)
            connection.wait(self.rto, self._again)
            return
        self.lost()
        self.push()

    def lost(self) -> None:
        """Something is sent again: an answer could be to either one (Karn's algorithm)."""
        self._timed = None
        self.connection.told_again(self.tries)

    # ---- what the peer says ----

    def acknowledge(self, ack: int, window: int, plain: bool) -> bool:
        """The peer has everything before ACK and offers WINDOW; PLAIN: its segment carried
        nothing else. Returns whether this acknowledges our FIN."""
        shut, same = self.window == 0, window == self.window
        if after(ack, self.una):
            self.window = window
            return self._advance(ack)
        if ack != self.una:
            return False  # an old segment
        self.window = window
        if shut:
            self.tries = 0  # it answers our probes: it is there
            if window:
                self.nxt = self.una
        elif plain and same and self.waiting():
            self._duplicate()
        return False

    def _advance(self, ack: int) -> bool:
        count = (ack - self.una) % MODULUS
        ends = self.closing and count > len(self.data)
        del self.data[:count]
        self.una = ack
        if after(ack, self.nxt):
            self.nxt = ack
        self.measure()
        self._duplicates = self.tries = 0
        if self.congestion < self.threshold:
            self.congestion += min(count, self.mss)
        else:
            self.congestion += max(1, self.mss * self.mss // self.congestion)
        self.connection.cancel()
        self.finished = self.finished or ends
        return ends

    def _duplicate(self) -> None:
        """The same acknowledgment again: the third one means a segment is lost."""
        self._duplicates += 1
        if self._duplicates != DUPLICATES:
            return
        self.tries += 1
        self.lost()
        self.threshold = max((self.max - self.una) % MODULUS // 2, 2 * self.mss)
        self.congestion = self.threshold
        back, self.nxt = self.nxt, self.una
        self._transmit(bytes(self.data[:self.mss]))
        self.nxt = back

    def measure(self) -> None:
        """RFC 6298: how long to wait before sending again, from the time answers take. An
        answer to something sent twice counts only when a timestamp says to which one."""
        if self._timed is not None and not after(self._timed[0], self.una):
            elapsed, self._timed = self.now - self._timed[1], None
        elif self._timed is None and self.echoed is not None:
            elapsed = self.echoed
        else:
            return
        if self._smoothed is None:
            self._smoothed, self._variance = elapsed, elapsed // 2
        else:
            self._variance += (abs(self._smoothed - elapsed) - self._variance) // 4
            self._smoothed += (elapsed - self._smoothed) // 8
        rto = max(self.connection.profile.least_rto, self._smoothed + 4 * self._variance)
        self.rto = min(rto, LONGEST_RTO)
