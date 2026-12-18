"""A lab: its devices, the cables between them, and its clock."""

from __future__ import annotations

from typing import Callable

from .devices.catalogue import MODELS, Model
from .devices.fortigate import FortiGate
from .devices.host import Host
from .devices.internet import Internet
from .devices.linux import LinuxHost
from .devices.router import Router
from .devices.switch import Switch
from .engine.events import Hop
from .engine.fabric import Fabric
from .engine.port import Link, Port, connect, disconnect
from .engine.scheduler import SECOND
from .net.mac import MacPool

KINDS = {'router': Router, 'firewall': FortiGate, 'switch': Switch, 'pc': Host,
         'internet': Internet}
SYSTEMS = {'linux': LinuxHost}  # where a system needs a device of its own


class LabError(ValueError):
    """A change the lab refuses; `code` says which (the interface words it)."""

    def __init__(self, code: str, **data) -> None:
        super().__init__(code)
        self.code = code
        self.data = data


class Lab:
    """Devices, cables and one clock. Each device keeps its own position on the canvas."""

    def __init__(self) -> None:
        self.fabric = Fabric()
        self.macs = MacPool()
        self.devices: dict[str, object] = {}
        self.links: list[Link] = []
        self.positions: dict[str, tuple[int, int]] = {}

    @property
    def clock(self):
        return self.fabric.clock

    # ---- devices ----

    def add(self, model_id: str, name: str | None = None, position=(0, 0), macs=None):
        """A new device. MACS: the MAC addresses it must take (a saved project's), else new
        ones."""
        model = MODELS.get(model_id)
        if model is None:
            raise LabError('unknown-model', model=model_id)
        name = name or self.free_name(model)
        if name in self.devices:
            raise LabError('name-taken', name=name)
        if macs is not None:
            try:
                self.macs.plan(macs)
            except ValueError:
                raise LabError('mac-taken', name=name) from None
        kind = SYSTEMS.get(model.system) or KINDS[model.kind]
        device = kind(self.fabric, name, model, self.macs)
        if macs is not None:
            self.macs.plan([])
            if device.macs() != list(macs):
                for mac in device.macs():
                    self.macs.release(mac)
                raise LabError('mac-count', name=name, count=len(device.macs()))
        self.devices[name] = device
        self.positions[name] = position
        return device

    def free_name(self, model: Model) -> str:
        number = 1
        while f'{model.prefix}{number}' in self.devices:
            number += 1
        return f'{model.prefix}{number}'

    def remove(self, name: str) -> None:
        device = self.devices[name]
        for port in device.ports.values():
            if port.link is not None:
                self.unplug(port.link)
        if hasattr(device, 'retire'):
            device.retire()
        del self.devices[name]
        del self.positions[name]

    def rename(self, old: str, new: str) -> None:
        new = new.strip()
        if not new:
            raise LabError('name-empty')
        if new != old and new in self.devices:
            raise LabError('name-taken', name=new)
        self.devices[old].name = new
        rename_key(self.devices, old, new)
        rename_key(self.positions, old, new)

    # ---- cables ----

    def plug(self, a: Port, b: Port) -> Link:
        if a.device is b.device:
            raise LabError('same-device')
        for port in (a, b):
            if port.link is not None:
                raise LabError('port-taken', device=port.device.name, port=port.name)
        link = connect(self.fabric, a, b)
        self.links.append(link)
        return link

    def unplug(self, link: Link) -> None:
        disconnect(link)
        self.links.remove(link)

    def port(self, device: str, port: str) -> Port:
        return self.devices[device].ports[port]

    # ---- time ----

    def run(self, seconds: float) -> None:
        """Let SECONDS of lab time pass."""
        self.clock.run_until(self.clock.now + round(seconds * SECOND))

    def run_while(self, busy: Callable[[], bool], seconds: float = 600) -> bool:
        return self.clock.run_while(busy, round(seconds * SECOND))

    def step_frames(self, horizon: float = 120, wait: bool = True) -> bool | None:
        """Simulation mode's step: run the lab until a frame goes on a cable, then the other
        events due at that same instant. False when nothing happened within HORIZON
        seconds. With WAIT False, it stops where the real Internet may still answer first,
        and says None when nothing happened before that."""
        heard: list = []
        self.fabric.listeners.append(heard.append)
        try:
            deadline = self.clock.now + round(horizon * SECOND)
            while True:
                if not wait and self.clock.waiting(deadline):
                    return True if heard else None
                upcoming = self.clock.due(deadline)
                if upcoming is None or upcoming > deadline:
                    return bool(heard)
                sent = any(isinstance(event, Hop) for event in heard)
                if sent and upcoming > self.clock.now:
                    return True
                self.clock.step()
        finally:
            self.fabric.listeners.remove(heard.append)


def rename_key(mapping: dict, old, new) -> None:
    """Give OLD's value the key NEW, in its place: the order of a dict is kept (in the
    project file, on the diagram)."""
    items = [(new if key == old else key, value) for key, value in mapping.items()]
    mapping.clear()
    mapping.update(items)
