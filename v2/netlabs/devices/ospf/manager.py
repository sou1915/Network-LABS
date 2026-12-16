"""OSPF on a router: its `router ospf` processes, the `ip ospf` settings of its interfaces,
and the routes the processes give its routing table."""

from __future__ import annotations

from ipaddress import IPv4Address

from ...net.ospf import PROTO_OSPF
from .config import InterfaceConfig, ProcessConfig
from .interface import BROADCAST, LOOPBACK_TYPE, P2P
from .process import Process

POINT_TO_POINT_TEXT = 'point-to-point'  # ip ospf network point-to-point


class OspfManager:
    """The OSPF processes of one router."""

    def __init__(self, router) -> None:
        self.device = router
        self.stack = router.stack
        self.xe = router.model.xe
        self.settings: dict[int, ProcessConfig] = {}  # router ospf PID
        self.processes: dict[int, Process] = {}
        self.interfaces: dict[str, InterfaceConfig] = {}  # ip ospf ..., by interface name
        self._pending = None
        self.stack.protocols[PROTO_OSPF] = self._receive
        self.stack.watchers.append(self.changed)

    @property
    def clock(self):
        return self.device.fabric.clock

    # ---- configuration ----

    def add(self, pid: int) -> ProcessConfig:
        """router ospf PID: the process exists from now on (it starts once it has an ID)."""
        if pid not in self.settings:
            self.settings[pid] = ProcessConfig(pid)
            self.processes[pid] = Process(self, self.settings[pid])
            self.changed()
        return self.settings[pid]

    def remove(self, pid: int) -> None:
        """no router ospf PID: the process stops, and `ip ospf PID area` goes with it."""
        process = self.processes.pop(pid, None)
        self.settings.pop(pid, None)
        if process is not None:
            process.stop()
        for name, settings in list(self.interfaces.items()):
            if settings.process == pid:
                settings.process = settings.area = None
            if settings.empty:
                del self.interfaces[name]
        self.routes_changed()
        self.changed()  # another process may take its interfaces

    def interface_settings(self, name: str) -> InterfaceConfig:
        """What `ip ospf` set on interface NAME (defaults when nothing was)."""
        return self.interfaces.get(name) or InterfaceConfig()

    def configure(self, name: str) -> InterfaceConfig:
        """The `ip ospf` settings of NAME, to change: call changed() after."""
        return self.interfaces.setdefault(name, InterfaceConfig())

    def forget_interface(self, name: str) -> None:
        """The interface is gone (a subinterface or loopback removed)."""
        self.interfaces.pop(name, None)
        self.changed()

    def reset(self) -> None:
        """The router reloads or leaves the lab: OSPF stops, saying nothing."""
        for process in self.processes.values():
            process.quiet = True
            process.stop()
        self.processes.clear()
        self.settings.clear()
        self.interfaces.clear()
        if self._pending is not None:
            self._pending.cancel()
            self._pending = None
        self.stack.learned = []

    def clear(self, pid: int | None = None) -> None:
        """clear ip ospf [PID] process."""
        for number, process in sorted(self.processes.items()):
            if pid is None or number == pid:
                process.clear()
        self.changed()

    # ---- running ----

    def changed(self) -> None:
        """The configuration or an interface changed: the processes catch up, once, soon."""
        if self._pending is None and self.processes:
            self._pending = self.clock.call_later(0, self.sync)

    def sync(self) -> None:
        self._pending = None
        for pid in sorted(self.processes):
            self.processes[pid].sync()

    def kind(self, name: str) -> str:
        """The OSPF network type of interface NAME."""
        if self.interface_settings(name).network == POINT_TO_POINT_TEXT:
            return P2P
        return LOOPBACK_TYPE if self.stack.interfaces[name].sink else BROADCAST

    def claims(self, name: str):
        """(process, area, how) for the interface NAME, or None: `ip ospf PID area AREA` on it
        first, else the most specific network statement of the lowest process."""
        ip = self.stack.interfaces.get(name)
        if ip is None or ip.address is None:
            return None
        settings = self.interfaces.get(name)
        if settings is not None and settings.process in self.settings:
            return settings.process, settings.area, 'interface'
        for pid in sorted(self.settings):
            network = self.settings[pid].network_for(ip.address.ip)
            if network is not None:
                return pid, network.area, 'network'
        return None

    def claimed(self, pid: int) -> dict:
        """{interface name: (area, how)} of process PID."""
        found = {}
        for name in self.stack.interfaces:
            claim = self.claims(name)
            if claim is not None and claim[0] == pid:
                found[name] = claim[1:]
        return found

    def free_router_id(self, process: Process) -> IPv4Address | None:
        """The configured router ID; else the highest address of an up loopback; else of
        another up interface. None if there is none another process does not hold."""
        taken = {other.router_id for other in self.processes.values()
                 if other is not process and other.router_id is not None}
        if process.config.router_id is not None:
            return None if process.config.router_id in taken else process.config.router_id
        up = [ip for ip in self.stack.interfaces.values() if ip.address is not None and ip.is_up]
        for group in ([ip for ip in up if ip.sink], [ip for ip in up if not ip.sink]):
            addresses = [ip.address.ip for ip in group if ip.address.ip not in taken]
            if addresses:
                return max(addresses)
        return None

    def router_ids(self) -> dict[int, IPv4Address]:
        return {pid: process.router_id for pid, process in self.processes.items()
                if process.router_id is not None}

    def _receive(self, packet, ip) -> None:
        for process in self.processes.values():
            if ip.name in process.interfaces:
                process.receive(packet, ip)
                return

    def routes_changed(self) -> None:
        """The routes of the processes go to the routing table: for one network, those of the
        lowest process."""
        routes = []
        taken = set()
        for pid in sorted(self.processes):
            mine = [route for route in self.processes[pid].calculation.routes
                    if route.network not in taken]
            routes += mine
            taken |= {route.network for route in mine}
        if routes != self.stack.learned or _details(routes) != _details(self.stack.learned):
            self.stack.learned = routes
            self.stack.changed()


def _details(routes) -> list:
    return [route.detail for route in routes]
