"""The Internet node's window: its address on the lab's side, whether this computer can send
real probes, and the commands that let a router of the lab reach the real Internet."""

from __future__ import annotations

import sys
import tkinter as tk
from tkinter import ttk

from ..devices.host import AddressError
from . import theme
from .pc_settings import FormError, read_settings
from .text import INTERNET, PC_ERRORS


class InternetForm(ttk.Frame):
    """The settings of DEVICE, an Internet node. ON_CHANGE: called once they changed."""

    def __init__(self, parent, device, look, on_change) -> None:
        super().__init__(parent, padding=16)
        self.device = device
        self.on_change = on_change
        wrap = look.px(840)
        self.heading = ttk.Label(self, style='Title.TLabel')
        self.heading.grid(row=0, column=0, columnspan=2, sticky='w')
        ttk.Label(self, text=INTERNET['note'], style='Muted.TLabel', wraplength=wrap,
                  justify='left').grid(row=1, column=0, columnspan=2, sticky='w', pady=(2, 12))
        self.values = {key: tk.StringVar(self) for key in ('address', 'mask')}
        for row, key in enumerate(('address', 'mask'), 2):
            ttk.Label(self, text=INTERNET[key]).grid(row=row, column=0, sticky='w', pady=3,
                                                     padx=(0, 12))
            entry = ttk.Entry(self, textvariable=self.values[key], width=20)
            entry.grid(row=row, column=1, sticky='w', pady=3)
            entry.bind('<Return>', lambda event: self.apply())
        ttk.Button(self, text=INTERNET['apply'], command=self.apply).grid(
            row=4, column=1, sticky='w', pady=(10, 4))
        self.message = ttk.Label(self, wraplength=wrap, justify='left')
        self.message.grid(row=5, column=0, columnspan=2, sticky='w')
        ttk.Label(self, text=INTERNET['real'], style='Heading.TLabel').grid(
            row=6, column=0, columnspan=2, sticky='w', pady=(8, 2))
        self.status = ttk.Label(self, wraplength=wrap, justify='left')
        self.status.grid(row=7, column=0, columnspan=2, sticky='w')
        ttk.Label(self, text=INTERNET['router'], style='Heading.TLabel').grid(
            row=8, column=0, columnspan=2, sticky='w', pady=(12, 2))
        box = theme.box(self, look)
        box.grid(row=9, column=0, columnspan=2, sticky='nsew')
        self.commands = tk.Text(box, height=13, width=60, font=look.mono, wrap='none',
                                foreground=theme.TEXT, insertbackground=theme.TEXT,
                                padx=8, pady=6, **theme.FIELD)
        self.commands.grid(row=0, column=0, sticky='nsew')
        self.columnconfigure(1, weight=1)
        self.rowconfigure(9, weight=1)
        self.refresh()

    def refresh(self) -> None:
        """Show the node's current settings, and what they ask of the router."""
        device = self.device
        address = device.address
        self.heading.configure(text=INTERNET['heading'].format(name=device.name))
        self.values['address'].set(str(address.ip))
        self.values['mask'].set(str(address.netmask))
        self.status.configure(text=status_text(device.world), style=(
            'Success.TLabel' if device.world.missing() is None else 'Error.TLabel'))
        self.commands.configure(state='normal')
        self.commands.delete('1.0', 'end')
        self.commands.insert('1.0', router_commands(address))
        self.commands.configure(state='disabled')
        self.message.configure(text='', style='TLabel')

    def apply(self) -> bool:
        values = {key: variable.get() for key, variable in self.values.items()}
        try:
            address, _, _ = read_settings(values)
            if address is None:
                raise FormError('address', value='')
            self.device.set_address(address)
        except FormError as error:
            return self._say(PC_ERRORS[error.code].format(**error.data), 'Error')
        except AddressError as error:
            text = INTERNET[error.args[0]].format(address=address, network=address.network)
            return self._say(text, 'Error')
        self.on_change()
        self.refresh()
        return self._say(INTERNET['applied'], 'Success')

    def _say(self, text: str, kind: str) -> bool:
        self.message.configure(text=text, style=f'{kind}.TLabel')
        return kind == 'Success'


def status_text(world) -> str:
    """Whether this computer can send real probes, and with what; or why not."""
    reason = world.missing()
    if reason is not None:
        text = INTERNET['offline'].format(reason=reason)
        if sys.platform.startswith('linux'):
            text += '\n' + INTERNET['linux']
        return text
    prober = world.prober
    text = INTERNET['online'].format(prober=prober.name)
    if not prober.udp_probes:
        text += '\n' + INTERNET['udp-as-echo']
    return text


def router_commands(address) -> str:
    """The IOS lines that take a router of the lab to the Internet through this node: an
    address in its network, a default route to it, and NAT for the private networks."""
    hosts = (host for host in address.network.hosts() if host != address.ip)
    router = next(hosts, None)
    return INTERNET['commands'].format(router=router or '?', mask=address.netmask,
                                       node=address.ip)
