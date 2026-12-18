"""The hardware a lab can use: each model's ports, its system and its names."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Model:
    """One kind of device in the palette."""

    id: str
    label: str
    kind: str  # 'router', 'firewall', 'switch', 'pc' or 'internet'
    system: str  # 'ios', 'fortios', 'windows', 'linux' or 'none' (nothing to type into)
    ports: tuple[tuple[str, int], ...]  # (name, speed in Mbit/s)
    oui: int  # the vendor prefix of its MAC addresses
    prefix: str  # first letters of its name in the lab: R1, SW1, PC1
    hostname: str  # its name when it leaves the factory
    version: str = ''  # its system's release: IOS 15.1, 17.3; FortiOS 7.4.4
    xe: bool = False  # IOS XE rather than IOS: its own commands and layouts


def _range(kind: str, slot: str, first: int, last: int, speed: int) -> tuple[tuple[str, int], ...]:
    return tuple((f'{kind}{slot}{n}', speed) for n in range(first, last + 1))


CISCO_OUI = 0x00000C  # Cisco Systems' first IEEE prefix
QEMU_OUI = 0x525400  # the prefix QEMU/KVM gives virtual network cards: a virtual router's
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
            version='15.1',
        ),
        Model(
            id='cisco-csr1000v',
            label='Cisco CSR1000V',
            kind='router',
            system='ios',
            ports=_range('GigabitEthernet', '', 1, 4, 1000),
            oui=QEMU_OUI,
            prefix='R',
            hostname='Router',
            version='17.3',
            xe=True,
        ),
        Model(
            id='fortigate-vm',
            label='FortiGate-VM',
            kind='firewall',
            system='fortios',
            ports=tuple((f'port{n}', 1000) for n in range(1, 9)),
            oui=QEMU_OUI,  # a FortiGate-VM on KVM: its cards are QEMU's
            prefix='FGT',
            hostname='FortiGate-VM64-KVM',
            version='7.4.4',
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
            version='15.0',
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
            id='ubuntu-server',
            label='Ubuntu Server',
            kind='pc',
            system='linux',
            ports=(('enp1s0', 1000),),  # a KVM virtual machine's virtio card (docs/FIDELITY.md)
            oui=QEMU_OUI,
            prefix='Linux',
            hostname='ubuntu',
            version='24.04.5 LTS',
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
