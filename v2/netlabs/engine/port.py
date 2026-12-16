"""Ethernet ports and the cables between them."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from .events import Hop

if TYPE_CHECKING:
    from ..net.mac import Mac
    from ..net.packets import Frame
    from .fabric import Fabric

PROPAGATION = 1  # microseconds: about 200 m of copper, rounded up to the clock's resolution


class Port:
    """A physical Ethernet port. Its line is up with a cable and neither end shut down."""

    def __init__(self, device, name: str, mac: Mac, speed: int) -> None:
        self.device = device
        self.name = name
        self.mac = mac
        self.speed = speed  # Mbit/s
        self.link: Link | None = None
        self._shutdown = False

    def __repr__(self) -> str:
        return f'<Port {self.device.name}:{self.name}>'

    @property
    def peer(self) -> Port | None:
        return self.link.other(self) if self.link else None

    @property
    def is_up(self) -> bool:
        peer = self.peer
        return peer is not None and not self._shutdown and not peer._shutdown

    @property
    def shutdown(self) -> bool:
        return self._shutdown

    @shutdown.setter
    def shutdown(self, value: bool) -> None:
        if value == self._shutdown:
            return
        before = self._line_states()
        self._shutdown = value
        _report(before)

    def send(self, frame: Frame) -> bool:
        """Put FRAME on the cable. False when the line is down."""
        if not self.is_up:
            return False
        self.link.carry(self, frame)
        return True

    def _line_states(self) -> list[tuple[Port, bool]]:
        ends = [self] + ([self.peer] if self.peer else [])
        return [(port, port.is_up) for port in ends]


def _report(before: list[tuple[Port, bool]]) -> None:
    """Tell each device whose port changed line state."""
    for port, was_up in before:
        if port.is_up != was_up:
            port.device.port_changed(port)


class Link:
    """A cable between two ports."""

    def __init__(self, fabric: Fabric, a: Port, b: Port) -> None:
        self.fabric = fabric
        self.a = a
        self.b = b
        self._free = {a: 0, b: 0}  # when each end's last frame is all on the wire

    def __repr__(self) -> str:
        return f'<Link {self.a!r} - {self.b!r}>'

    def other(self, port: Port) -> Port:
        return self.b if port is self.a else self.a

    @property
    def speed(self) -> int:
        return min(self.a.speed, self.b.speed)

    def carry(self, sender: Port, frame: Frame) -> None:
        """Put FRAME on the wire. One end's frames leave one after the other, so they
        arrive in the order they were sent."""
        clock = self.fabric.clock
        wire = math.ceil(frame.size * 8 / self.speed)  # bits at Mbit/s: microseconds
        start = max(clock.now, self._free[sender])
        self._free[sender] = start + wire
        hop = Hop(frame, sender, self.other(sender), start, start + wire + PROPAGATION)
        self.fabric.publish(hop)
        clock.call_later(hop.arrives - clock.now, self._arrive, hop)

    def _arrive(self, hop: Hop) -> None:
        receiver = hop.receiver
        if receiver.link is not self or not receiver.is_up:
            hop.lost = True  # the cable was pulled or the port shut down on the way
            return
        destination = self.fabric.external_ports.get(receiver, receiver.device.receive)
        destination(hop.frame, receiver)


def connect(fabric: Fabric, a: Port, b: Port) -> Link:
    if a is b or a.device is b.device:
        raise ValueError('a cable joins two different devices')
    if a.link or b.link:
        raise ValueError('a port takes one cable')
    before = [(a, False), (b, False)]
    link = Link(fabric, a, b)
    a.link = link
    b.link = link
    _report(before)
    return link


def disconnect(link: Link) -> None:
    before = [(link.a, link.a.is_up), (link.b, link.b.is_up)]
    link.a.link = None
    link.b.link = None
    _report(before)
