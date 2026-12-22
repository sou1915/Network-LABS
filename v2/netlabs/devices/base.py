"""What every device has: a name, a model, ports, and a way to report its decisions."""

from __future__ import annotations

from ..engine.port import Port
from ..net.mac import Mac, MacPool
from .catalogue import Model
from .tcp import TcpStack


class Device:
    """A device in a lab. Subclasses decide what to do with each frame a port receives."""

    kind = 'device'
    tcp: TcpStack  # each device makes its own, on its IPv4 stack

    def __init__(self, fabric, name: str, model: Model, macs: MacPool) -> None:
        self.fabric = fabric
        self.name = name
        self.model = model
        self.hostname = model.hostname
        self.ports: dict[str, Port] = {}
        for port_name, speed in model.ports:
            self.ports[port_name] = Port(self, port_name, macs.take(model.oui), speed)

    def __repr__(self) -> str:
        return f'<{type(self).__name__} {self.name}>'

    @property
    def clock(self):
        return self.fabric.clock

    def macs(self) -> list[Mac]:
        """Its MAC addresses, in the order it took them: one per port."""
        return [port.mac for port in self.ports.values()]

    def note(self, code: str, /, **data) -> None:
        self.fabric.note(self, code, **data)

    def receive(self, frame, port: Port) -> None:
        raise NotImplementedError

    def retire(self) -> None:
        """The device leaves the lab: its timers stop."""
        self.tcp.reset()

    def port_changed(self, port: Port) -> None:
        """A port's line went up or down."""
        self.note('port.up' if port.is_up else 'port.down', port=port.name, admin=port.shutdown)
