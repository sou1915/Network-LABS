"""The hardware a lab can use: each model's ports, its system and its names."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Model:
    """One kind of device in the palette."""

    id: str
    label: str
    kind: str  # 'router', 'switch', 'pc' or 'internet'
    system: str  # 'ios', 'windows' or 'none' (nothing to type into)
    ports: tuple[tuple[str, int], ...]  # (name, speed in Mbit/s)
    oui: int  # the vendor prefix of its MAC addresses
    prefix: str  # first letters of its name in the lab: R1, SW1, PC1
    hostname: str  # its name when it leaves the factory


def _range(kind: str, slot: str, first: int, last: int, speed: int) -> tuple[tuple[str, int], ...]:
    return tuple((f'{kind}{slot}{n}', speed) for n in range(first, last + 1))


CISCO_OUI = 0x00000C  # Cisco Systems' first IEEE prefix
PC_OUI = 0x00E04C  # Realtek, the network chip of many PCs
LAB_OUI = 0x02004C  # locally administered (second bit set): a device of the lab, no vendor's

MODELS = {
    model.id: model
    for model in (
        Model(
            id='cisco-2911',
            label='Cisco 2911',
            kind='router',
            system='ios',
            ports=_range('GigabitEthernet', '0/', 0, 2, 1000),
            oui=CISCO_OUI,
            prefix='R',
            hostname='Router',
        ),
        Model(
            id='cisco-2960',
            label='Cisco Catalyst 2960',
            kind='switch',
            system='ios',
            ports=(_range('FastEthernet', '0/', 1, 24, 100)
                   + _range('GigabitEthernet', '0/', 1, 2, 1000)),
            oui=CISCO_OUI,
            prefix='SW',
            hostname='Switch',
        ),
        Model(
            id='pc',
            label='PC',
            kind='pc',
            system='windows',
            ports=(('Ethernet', 1000),),
            oui=PC_OUI,
            prefix='PC',
            hostname='PC',
        ),
        Model(
            id='server',
            label='Serveur',
            kind='pc',
            system='windows',
            ports=(('Ethernet', 1000),),
            oui=PC_OUI,
            prefix='Server',
            hostname='Server',
        ),
        Model(
            id='internet',
            label='Internet',
            kind='internet',
            system='none',
            ports=(('Ethernet', 1000),),
            oui=LAB_OUI,
            prefix='Internet',
            hostname='Internet',
        ),
    )
}
