"""How often a router runs SPF and builds an LSA anew: the throttle timers of each release.

`show ip ospf` prints them: IOS 15 waits 5 s before an SPF run and keeps 10 s between two;
IOS XE waits 50 ms, then 200 ms, doubling up to 5 s.
"""

from __future__ import annotations

from dataclasses import dataclass

from ...engine.scheduler import MILLISECOND


@dataclass(frozen=True)
class Timers:
    """Milliseconds, as `show ip ospf` prints them."""

    spf_start: int
    spf_hold: int
    spf_max: int
    lsa_start: int
    lsa_hold: int
    lsa_max: int
    arrival: int  # Minimum LSA arrival: a newer copy that comes sooner is dropped
    lsa_throttle: bool  # XE throttles LSAs; IOS 15 keeps a minimum LSA interval of 5 s


IOS = Timers(5000, 10000, 10000, 0, 5000, 5000, 1000, False)
XE = Timers(50, 200, 5000, 50, 200, 5000, 100, True)


class Throttle:
    """When the next run may happen: START after the first event, then at least WAIT after
    the last run, WAIT doubling up to MAXIMUM while events keep coming."""

    def __init__(self, start: int, hold: int, maximum: int) -> None:
        self.start = start * MILLISECOND
        self.hold = hold * MILLISECOND
        self.maximum = maximum * MILLISECOND
        self.wait = self.hold
        self.last: int | None = None

    def due(self, now: int) -> int:
        """When a run asked for at NOW happens."""
        if self.last is None or now - self.last >= 2 * self.maximum:
            self.wait = self.hold
            return now + self.start
        return max(now + self.start, self.last + self.wait)

    def ran(self, now: int) -> None:
        if self.last is not None and now - self.last < 2 * self.maximum:
            self.wait = min(2 * self.wait, self.maximum)
        self.last = now
