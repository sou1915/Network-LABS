"""The parts of the IOS form that only a switch or only a router has."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .ios_form import (Section, address_lines, description_lines, interface_state)
from .text import IOS

MODES = ('access', 'trunk', 'dynamic auto', 'dynamic desirable')


class SwitchPort(Section):
    """A switch port: access or trunk, its VLAN, and whether it is shut down."""

    def __init__(self, form) -> None:
        super().__init__(form, IOS['port_title'])
        self.name = self.choice(0, IOS['port'], list(self.device.ports))
        ttk.Label(self, text=IOS['mode']).grid(row=1, column=0, sticky='nw', pady=2)
        self.mode = tk.StringVar(self)
        modes = ttk.Frame(self)
        modes.grid(row=1, column=1, columnspan=2, sticky='w')
        for column, mode in enumerate(MODES):
            ttk.Radiobutton(modes, text=IOS['modes'][mode], value=mode,
                            variable=self.mode).grid(row=column // 2, column=column % 2,
                                                     sticky='w', padx=(0, 10))
        self.vlan = self.entry(2, IOS['access_vlan'], 8)
        self.description = self.entry(3, IOS['description'], 30)
        self.enabled = tk.BooleanVar(self)
        ttk.Checkbutton(self, text=IOS['enabled'], variable=self.enabled).grid(
            row=4, column=0, columnspan=2, sticky='w', pady=2)
        self.state = ttk.Label(self, style='Muted.TLabel')
        self.state.grid(row=5, column=0, columnspan=2, sticky='w')
        self.button(6, IOS['apply'], self.apply)

    def refresh(self) -> None:
        name = self.name.get()
        port = self.device.switchports[name]
        self.mode.set(port.mode)
        self.vlan.set(str(port.access_vlan))
        self.description.set(self.settings_of().descriptions.get(name, ''))
        self.enabled.set(not self.device.ports[name].shutdown)
        state = interface_state(self.device.ports[name])
        self.state.configure(text=IOS['state'].format(state=IOS['states'][state]))

    def apply(self) -> None:
        name = self.name.get()
        port = self.device.switchports[name]
        lines = []
        if self.mode.get() != port.mode:
            lines.append(f'switchport mode {self.mode.get()}')
        vlan = self.vlan.get().strip()
        if vlan and vlan != str(port.access_vlan):
            lines.append(f'switchport access vlan {vlan}')
        lines += description_lines(self.settings_of().descriptions.get(name),
                                   self.description.get())
        if self.enabled.get() == self.device.ports[name].shutdown:
            lines.append('no shutdown' if self.enabled.get() else 'shutdown')
        if lines:
            self.form.run([f'interface {name}', *lines])


class Vlans(Section):
    """The switch's VLANs: add or name one, delete one."""

    def __init__(self, form) -> None:
        super().__init__(form, IOS['vlans_title'])
        self.listing = tk.Listbox(self, height=5, width=34, exportselection=False,
                                  activestyle='none', font=form.look.mono)
        self.listing.grid(row=0, column=0, columnspan=3, sticky='we', pady=(0, 6))
        self.number = self.entry(1, IOS['vlan_number'], 8)
        self.vlan_name = self.entry(2, IOS['vlan_name'], 20)
        self.button(3, IOS['add_vlan'], self.apply)
        self.button(3, IOS['remove_vlan'], self.remove, column=2)
        self.shown: list[int] = []

    def refresh(self) -> None:
        self.shown = sorted(self.device.vlans)
        self.listing.delete(0, 'end')
        for vlan in self.shown:
            self.listing.insert('end', f'{vlan:<6}{self.device.vlans[vlan]}')

    def apply(self) -> None:
        number = self.number.get().strip()
        if not number:
            return
        name = self.vlan_name.get().strip()
        self.form.run([f'vlan {number}', *([f'name {name}'] if name else []), 'exit'])

    def remove(self) -> None:
        chosen = self.listing.curselection()
        if chosen:
            self.form.run([f'no vlan {self.shown[chosen[0]]}'])


class Management(Section):
    """Interface Vlan1 and the default gateway: how the switch itself is reached."""

    def __init__(self, form) -> None:
        super().__init__(form, IOS['management_title'])
        self.address = self.entry(0, IOS['address'])
        self.mask = self.entry(1, IOS['mask'])
        self.gateway = self.entry(2, IOS['default_gateway'])
        self.button(3, IOS['apply'], self.apply)

    def refresh(self) -> None:
        address = self.device.stack.interfaces['Vlan1'].address
        self.address.set(str(address.ip) if address else '')
        self.mask.set(str(address.netmask) if address else '')
        self.gateway.set(str(self.device.stack.gateway or ''))

    def apply(self) -> None:
        current = self.device.stack.interfaces['Vlan1'].address
        interface = address_lines(current, self.address.get(), self.mask.get())
        if self.address.get().strip() and self.device.svi_shutdown.get(1, True):
            interface.append('no shutdown')  # interface Vlan1 leaves the factory shut down
        lines = ['interface Vlan1', *interface, 'exit'] if interface else []
        gateway = self.gateway.get().strip()
        if gateway != str(self.device.stack.gateway or ''):
            lines.append(f'ip default-gateway {gateway}' if gateway else 'no ip default-gateway')
        self.form.run(lines)


class Routes(Section):
    """The router's static routes: add one, delete one."""

    def __init__(self, form) -> None:
        super().__init__(form, IOS['routes_title'])
        self.listing = tk.Listbox(self, height=4, width=40, exportselection=False,
                                  activestyle='none')
        self.listing.grid(row=0, column=0, columnspan=3, sticky='we', pady=(0, 6))
        self.network = self.entry(1, IOS['network'])
        self.mask = self.entry(2, IOS['mask'])
        self.next_hop = self.entry(3, IOS['next_hop'])
        self.button(4, IOS['add_route'], self.apply)
        self.button(4, IOS['remove_route'], self.remove, column=2)
        self.shown: list = []

    def refresh(self) -> None:
        self.shown = list(self.device.stack.statics)
        self.listing.delete(0, 'end')
        for route in self.shown:
            self.listing.insert('end', ' '.join(route_words(route)))

    def apply(self) -> None:
        words = [self.network.get().strip(), self.mask.get().strip(),
                 self.next_hop.get().strip()]
        if all(words):
            self.form.run([f'ip route {" ".join(words)}'])

    def remove(self) -> None:
        chosen = self.listing.curselection()
        if chosen:
            self.form.run([f'no ip route {" ".join(route_words(self.shown[chosen[0]]))}'])


def route_words(route) -> list[str]:
    """A static route as `ip route` takes it: network, mask, then interface and next hop."""
    words = [str(route.network.network_address), str(route.network.netmask)]
    if route.interface:
        words.append(route.interface)
    if route.next_hop:
        words.append(str(route.next_hop))
    return words
