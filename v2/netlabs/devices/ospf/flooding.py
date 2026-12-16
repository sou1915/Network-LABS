"""Flooding (RFC 2328, section 13): what a router does with each LSA of an LS Update it
receives, and how a new LSA goes out to the neighbours that must hear of it."""

from __future__ import annotations

from ...engine.scheduler import MILLISECOND
from ...net.ospf import EXTERNAL_LSA, MAX_SEQ, Lsa, Lsu, compare
from .config import TRANSMIT_DELAY
from .interface import BACKUP
from .neighbor import EXCHANGE, FULL


class Flooding:
    """The flooding of one OSPF process."""

    def __init__(self, process) -> None:
        self.process = process
        self._sent_back: dict = {}  # (where, key): when a newer copy went back to a sender

    def reset(self) -> None:
        self._sent_back.clear()

    def receive(self, iface, neighbor, update: Lsu) -> None:
        """An LS Update from NEIGHBOR: each of its LSAs in turn (13, steps 1 to 8)."""
        if neighbor.state < EXCHANGE:
            return
        for lsa in update.lsas:
            if not self._receive(iface, neighbor, lsa):
                return  # BadLSReq: the rest of the packet is dropped

    def _receive(self, iface, neighbor, lsa: Lsa) -> bool:
        process = self.process
        where = None if lsa.type == EXTERNAL_LSA else iface.area.id
        db = process.database(where)
        held = db.get(lsa.key)
        if lsa.is_max_age and held is None and not process.exchanging():
            iface.ack_now(neighbor, lsa)  # (4): nothing to flush here
            return True
        if held is None or compare(lsa, held) > 0:
            arrival = process.timers.arrival * MILLISECOND
            if held is not None and db.flooded(lsa.key) \
                    and process.clock.now - db.installed(lsa.key) < arrival:
                return True  # (5a) MinLSArrival: too soon after the last one, dropped
            back = self.flood(lsa, where, iface, neighbor)
            process.upkeep.install(where, lsa, flooded=True)
            if not back and (iface.state != BACKUP or neighbor.address == iface.dr):
                iface.ack_later(lsa)
            if process.is_own(lsa):
                process.upkeep.own_received()  # (5f) 13.4: originate anew, or flush
            return True
        if lsa.key in neighbor.requests:
            neighbor.restart('BadLSReq')  # (6)
            return False
        if compare(lsa, held) == 0:  # (7) a duplicate: an acknowledgement, maybe
            listed = neighbor.retransmit.get(lsa.key)
            if listed is not None and compare(listed, lsa) == 0:
                del neighbor.retransmit[lsa.key]  # implied acknowledgement
                if iface.state == BACKUP and neighbor.address == iface.dr:
                    iface.ack_later(lsa)
            else:
                iface.ack_now(neighbor, lsa)
            return True
        if held.is_max_age and held.seq == MAX_SEQ:  # (8) the database copy is newer
            return True
        self._send_back(where, iface, neighbor, held)
        return True

    def _send_back(self, where, iface, neighbor, held: Lsa) -> None:
        """Its copy is older than ours: ours goes back to it, at most once per MinLSArrival."""
        now = self.process.clock.now
        last = self._sent_back.get((where, held.key))
        if last is not None and now - last < self.process.timers.arrival * MILLISECOND:
            return
        self._sent_back[(where, held.key)] = now
        update = Lsu((held.aged(held.age + TRANSMIT_DELAY),))
        self.process.send(iface, neighbor.address, update)

    def flood(self, lsa: Lsa, where, arrival=None, sender=None) -> bool:
        """13.3: LSA to every neighbour of its flooding scope that may not hold it, each kept
        on a retransmission list until acknowledged. Returns whether the LSA goes back out of
        the interface it ARRIVAL'd on."""
        back = False
        for iface in self.process.scope(where):
            added = False
            for neighbor in list(iface.neighbors.values()):
                neighbor.retransmit.pop(lsa.key, None)  # (5c): the older copy is answered
                if neighbor.state < EXCHANGE:
                    continue
                if neighbor.state < FULL and lsa.key in neighbor.requests:
                    order = compare(lsa, neighbor.requests[lsa.key])
                    if order < 0:
                        continue
                    neighbor.satisfied(lsa)
                    if order == 0:
                        continue
                if neighbor is sender:
                    continue
                neighbor.flood_to(lsa)
                added = True
            if not added:
                continue
            if iface is arrival and sender is not None:
                if sender.address in (iface.dr, iface.bdr) or iface.state == BACKUP:
                    continue  # (3) and (4): the designated router floods here
                back = True
            iface.flood(lsa)
        return back
