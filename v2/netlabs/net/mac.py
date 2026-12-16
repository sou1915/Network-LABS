"""MAC addresses."""

from __future__ import annotations

import re
from dataclasses import dataclass

_HEX = re.compile(r'[0-9a-fA-F]{12}')


@dataclass(frozen=True, order=True)
class Mac:
    """A 48-bit Ethernet address."""

    value: int

    def __post_init__(self) -> None:
        if not 0 <= self.value < 1 << 48:
            raise ValueError(f'MAC address out of range: {self.value:#x}')

    @classmethod
    def parse(cls, text: str) -> Mac:
        """Read 0001.4317.2a01, 00:01:43:17:2a:01, 00-01-43-17-2A-01 or 000143172a01."""
        digits = re.sub(r'[.:-]', '', text.strip())
        if not _HEX.fullmatch(digits):
            raise ValueError(f'not a MAC address: {text!r}')
        return cls(int(digits, 16))

    def octets(self) -> list[int]:
        return [(self.value >> shift) & 0xFF for shift in range(40, -1, -8)]

    def cisco(self) -> str:
        """0001.4317.2a01, as Cisco IOS prints it."""
        digits = f'{self.value:012x}'
        return '.'.join(digits[i:i + 4] for i in range(0, 12, 4))

    def windows(self) -> str:
        """00-01-43-17-2A-01, as Windows prints it."""
        return '-'.join(f'{octet:02X}' for octet in self.octets())

    def colon(self) -> str:
        """00:01:43:17:2a:01, as Linux prints it."""
        return ':'.join(f'{octet:02x}' for octet in self.octets())

    @property
    def is_broadcast(self) -> bool:
        return self.value == BROADCAST_VALUE

    @property
    def is_multicast(self) -> bool:
        """Group addresses (broadcast included): the low bit of the first octet is set."""
        return bool(self.value >> 40 & 1)

    def __str__(self) -> str:
        return self.colon()


BROADCAST_VALUE = (1 << 48) - 1
BROADCAST = Mac(BROADCAST_VALUE)


def ip_multicast(group) -> Mac:
    """The Ethernet address of IPv4 multicast GROUP: 01:00:5e and its low 23 bits."""
    return Mac(0x01005E000000 | int(group) & 0x7FFFFF)


class MacPool:
    """Hands out unique addresses under a vendor prefix (OUI).

    Serial numbers are spread over the prefix by a fixed odd multiplier, so the
    addresses look like real ones and are the same in every run. Each prefix starts
    at its own place: a Cisco router and a PC do not end with the same three bytes.
    """

    _SPREAD = 0x9E3779  # odd: n -> n * _SPREAD is a one-to-one map modulo 2**24
    _START = 0x5BD1E9  # odd: two prefixes never get the same start

    def __init__(self) -> None:
        self._used: set[Mac] = set()
        self._count: dict[int, int] = {}
        self._planned: list[Mac] = []

    def plan(self, macs: list[Mac]) -> None:
        """Hand out MACS first, in this order (the addresses a saved project kept)."""
        if len(set(macs)) != len(macs) or any(mac in self._used for mac in macs):
            raise ValueError('MAC address already in use')
        self._planned = list(macs)

    def reserve(self, mac: Mac) -> None:
        """Mark an address as taken (read back from a saved project)."""
        self._used.add(mac)

    def release(self, mac: Mac) -> None:
        self._used.discard(mac)

    def take(self, oui: int) -> Mac:
        if self._planned:
            mac = self._planned.pop(0)
            self._used.add(mac)
            return mac
        count = self._count.get(oui, 0)
        while True:
            if count >= 1 << 24:
                raise RuntimeError(f'no MAC address left under OUI {oui:06x}')
            count += 1
            mac = Mac(oui << 24 | (count * self._SPREAD + oui * self._START) & 0xFFFFFF)
            if mac not in self._used:
                break
        self._count[oui] = count
        self._used.add(mac)
        return mac
