"""The ARP table: which MAC address answers for which IPv4 address."""

from __future__ import annotations

from dataclasses import dataclass, field
from ipaddress import IPv4Address
from typing import Any

from ..net.mac import Mac


@dataclass
class ArpEntry:
    """A resolved neighbour, or one being resolved (`mac` None)."""

    ip: IPv4Address
    interface: str
    mac: Mac | None = None
    learned: int = 0  # lab time (microseconds) of the last update
    tries: int = 0
    timer: Any = None
    waiting: list = field(default_factory=list)  # packets queued until the reply comes


class ArpTable:
    """Neighbours by IPv4 address."""

    def __init__(self) -> None:
        self._entries: dict[IPv4Address, ArpEntry] = {}

    def __iter__(self):
        return iter(sorted(self._entries.values(), key=lambda entry: entry.ip))

    def get(self, ip: IPv4Address) -> ArpEntry | None:
        return self._entries.get(ip)

    def resolved(self, ip: IPv4Address) -> Mac | None:
        entry = self._entries.get(ip)
        return entry.mac if entry else None

    def learn(self, ip: IPv4Address, mac: Mac, interface: str, now: int) -> ArpEntry:
        entry = self._entries.get(ip)
        if entry is None:
            entry = self._entries[ip] = ArpEntry(ip, interface)
        entry.mac = mac
        entry.interface = interface
        entry.learned = now
        entry.tries = 0
        if entry.timer is not None:
            entry.timer.cancel()
            entry.timer = None
        return entry

    def pending(self, ip: IPv4Address, interface: str) -> ArpEntry:
        entry = self._entries.get(ip)
        if entry is None:
            entry = self._entries[ip] = ArpEntry(ip, interface)
        return entry

    def forget(self, ip: IPv4Address) -> None:
        entry = self._entries.pop(ip, None)
        if entry is not None and entry.timer is not None:
            entry.timer.cancel()

    def forget_interface(self, interface: str) -> None:
        for entry in [e for e in self._entries.values() if e.interface == interface]:
            self.forget(entry.ip)

    def clear(self) -> None:
        for ip in list(self._entries):
            self.forget(ip)
