"""The upkeep of the link-state databases (RFC 2328, sections 12.4 and 14): the router's own
LSAs, built anew when they change and every 30 minutes, flushed when no longer wanted; every
LSA aging out at an hour, and leaving once every neighbour has acknowledged its flushing."""

from __future__ import annotations

from ...engine.scheduler import SECOND
from ...net.ospf import INITIAL_SEQ, MAX_AGE, REFRESH, Lsa
from . import origin
from .throttle import Throttle


class Upkeep:
    """What one OSPF process does to keep its databases."""

    def __init__(self, process) -> None:
        self.process = process
        self._mine: dict = {}  # (where, key): the sequence number this router last gave it
        self._throttles: dict = {}  # (where, key): the LSA throttle of each own LSA
        self._held_back: dict = {}  # (where, key): the timer of an origination held back
        self._released: set = set()  # held back, now due
        self._refresh: dict = {}  # (where, key): the 30-minute refresh of each own LSA
        self._expiry: dict = {}  # (where, key): when an LSA held reaches MaxAge
        self._aging: set = set()  # (where, key) at MaxAge: removed once acknowledged
        self._pending = None
        self._sweeping = None

    @property
    def clock(self):
        return self.process.clock

    def reset(self) -> None:
        """Forget everything (the process stops or is cleared)."""
        for timers in (self._held_back, self._refresh, self._expiry):
            for timer in timers.values():
                timer.cancel()
            timers.clear()
        for timer in (self._pending, self._sweeping):
            if timer is not None:
                timer.cancel()
        self._pending = self._sweeping = None
        self._mine.clear()
        self._throttles.clear()
        self._released.clear()
        self._aging.clear()

    def forget(self, where) -> None:
        """The area WHERE is gone, and its database with it."""
        for timers in (self._held_back, self._refresh, self._expiry):
            for slot in [slot for slot in timers if slot[0] == where]:
                timers.pop(slot).cancel()
        for slots in (self._mine, self._throttles):
            for slot in [slot for slot in slots if slot[0] == where]:
                del slots[slot]
        self._aging = {slot for slot in self._aging if slot[0] != where}

    # ---- installing what is received or originated ----

    def install(self, where, lsa: Lsa, flooded: bool = False) -> None:
        """13.2: LSA replaces what the database held (FLOODED: it came from a neighbour);
        the routes are computed again if its contents changed."""
        db = self.process.database(where)
        old = db.get(lsa.key)
        db.install(lsa, flooded)
        slot = (where, lsa.key)
        timer = self._expiry.pop(slot, None)
        if timer is not None:
            timer.cancel()
        if lsa.is_max_age:
            self._aging.add(slot)
            self.sweep()
        else:
            self._aging.discard(slot)
            delay = (MAX_AGE - lsa.age) * SECOND
            self._expiry[slot] = self.clock.call_later(delay, self._expired, where, lsa)
        if old is None or not old.same_contents(lsa):
            self.process.calculation.schedule()

    def _expired(self, where, lsa: Lsa) -> None:
        """The LSA reached MaxAge (14): it is flooded out, then removed."""
        slot = (where, lsa.key)
        self._expiry.pop(slot, None)
        held = self.process.database(where).get(lsa.key)
        if held is None or held.seq != lsa.seq or held.checksum != lsa.checksum:
            return
        self._aging.add(slot)
        self.process.flooding.flood(held, where)
        self.process.calculation.schedule()
        self.sweep()

    def sweep(self) -> None:
        if self._sweeping is None:
            self._sweeping = self.clock.call_later(0, self._sweep)

    def _sweep(self) -> None:
        """14: a MaxAge LSA leaves once on no retransmission list, while no neighbour is in
        Exchange or Loading."""
        self._sweeping = None
        if self.process.exchanging():
            return
        for slot in list(self._aging):
            where, key = slot
            db = self.process.database(where)
            lsa = db.get(key) if db is not None else None
            if lsa is None or not lsa.is_max_age:
                self._aging.discard(slot)
                continue
            if any(key in neighbor.retransmit for neighbor in self.process.neighbors(where)):
                continue
            db.remove(key)
            self._aging.discard(slot)

    # ---- the router's own LSAs ----

    def originate(self) -> None:
        """Something an own LSA describes may have changed: look again, once, soon."""
        if self._pending is None:
            self._pending = self.clock.call_later(0, self._run)

    def own_received(self) -> None:
        """13.4: a newer instance of an own LSA came in. It is originated anew, its sequence
        number one past, or flushed if no longer wanted."""
        self.originate()

    def _run(self) -> None:
        self._pending = None
        process = self.process
        if process.router_id is None:
            return
        wanted = origin.wanted(process)
        for slot, (options, body) in wanted.items():
            where, key = slot
            held = process.database(where).get(key)
            current = (held is not None and not held.is_max_age
                       and self._mine.get(slot) == held.seq
                       and held.options == options and held.body == body)
            if not current:
                self._want(slot, options, body)
        for where, db in process.databases():
            for key in db.keys():
                if (where, key) in wanted:
                    continue
                lsa = db.get(key)
                if not lsa.is_max_age and process.is_own(lsa):
                    self.flush(where, key)
        self._released.clear()

    def _want(self, slot, options: int, body) -> None:
        """A new instance of an own LSA: now, or when its throttle lets it go."""
        now = self.clock.now
        throttle = self._throttles.get(slot)
        if throttle is None:
            timers = self.process.timers
            throttle = Throttle(timers.lsa_start, timers.lsa_hold, timers.lsa_max)
            self._throttles[slot] = throttle
        if slot in self._held_back:
            return  # it goes when its timer fires, as it is then
        due = now if slot in self._released else throttle.due(now)
        if due <= now:
            throttle.ran(now)
            self._send(slot, options, body)
        else:
            self._held_back[slot] = self.clock.call_later(due - now, self._release, slot)

    def _release(self, slot) -> None:
        self._held_back.pop(slot, None)
        self._released.add(slot)
        self._run()

    def _send(self, slot, options: int, body) -> None:
        where, key = slot
        held = self.process.database(where).get(key)
        seq = INITIAL_SEQ if held is None else held.seq + 1
        lsa = Lsa(key[0], key[1], key[2], seq, body, 0, options)
        self._mine[slot] = seq
        self.process.flooding.flood(lsa, where)
        self.install(where, lsa)
        timer = self._refresh.pop(slot, None)
        if timer is not None:
            timer.cancel()
        self._refresh[slot] = self.clock.call_later(REFRESH * SECOND, self._refreshed, slot)
        self.process.note('ospf.originate', kind=key[0], id=key[1], seq=seq)

    def _refreshed(self, slot) -> None:
        """LSRefreshTime: an own LSA goes out again, unchanged but for its sequence number."""
        self._refresh.pop(slot, None)
        where, key = slot
        held = self.process.database(where).get(key)
        if held is not None and not held.is_max_age and self._mine.get(slot) == held.seq:
            self._send(slot, held.options, held.body)

    def flush(self, where, key) -> None:
        """14.1, premature aging: the LSA goes out at MaxAge, so that every router drops it."""
        slot = (where, key)
        held = self.process.database(where).get(key)
        for timers in (self._refresh, self._held_back):
            timer = timers.pop(slot, None)
            if timer is not None:
                timer.cancel()
        self._mine.pop(slot, None)
        if held is None or held.is_max_age:
            return
        lsa = held.aged(MAX_AGE)
        self.process.flooding.flood(lsa, where)
        self.install(where, lsa)
        self.process.note('ospf.flush', kind=key[0], id=key[1], seq=lsa.seq)
