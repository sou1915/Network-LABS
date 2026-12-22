"""Interface names as IOS reads and prints them."""

from __future__ import annotations

import re

from ...cli.grammar import is_number

TYPE_HELP = {
    'FastEthernet': 'FastEthernet IEEE 802.3',
    'GigabitEthernet': 'GigabitEthernet IEEE 802.3z',
    'Loopback': 'Loopback interface',
    'Vlan': 'Catalyst Vlans',
    'nve': 'Network virtualization endpoint interface',
}
SHORT = {'FastEthernet': 'Fa', 'GigabitEthernet': 'Gi', 'Loopback': 'Lo', 'Vlan': 'Vl'}
LOOPBACKS = 2147483647  # the highest loopback number
NVES = 4096  # the highest nve number
_PORT = re.compile(r'([A-Za-z]+)(\d+(?:/\d+)?)')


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
        else:
            found.append('Loopback')
        if self.device.model.xe:
            found.append('nve')
        return found

    def types(self) -> list[tuple[str, str]]:
        return [(kind, TYPE_HELP[kind]) for kind in self.kinds()]

    def numbers(self, kind: str) -> tuple[str, str]:
        if kind == 'Vlan':
            return '<1-4094>', 'Vlan interface number'
        if kind == 'Loopback':
            return f'<0-{LOOPBACKS}>', 'Loopback interface number'
        if kind == 'nve':
            return f'<1-{NVES}>', 'nve interface number'
        if self.device.model.xe:  # GigabitEthernet1, with no slot
            numbers = [int(_PORT.fullmatch(name)[2]) for name in self.device.ports]
            return f'<{min(numbers)}-{max(numbers)}>', f'{kind} interface number'
        return '<0-0>', f'{kind} interface number'

    def resolve(self, kind: str, number: str) -> str | None:
        """The full name, for a port the device has, a router subinterface or loopback, a
        switch VLAN interface or an nve interface; None otherwise."""
        if kind in ('Vlan', 'Loopback', 'nve'):
            low, high = {'Vlan': (1, 4094), 'Loopback': (0, LOOPBACKS), 'nve': (1, NVES)}[kind]
            if is_number(number) and low <= int(number) <= high:
                return f'{kind}{int(number)}'
            return None
        port, dot, sub = number.partition('.')
        name = f'{kind}{port}'
        if name not in self.device.ports:
            return None
        if not dot:
            return name
        if self.device.kind != 'router' or not is_number(sub) or not 1 <= int(sub) <= 4294967295:
            return None
        return f'{name}.{int(sub)}'


def short(name: str) -> str:
    """Gi0/0, Fa0/1, Lo0, Vl10: the short form IOS uses in tables."""
    for kind, prefix in SHORT.items():
        if name.startswith(kind):
            return prefix + name[len(kind):]
    return name
