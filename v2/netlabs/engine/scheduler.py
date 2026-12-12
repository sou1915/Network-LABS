"""A discrete-event clock.

Time is a whole number of microseconds, so a lab always gives the same result, except where
it reaches the real Internet: then the clock waits, in real time, for the answers that may
still come before its next event (see `outside`).
"""

from __future__ import annotations

import heapq
import itertools
from typing import Any, Callable

SECOND = 1_000_000
MILLISECOND = 1_000


class Timer:
    """A scheduled call; `cancel()` stops it from running."""

    __slots__ = ('when', 'callback', 'args', 'cancelled')

    def __init__(self, when: int, callback: Callable[..., Any], args: tuple) -> None:
        self.when = when
        self.callback = callback
        self.args = args
        self.cancelled = False

    def cancel(self) -> None:
        self.cancelled = True


class Scheduler:
    """Runs callbacks in time order. Callbacks may schedule more callbacks."""

    def __init__(self) -> None:
        self.now = 0
        self._queue: list[tuple[int, int, Timer]] = []
        self._order = itertools.count()
        # what answers from outside the lab (an Internet node): before the clock moves on,
        # each one's settle(until) puts on the clock what came back before UNTIL
        self.outside: list = []

    def call_later(self, delay: int, callback: Callable[..., Any], *args: Any) -> Timer:
        if delay < 0:
            raise ValueError('a delay cannot be negative')
        timer = Timer(self.now + delay, callback, args)
        heapq.heappush(self._queue, (timer.when, next(self._order), timer))
        return timer

    def next_time(self) -> int | None:
        """When the next live event runs, or None when nothing is scheduled."""
        while self._queue and self._queue[0][2].cancelled:
            heapq.heappop(self._queue)
        return self._queue[0][0] if self._queue else None

    def due(self, limit: int | None = None) -> int | None:
        """When the next event runs, once the outside world has put on the clock what it
        answered before then (or before LIMIT, when that comes first)."""
        if self.outside:
            bound = self._bound(limit)
            for source in list(self.outside):
                source.settle(bound)
        return self.next_time()

    def waiting(self, limit: int | None = None) -> bool:
        """Whether the outside world may still answer before the next event (or LIMIT), so
        that the clock would wait for it. It puts on the clock what already came back, and
        does not wait."""
        bound = self._bound(limit)
        return any([source.settle(bound, wait=False) for source in list(self.outside)])

    def _bound(self, limit: int | None) -> int | None:
        upcoming = self.next_time()
        if upcoming is None or (limit is not None and limit < upcoming):
            return limit
        return upcoming

    def _run_next(self) -> None:
        when, _, timer = heapq.heappop(self._queue)
        self.now = when
        timer.callback(*timer.args)

    def step(self) -> bool:
        """Run the next event. False when there was none."""
        if self.due() is None:
            return False
        self._run_next()
        return True

    def run_until(self, when: int) -> None:
        """Run every event up to WHEN, then set the clock to WHEN."""
        while True:
            upcoming = self.due(when)
            if upcoming is None or upcoming > when:
                break
            self._run_next()
        self.now = max(self.now, when)

    def run_while(self, busy: Callable[[], bool], limit: int) -> bool:
        """Run events while BUSY() is true, for at most LIMIT microseconds of lab time.

        Returns False if the limit was reached while still busy.
        """
        deadline = self.now + limit
        while busy():
            upcoming = self.due(deadline)
            if upcoming is None:
                return False
            if upcoming > deadline:
                self.now = deadline
                return False
            self._run_next()
        return True
