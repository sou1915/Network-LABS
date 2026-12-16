"""An interface running OSPF (RFC 2328, section 9): its Hellos, its neighbours and, on a
broadcast network, the election of the designated router (9.4)."""

from __future__ import annotations

from ipaddress import IPv4Address

from ...engine.scheduler import SECOND
from ...net.mac import ip_multicast
from ...net.ospf import ALL_DR_ROUTERS, ALL_SPF_ROUTERS, NO_ROUTER, Ack, Hello, Lsa, Lsu
from .config import RETRANSMIT, TRANSMIT_DELAY
from .neighbor import TWO_WAY, Neighbor

DOWN, LOOPBACK, WAITING, POINT_TO_POINT, DROTHER, BACKUP, DR = range(7)
STATE_NAMES = ('DOWN', 'LOOPBACK', 'WAITING', 'POINT_TO_POINT', 'DROTHER', 'BDR', 'DR')
BRIEF_NAMES = ('DOWN', 'LOOP', 'WAIT', 'P2P', 'DROTH', 'BDR', 'DR')  # interface brief
BROADCAST, P2P, LOOPBACK_TYPE = 'BROADCAST', 'POINT_TO_POINT', 'LOOPBACK'  # network types
ACK_DELAY = SECOND  # delayed acknowledgements leave about a second later
SPF_GROUP = ip_multicast(ALL_SPF_ROUTERS)
DR_GROUP = ip_multicast(ALL_DR_ROUTERS)


class OspfInterface:
    """One IP interface in one area of one OSPF process."""

    def __init__(self, process, area, ip, kind: str, passive: bool, how: str) -> None:
        self.process = process
        self.area = area
        self.ip = ip  # the stack's Interface
        self.kind = kind
        self.passive = passive
        self.how = how  # 'interface' (ip ospf N area X) or 'network' (a network statement)
        self.address = ip.address  # what it had when it joined
        self.cost = 1
        self.priority = 1
        self.hello = 10
        self.dead = 40
        self.state = DOWN
        self.dr = NO_ROUTER  # interface addresses, as Hellos carry them
        self.bdr = NO_ROUTER
        self.neighbors: dict[IPv4Address, Neighbor] = {}
        self.since: int | None = None  # when it came up
        self._hello_timer = None
        self._wait_timer = None
        self._ack_timer = None
        self._flood_timer = None
        self._acks: list[Lsa] = []
        self._flooding: dict = {}  # LSAs to send in the next LS Update, by key

    def __repr__(self) -> str:
        return f'<OspfInterface {self.name} {STATE_NAMES[self.state]}>'

    @property
    def name(self) -> str:
        return self.ip.name

    @property
    def clock(self):
        return self.process.clock

    @property
    def state_name(self) -> str:
        return STATE_NAMES[self.state]

    @property
    def sends_hellos(self) -> bool:
        return not self.passive and not self.ip.sink

    def hello_due(self) -> int | None:
        """Microseconds until the next Hello, None when it sends none."""
        timer = self._hello_timer
        return None if timer is None else max(0, timer.when - self.clock.now)

    # ---- up and down ----

    def start(self) -> None:
        if self.state != DOWN:
            return
        self.since = self.clock.now
        if self.ip.sink:
            self.state = LOOPBACK if self.kind == LOOPBACK_TYPE else POINT_TO_POINT
        elif self.kind == P2P:
            self.state = POINT_TO_POINT
        elif self.priority == 0:
            self.state = DROTHER
        else:
            self.state = WAITING
            self._wait_timer = self.clock.call_later(self.dead * SECOND, self.wait_over)
        if self.sends_hellos:
            self.ip.groups.add(SPF_GROUP)
            self._hello_timer = self.clock.call_later(0, self._hello_tick)
        self.process.originate()

    def stop(self, reason: str = 'Interface down or detached') -> None:
        """The interface left OSPF: its neighbours go down with it."""
        if self.state == DOWN:
            return
        self.state = DOWN  # first: no election while the neighbours go
        for name in ('_hello_timer', '_wait_timer', '_ack_timer', '_flood_timer'):
            timer = getattr(self, name)
            if timer is not None:
                timer.cancel()
            setattr(self, name, None)
        self.ip.groups.discard(SPF_GROUP)
        self.ip.groups.discard(DR_GROUP)
        for neighbor in list(self.neighbors.values()):
            neighbor.kill(reason)
        self.dr = self.bdr = NO_ROUTER
        self._acks.clear()
        self._flooding.clear()
        self.since = None
        self.process.originate()

    # ---- Hellos ----

    def _hello_tick(self) -> None:
        self._hello_timer = None
        if self.state == DOWN:
            return
        self.send_hello(ALL_SPF_ROUTERS)
        self._hello_timer = self.clock.call_later(self.hello * SECOND, self._hello_tick)

    def send_hello(self, dst: IPv4Address) -> None:
        heard = tuple(sorted(neighbor.router_id for neighbor in self.neighbors.values()))
        hello = Hello(self.address.netmask, self.hello, self.priority, self.dead, self.dr,
                      self.bdr, heard)
        self.process.send(self, dst, hello)

    def hello_received(self, src: IPv4Address, router_id: IPv4Address, hello: Hello) -> None:
        mismatch = self._mismatch(hello)
        if mismatch is not None:
            what, theirs, mine = mismatch
            self.process.note('ospf.mismatch', interface=self.name, router=router_id,
                              source=src, what=what, theirs=theirs, mine=mine)
            return
        neighbor = self.neighbors.get(src)
        if neighbor is None:
            neighbor = Neighbor(self, router_id, src)
            self.neighbors[src] = neighbor
            self.clock.call_later(0, self._greet, src)
        old = (neighbor.priority, neighbor.dr == src, neighbor.bdr == src)
        neighbor.router_id = router_id
        neighbor.priority, neighbor.dr, neighbor.bdr = hello.priority, hello.dr, hello.bdr
        neighbor.hello_received()
        if self.process.router_id not in hello.neighbors:
            neighbor.one_way_received()
            return
        neighbor.two_way_received()
        if self.kind != BROADCAST or neighbor not in self.neighbors.values():
            return
        declares_dr, declares_bdr = hello.dr == src, hello.bdr == src
        if self.state == WAITING and (declares_bdr or (declares_dr and hello.bdr == NO_ROUTER)):
            self.wait_over()  # BackupSeen
        elif old != (hello.priority, declares_dr, declares_bdr):
            self.neighbor_change()

    def _greet(self, src: IPv4Address) -> None:
        """A new neighbour gets a Hello at once, sent to it alone."""
        if src in self.neighbors and self.sends_hellos and self.state != DOWN:
            self.send_hello(src)

    def _mismatch(self, hello: Hello):
        """What makes HELLO unacceptable (RFC 2328, 10.5): (what, theirs, mine), or None."""
        if self.kind == BROADCAST and hello.mask != self.address.netmask:
            return 'mask', hello.mask, self.address.netmask
        if hello.hello != self.hello:
            return 'hello', hello.hello, self.hello
        if hello.dead != self.dead:
            return 'dead', hello.dead, self.dead
        return None

    # ---- the designated router ----

    def wait_over(self) -> None:
        """The wait timer fired, or a backup designated router was seen: elect."""
        if self._wait_timer is not None:
            self._wait_timer.cancel()
            self._wait_timer = None
        if self.state == WAITING:
            self.elect()

    def neighbor_change(self) -> None:
        if self.state in (DROTHER, BACKUP, DR):
            self.elect()

    def elect(self) -> None:
        """RFC 2328, 9.4: the backup first, then the designated router; once more when this
        router gains or loses either role."""
        mine = self.address.ip
        before = (self.dr, self.bdr)
        dr, bdr = self._choose(self.dr, self.bdr)
        if (dr == mine, bdr == mine) != (before[0] == mine, before[1] == mine):
            dr, bdr = self._choose(dr, bdr)
        self.dr, self.bdr = dr, bdr
        self.state = DR if dr == mine else BACKUP if bdr == mine else DROTHER
        if self.state in (DR, BACKUP):
            self.ip.groups.add(DR_GROUP)
        else:
            self.ip.groups.discard(DR_GROUP)
        if (dr, bdr) != before:
            self.process.note('ospf.dr', interface=self.name, dr=self.router_of(dr),
                              bdr=self.router_of(bdr))
            for neighbor in list(self.neighbors.values()):
                if neighbor.state >= TWO_WAY:
                    neighbor.adjacency_ok()
        self.process.originate()

    def _choose(self, my_dr: IPv4Address, my_bdr: IPv4Address):
        """(DR, BDR) among the eligible routers, this one declaring MY_DR and MY_BDR."""
        rows = []
        if self.priority > 0:
            rows.append((self.priority, self.process.router_id, self.address.ip, my_dr, my_bdr))
        for neighbor in self.neighbors.values():
            if neighbor.state >= TWO_WAY and neighbor.priority > 0:
                rows.append((neighbor.priority, neighbor.router_id, neighbor.address,
                             neighbor.dr, neighbor.bdr))
        not_dr = [row for row in rows if row[3] != row[2]]
        backups = [row for row in not_dr if row[4] == row[2]] or not_dr
        bdr = max(backups, key=lambda row: (row[0], row[1]))[2] if backups else NO_ROUTER
        declared = [row for row in rows if row[3] == row[2]]
        dr = max(declared, key=lambda row: (row[0], row[1]))[2] if declared else bdr
        return dr, bdr

    def router_of(self, address: IPv4Address) -> IPv4Address:
        """The router ID behind an interface address on this network (0.0.0.0: none)."""
        if address == self.address.ip:
            return self.process.router_id
        neighbor = self.neighbors.get(address)
        return neighbor.router_id if neighbor is not None else NO_ROUTER

    def wants_adjacency(self, neighbor: Neighbor) -> bool:
        """RFC 2328, 10.4: on a broadcast network, only with and between DR and BDR."""
        if self.kind != BROADCAST:
            return True
        return self.state in (DR, BACKUP) or neighbor.address in (self.dr, self.bdr)

    # ---- flooding out of this interface ----

    def flood(self, lsa: Lsa) -> None:
        """LSA goes out to every neighbour here, in one LS Update with the others flooded at
        the same moment."""
        self._flooding[lsa.key] = lsa
        if self._flood_timer is None:
            self._flood_timer = self.clock.call_later(0, self._send_flood)

    def _send_flood(self) -> None:
        """To AllSPFRouters from the DR, the BDR or on a point-to-point network, to
        AllDRouters otherwise."""
        self._flood_timer = None
        lsas = list(self._flooding.values())
        self._flooding.clear()
        if not lsas or self.state == DOWN:
            return
        update = Lsu(tuple(lsa.aged(lsa.age + TRANSMIT_DELAY) for lsa in lsas))
        self.process.send(self, self._multicast(), update)

    def _multicast(self) -> IPv4Address:
        return ALL_SPF_ROUTERS if self.state in (DR, BACKUP, POINT_TO_POINT) else ALL_DR_ROUTERS

    def ack_later(self, lsa: Lsa) -> None:
        """A delayed acknowledgement: gathered, then sent to everyone about a second later."""
        self._acks.append(lsa)
        if self._ack_timer is None:
            self._ack_timer = self.clock.call_later(ACK_DELAY, self._send_acks)

    def _send_acks(self) -> None:
        self._ack_timer = None
        acks, self._acks = self._acks, []
        if not acks or self.state == DOWN:
            return
        self.process.send(self, self._multicast(), Ack(tuple(acks)))

    def ack_now(self, neighbor: Neighbor, lsa: Lsa) -> None:
        """A direct acknowledgement, to the neighbour alone."""
        self.process.send(self, neighbor.address, Ack((lsa,)))

    @property
    def retransmit_interval(self) -> int:
        return RETRANSMIT
