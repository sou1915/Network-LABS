"""Interface names as IOS reads and prints them."""

from __future__ import annotations

import re

TYPE_HELP = {
    'FastEthernet': 'FastEthernet IEEE 802.3',
    'GigabitEthernet': 'GigabitEthernet IEEE 802.3z',
    'Vlan': 'Catalyst Vlans',
}
SHORT = {'FastEthernet': 'Fa', 'GigabitEthernet': 'Gi', 'Vlan': 'Vl'}
_PORT = re.compile(r'([A-Za-z]+)(\d+/\d+)')


class IosNames:
    """A device's interface names: what `interface ?` lists, and what each typed name means."""

    def __init__(self, device) -> None:
        self.device = device

    def kinds(self) -> list[str]:
        found = []
        for name in self.device.ports:
            kind = _PORT.fullmatch(name)[1]
            if kind not in found:
                found.append(kind)
        if self.device.kind == 'switch':
            found.append('Vlan')
        return found

    def types(self) -> list[tuple[str, str]]:
        return [(kind, TYPE_HELP[kind]) for kind in self.kinds()]

    def numbers(self, kind: str) -> tuple[str, str]:
        if kind == 'Vlan':
            return '<1-4094>', 'Vlan interface number'
        return '<0-0>', f'{kind} interface number'

    def resolve(self, kind: str, number: str) -> str | None:
        """The full name, for a port the device has, a router subinterface or a switch VLAN
        interface; None otherwise."""
        if kind == 'Vlan':
            if number.isdigit() and 1 <= int(number) <= 4094:
                return f'Vlan{int(number)}'
            return None
        port, dot, sub = number.partition('.')
        name = f'{kind}{port}'
        if name not in self.device.ports:
            return None
        if not dot:
            return name
        if self.device.kind != 'router' or not sub.isdigit() or not 1 <= int(sub) <= 4294967295:
            return None
        return f'{name}.{int(sub)}'


def short(name: str) -> str:
    """Gi0/0, Fa0/1, Vl10: the short form IOS uses in tables."""
    for kind, prefix in SHORT.items():
        if name.startswith(kind):
            return prefix + name[len(kind):]
    return name
