"""How each operating system's TCP behaves, where systems really differ.

Where each value comes from, and which ones are not verified yet: docs/FIDELITY.md.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..engine.scheduler import MILLISECOND, SECOND


def _seconds(*values: float) -> tuple[int, ...]:
    return tuple(int(value * SECOND) for value in values)


@dataclass(frozen=True)
class TcpProfile:
    """Durations are in microseconds."""

    syn_waits: tuple[int, ...]  # after each SYN: before the next one, then before giving up
    answer_waits: tuple[int, ...]  # the same for a SYN-ACK
    window: int  # what it offers to receive when it opens the connection
    answer_window: int  # and when it accepts one
    ports: tuple[int, int]  # where the port of a connection it opens is taken
    time_wait: int
    options: tuple[str, ...] = ()  # of its SYN after the MSS, in their order
    scale: int = 0
    remote_mss: int = 1460  # its MSS towards an address beyond a router
    dont_fragment: bool = False
    refused_waits: tuple[int, ...] = ()  # after an RST to its SYN: before it asks again
    unreachable_ends: bool = True  # an ICMP unreachable ends a connection that is opening
    least_rto: int = 200 * MILLISECOND  # the shortest wait before data is sent again
    retries: int = 15  # how many times the same data is sent again before giving up

# a service every IOS device offers that the lab does not have yet
IOS_SERVICES = {23: 'Telnet'}

IOS_TCP = TcpProfile(
    syn_waits=_seconds(2, 4, 8, 16), answer_waits=_seconds(2, 4, 8, 16),  # synwait-time: 30 s
    window=4128, answer_window=4128, ports=(11000, 65535), time_wait=60 * SECOND,
    remote_mss=536, least_rto=300 * MILLISECOND,
)
WINDOWS_TCP = TcpProfile(
    syn_waits=_seconds(3, 6, 12), answer_waits=_seconds(3, 6, 12),
    window=64240, answer_window=65535, ports=(49152, 65535), time_wait=120 * SECOND,
    options=('scale', 'sack'), scale=8, dont_fragment=True, refused_waits=_seconds(0.5, 1.5),
    unreachable_ends=False, least_rto=300 * MILLISECOND, retries=5,
)
LINUX_TCP = TcpProfile(  # Ubuntu 24.04 (kernel 6.8), measured on a real kernel
    syn_waits=_seconds(1, 1, 1, 1, 1, 2, 4, 8, 16, 32, 64),
    answer_waits=_seconds(1, 2, 4, 8, 16, 32),
    window=64240, answer_window=65160, ports=(32768, 60999), time_wait=60 * SECOND,
    options=('sack', 'stamp', 'scale'), scale=7, dont_fragment=True,
)
FORTIOS_TCP = TcpProfile(
    syn_waits=_seconds(1, 2, 4, 8, 16, 32, 64), answer_waits=_seconds(1, 2, 4, 8, 16, 32),
    window=64240, answer_window=65160, ports=(1024, 65535), time_wait=60 * SECOND,
    options=('sack', 'stamp', 'scale'), scale=7, dont_fragment=True,
)
