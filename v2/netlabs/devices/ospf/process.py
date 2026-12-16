"""One OSPF process (`router ospf PID`): its router ID, its areas and their interfaces, and
the packets it sends and receives."""

from __future__ import annotations

from ipaddress import IPv4Address

from ...net.ospf import (
    ALL_DR_ROUTERS, EXTERNAL_LSA, NETWORK_LSA, PROTO_OSPF, Ack, Dbd, Hello, Key, Lsa, Lsr, Lsu,
    Ospf,
)
from .. import routing
from . import spf
from .flooding import Flooding
from .interface import BACKUP, BROADCAST, DOWN, DR, OspfInterface
from .lsdb import Database
from .neighbor import DOWN as GONE, EXCHANGE, FULL, LOADING, STATE_NAMES, TWO_WAY
from .routes import Calculation
from .throttle import IOS, XE
from .upkeep import Upkeep


class Area:
    """The part of the process in one area: its database and its interfaces."""

    def __init__(self, process, area_id: IPv4Address) -> None:
        self.process = process
        self.id = area_id
        self.db = Database(process.clock)
        self.interfaces: dict[str, OspfInterface] = {}
        self.spf_runs = 0
        self.last_spf: int | None = None

    def __repr__(self) -> str:
        return f'<Area {self.id}>'

    @property
    def active(self) -> bool:
        """At least one interface up in it (RFC 3509)."""
        return any(iface.state != DOWN for iface in self.interfaces.values())

    def ordered(self) -> list[OspfInterface]:
        """Its interfaces as the router lists them: loopbacks first, then by address."""
        return sorted(self.interfaces.values(),
                      key=lambda iface: (not iface.ip.sink, int(iface.address.ip)))

    def interface_with(self, ip: IPv4Address) -> OspfInterface | None:
        for iface in self.interfaces.values():
            if iface.address.ip == ip and iface.state != DOWN:
                return iface
        return None


class Process:
    """`router ospf PID` running on a router."""

    def __init__(self, manager, config) -> None:
        self.manager = manager
        self.device = manager.device
        self.config = config
        self.pid = config.pid
        self.timers = XE if manager.xe else IOS
        self.router_id: IPv4Address | None = None
        self.started: int | None = None
        self.areas: dict[IPv4Address, Area] = {}
        self.interfaces: dict[str, OspfInterface] = {}
        self.externals = Database(self.clock)
        self.spf = spf.Result()
        self.flooding = Flooding(self)
        self.upkeep = Upkeep(self)
        self.calculation = Calculation(self)
        self.quiet = False  # the router is being reset: nothing to say
        self.failed = False  # it could not find a router ID, and said so
        self._duplicates: set = set()  # (interface, source) whose duplicate ID was reported

    def __repr__(self) -> str:
        return f'<Process {self.pid} {self.router_id}>'

    @property
    def clock(self):
        return self.device.fabric.clock

    @property
    def running(self) -> bool:
        return self.router_id is not None

    def note(self, code: str, /, **data) -> None:
        if not self.quiet:
            self.device.note(code, process=self.pid, **data)

    # ---- which interfaces run OSPF ----

    def sync(self) -> None:
        """Bring the areas and the interfaces in line with the configuration and the lines."""
        if self.router_id is None and not self._start():
            return
        claimed = self.manager.claimed(self.pid)
        for name, iface in list(self.interfaces.items()):
            claim = claimed.get(name)
            if claim is None or claim[0] != iface.area.id or not self._same(iface):
                self._detach(iface)
        for name, (area_id, how) in claimed.items():
            iface = self.interfaces.get(name) or self._attach(name, area_id)
            iface.how = how
            self._tune(iface)
            if iface.ip.is_up and iface.state == DOWN:
                iface.start()
            elif not iface.ip.is_up and iface.state != DOWN:
                iface.stop()
        self.originate()

    def _start(self) -> bool:
        router_id = self.manager.free_router_id(self)
        if router_id is None:
            if not self.failed:
                self.failed = True
                self.note('ospf.no-router-id')
            return False
        self.failed = False
        self.router_id = router_id
        self.started = self.clock.now
        return True

    def _same(self, iface: OspfInterface) -> bool:
        """Whether IFACE is still what its interface would make now."""
        ip = self.manager.stack.interfaces.get(iface.name)
        return (ip is iface.ip and ip.address == iface.address
                and iface.kind == self.manager.kind(iface.name)
                and iface.passive == self.config.is_passive(iface.name))

    def _attach(self, name: str, area_id: IPv4Address) -> OspfInterface:
        area = self.areas.get(area_id)
        if area is None:
            area = self.areas[area_id] = Area(self, area_id)
        ip = self.manager.stack.interfaces[name]
        iface = OspfInterface(self, area, ip, self.manager.kind(name),
                              self.config.is_passive(name), 'network')
        area.interfaces[name] = iface
        self.interfaces[name] = iface
        return iface

    def _detach(self, iface: OspfInterface) -> None:
        iface.stop()
        area = iface.area
        del area.interfaces[iface.name]
        del self.interfaces[iface.name]
        if not area.interfaces:
            del self.areas[area.id]
            self.upkeep.forget(area.id)
            self.calculation.schedule()

    def _tune(self, iface: OspfInterface) -> None:
        settings = self.manager.interface_settings(iface.name)
        iface.cost = settings.cost if settings.cost is not None else self._cost(iface.name)
        iface.priority = settings.router_priority
        iface.hello = settings.hello_interval
        iface.dead = settings.dead_interval

    def _cost(self, name: str) -> int:
        """The reference bandwidth over the interface's, at least 1; a loopback costs 1."""
        speed = self.device.speed(name)
        return 1 if speed is None else max(1, self.config.reference // speed)

    def stop(self, reason: str = 'Interface down or detached') -> None:
        """The process stops: its neighbours go down, its databases and routes are gone."""
        for iface in list(self.interfaces.values()):
            iface.stop(reason)
        self.areas.clear()
        self.interfaces.clear()
        self.externals.clear()
        self.upkeep.reset()
        self.calculation.reset()
        self.flooding.reset()
        self.spf = spf.Result()
        self.router_id = None
        self.started = None
        self._duplicates.clear()
        self.routes_changed()

    def clear(self) -> None:
        """clear ip ospf process: everything starts over, with a router ID chosen again."""
        if self.manager.xe:
            for iface in self.interfaces.values():
                for neighbor in list(iface.neighbors.values()):
                    neighbor.kill('Adjacency forced to reset')
        self.stop()

    # ---- packets ----

    def send(self, iface: OspfInterface, dst: IPv4Address, body) -> None:
        packet = Ospf(self.router_id, iface.area.id, body)
        self.manager.stack.send_on(iface.ip, dst, PROTO_OSPF, packet)

    def receive(self, packet, ip) -> None:
        iface = self.interfaces.get(ip.name)
        if iface is None or iface.state == DOWN or not iface.sends_hellos:
            return
        if packet.dst == ALL_DR_ROUTERS and iface.state not in (DR, BACKUP):
            return
        ospf = packet.payload
        if ospf.area != iface.area.id:
            self.note('ospf.wrong-area', interface=ip.name, source=packet.src, area=ospf.area,
                      mine=iface.area.id)
            return
        if iface.kind == BROADCAST and packet.src not in iface.address.network:
            return
        if ospf.router == self.router_id:
            if (ip.name, packet.src) not in self._duplicates:
                self._duplicates.add((ip.name, packet.src))
                self.note('ospf.duplicate-id', interface=ip.name, source=packet.src,
                          router=ospf.router)
            return
        body = ospf.body
        if isinstance(body, Hello):
            iface.hello_received(packet.src, ospf.router, body)
            return
        neighbor = iface.neighbors.get(packet.src)
        if neighbor is None or neighbor.router_id != ospf.router:
            return
        if isinstance(body, Dbd):
            neighbor.dbd_received(body)
        elif isinstance(body, Lsr):
            neighbor.lsr_received(body)
        elif isinstance(body, Lsu):
            self.flooding.receive(iface, neighbor, body)
        elif isinstance(body, Ack):
            neighbor.ack_received(body)
            self.upkeep.sweep()

    def neighbor_changed(self, neighbor, old: int, new: int, reason: str) -> None:
        iface = neighbor.iface
        logged = self.config.log_detail or (self.config.log_changes and new in (FULL, GONE))
        self.note('ospf.adjacency', neighbor=neighbor.router_id, address=neighbor.address,
                  interface=iface.name, old=STATE_NAMES[old], new=STATE_NAMES[new],
                  reason=reason, logged=logged)
        if iface.kind == BROADCAST and (old >= TWO_WAY) != (new >= TWO_WAY):
            iface.neighbor_change()
        if (old == FULL) != (new == FULL):
            self.originate()
        if new == GONE or old in (EXCHANGE, LOADING):
            self.upkeep.sweep()

    # ---- the databases ----

    def database(self, where) -> Database | None:
        if where is None:
            return self.externals
        area = self.areas.get(where)
        return None if area is None else area.db

    def databases(self) -> list:
        return [(area.id, area.db) for area in self.areas.values()] + [(None, self.externals)]

    def scope(self, where) -> list[OspfInterface]:
        """The interfaces an LSA of WHERE (an area, None for AS-external) floods out of."""
        if where is None:
            return list(self.interfaces.values())
        area = self.areas.get(where)
        return [] if area is None else list(area.interfaces.values())

    def neighbors(self, where=None) -> list:
        return [neighbor for iface in self.scope(where) for neighbor in iface.neighbors.values()]

    def lookup(self, area: Area, key: Key) -> Lsa | None:
        db = self.externals if key[0] == EXTERNAL_LSA else area.db
        return db.get(key)

    def summary_list(self, neighbor) -> list[Lsa]:
        """10.3: what the exchange describes. MaxAge LSAs go on the retransmission list."""
        lsas = neighbor.iface.area.db.lsas() + self.externals.lsas()
        for lsa in lsas:
            if lsa.is_max_age:
                neighbor.flood_to(lsa)
        return [lsa for lsa in lsas if not lsa.is_max_age]

    def is_own(self, lsa: Lsa) -> bool:
        """13.4: its advertising router is this one, or it is a network-LSA for one of this
        router's addresses."""
        if lsa.router == self.router_id:
            return True
        return lsa.type == NETWORK_LSA and any(
            iface.address.ip == lsa.id for iface in self.interfaces.values())

    def exchanging(self) -> bool:
        return any(neighbor.state in (EXCHANGE, LOADING) for neighbor in self.neighbors())

    def originate(self) -> None:
        if self.router_id is not None:
            self.upkeep.originate()

    # ---- what the router is ----

    def is_abr(self) -> bool:
        """RFC 3509: attached to more than one area, the backbone one of them."""
        active = [area for area in self.areas.values() if area.active]
        return len(active) > 1 and any(area.id == spf.BACKBONE for area in active)

    def is_asbr(self) -> bool:
        return self.config.default_route is not None

    def has_default(self) -> bool:
        """Whether the routing table has a default route that OSPF did not put there."""
        routes = self.manager.stack.table.exact(routing.DEFAULT_NETWORK)
        return any(route.source != routing.OSPF for route in routes)

    def routes_changed(self) -> None:
        self.manager.routes_changed()
