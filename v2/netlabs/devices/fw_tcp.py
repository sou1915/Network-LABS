"""The states a FortiGate gives a TCP session, and how long it keeps it in each.

The numbers are those `diagnose sys session list` shows in proto_state. The durations are the
defaults of config system global: tcp-halfopen-timer, tcp-halfclose-timer, tcp-timewait-timer,
tcp-rst-timer, and the session TTL (config system session-ttl) once established.
"""

from __future__ import annotations

from ..engine.scheduler import SECOND
from ..net.packets import PROTO_TCP, TCP_ACK, TCP_FIN, TCP_RST, TCP_SYN, Ipv4, tcp_flags

ESTABLISHED, SYN_SENT, SYN_ANSWERED, HALF_CLOSED, TIME_WAIT, CLOSED = 1, 2, 3, 4, 5, 6
LIFETIME = {SYN_SENT: 10 * SECOND, SYN_ANSWERED: 10 * SECOND, ESTABLISHED: 3600 * SECOND,
            HALF_CLOSED: 120 * SECOND, TIME_WAIT: SECOND, CLOSED: 5 * SECOND}

# TCP services the FortiGate offers to its administrators, by the word allowaccess uses
SERVICES = {22: 'ssh', 23: 'telnet', 80: 'http', 443: 'https'}


def opens(packet: Ipv4) -> bool:
    """Whether PACKET may open a session: anything but a TCP segment that is not a SYN."""
    if packet.proto != PROTO_TCP or packet.frag:
        return True
    return tcp_flags(packet) & (TCP_SYN | TCP_ACK | TCP_RST) == TCP_SYN


def follow(state: int, flags: int, direction: int) -> int:
    """The state after a segment with FLAGS, in DIRECTION (0: original, 1: reply)."""
    if flags & TCP_RST:
        return CLOSED
    if flags & TCP_SYN:
        if not flags & TCP_ACK:
            return SYN_SENT
        return SYN_ANSWERED if direction == 1 and state == SYN_SENT else state
    if flags & TCP_ACK and direction == 0 and state == SYN_ANSWERED:
        return ESTABLISHED
    return state


class Track:
    """One TCP session: its state, and which sides sent their FIN."""

    def __init__(self) -> None:
        self.state = SYN_SENT
        self.finished: set[int] = set()

    def saw(self, packet: Ipv4, direction: int) -> int:
        """A segment went by; returns how long the session stays without another."""
        flags = tcp_flags(packet)
        if flags & (TCP_SYN | TCP_ACK) == TCP_SYN:
            self.finished.clear()
        self.state = follow(self.state, flags, direction)
        if flags & TCP_FIN:
            self.finished.add(direction)
        if self.finished and self.state != CLOSED:
            self.state = TIME_WAIT if len(self.finished) == 2 else HALF_CLOSED
        return LIFETIME[self.state]
