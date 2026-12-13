"""What every device and cable of a lab shares: the clock and the listeners."""

from __future__ import annotations

from typing import Any, Callable

from .events import Hop, Note
from .scheduler import Scheduler

Listener = Callable[[Any], None]


class Fabric:
    """The lab's clock, and the listeners told of each frame and each device decision."""

    def __init__(self) -> None:
        self.clock = Scheduler()
        self.external_ports: dict = {}  # optional Ethernet endpoints, local to this lab
        self.listeners: list[Listener] = []

    def publish(self, event: Hop | Note) -> None:
        for listener in list(self.listeners):
            listener(event)

    def note(self, device: Any, code: str, /, **data: Any) -> None:
        self.publish(Note(self.clock.now, device, code, data))
