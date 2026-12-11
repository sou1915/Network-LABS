"""A discrete-event clock.

Time is a whole number of microseconds, so a lab always gives the same result.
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

    def step(self) -> bool:
        """Run the next event. False when there was none."""
        when = self.next_time()
        if when is None:
            return False
        _, _, timer = heapq.heappop(self._queue)
        self.now = when
        timer.callback(*timer.args)
        return True

    def run_until(self, when: int) -> None:
        """Run every event up to WHEN, then set the clock to WHEN."""
        while True:
            upcoming = self.next_time()
            if upcoming is None or upcoming > when:
                break
            self.step()
        self.now = max(self.now, when)

    def run_while(self, busy: Callable[[], bool], limit: int) -> bool:
        """Run events while BUSY() is true, for at most LIMIT microseconds of lab time.

        Returns False if the limit was reached while still busy.
        """
        deadline = self.now + limit
        while busy():
            upcoming = self.next_time()
            if upcoming is None:
                return False
            if upcoming > deadline:
                self.now = deadline
                return False
            self.step()
        return True
