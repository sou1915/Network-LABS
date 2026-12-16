"""A link-state database: the LSAs a router holds, each aging from when it was installed."""

from __future__ import annotations

from ...engine.scheduler import SECOND
from ...net.ospf import MAX_AGE, Key, Lsa


class Database:
    """The LSAs of one area (or the AS-external ones), by (type, id, advertising router)."""

    def __init__(self, clock) -> None:
        self.clock = clock
        self._held: dict[Key, tuple[Lsa, int, bool]] = {}  # the LSA, when, whether flooded in

    def __len__(self) -> int:
        return len(self._held)

    def __contains__(self, key: Key) -> bool:
        return key in self._held

    def age(self, key: Key) -> int:
        lsa, since, _ = self._held[key]
        return min(MAX_AGE, lsa.age + (self.clock.now - since) // SECOND)

    def shown_age(self, key: Key) -> int:
        """The age `show ip ospf database` prints: past MaxAge it keeps counting, as an LSA
        being flushed waits for its acknowledgements."""
        lsa, since, _ = self._held[key]
        return lsa.age + (self.clock.now - since) // SECOND

    def get(self, key: Key) -> Lsa | None:
        """The LSA held under KEY, with its age now."""
        if key not in self._held:
            return None
        return self._held[key][0].aged(self.age(key))

    def installed(self, key: Key) -> int | None:
        """When the copy held under KEY was installed (lab time)."""
        held = self._held.get(key)
        return None if held is None else held[1]

    def flooded(self, key: Key) -> bool:
        """Whether the copy held under KEY came from a neighbour, by flooding."""
        held = self._held.get(key)
        return held is not None and held[2]

    def install(self, lsa: Lsa, flooded: bool = False) -> None:
        self._held[lsa.key] = (lsa, self.clock.now, flooded)

    def remove(self, key: Key) -> None:
        self._held.pop(key, None)

    def clear(self) -> None:
        self._held.clear()

    def keys(self) -> list[Key]:
        return sorted(self._held)

    def lsas(self, kind: int | None = None) -> list[Lsa]:
        """The LSAs held (of type KIND), in key order, with their ages now."""
        return [self.get(key) for key in self.keys() if kind is None or key[0] == kind]

    def checksum_sum(self, kind: int | None = None) -> int:
        """What `show ip ospf` calls the Checksum Sum: the checksums added up."""
        return sum(lsa.checksum for lsa in self.lsas(kind))
