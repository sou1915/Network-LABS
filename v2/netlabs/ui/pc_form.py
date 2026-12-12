"""A PC's IPv4 settings, as Windows' "Internet Protocol Version 4 (TCP/IPv4) Properties"
dialog sets them: obtained automatically (DHCP), or typed: address, subnet mask, default
gateway and preferred DNS server. Here the DNS server follows the address: Windows' dialog
also lets it be typed while the address comes from DHCP."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ..devices.host import AddressError
from .pc_settings import FIELDS, FormError, classful_mask, read_settings
from .text import PC, PC_ERRORS


class PcForm(ttk.Frame):
    """The settings of DEVICE. ON_CHANGE: called once they changed; ON_LANGUAGE: when the
    language of Windows changed."""

    def __init__(self, parent, device, system, on_change, on_language) -> None:
        super().__init__(parent, padding=16)
        self.device = device
        self.system = system
        self.on_change = on_change
        self.on_language = on_language
        self.heading = ttk.Label(self, style='Title.TLabel')
        self.heading.grid(row=0, column=0, columnspan=2, sticky='w')
        ttk.Label(self, text=PC['note'], style='Muted.TLabel').grid(
            row=1, column=0, columnspan=2, sticky='w', pady=(2, 12))
        self.mode = tk.StringVar(self, 'manual')
        self.shown_mode = 'manual'
        self.typed: dict[str, str] = {}  # kept while the address is automatic, as Windows does
        for row, mode in enumerate(('automatic', 'manual'), 2):
            ttk.Radiobutton(self, text=PC[mode], value=mode, variable=self.mode,
                            command=self._mode_changed).grid(
                row=row, column=0, columnspan=2, sticky='w', pady=2)
        self.values = {key: tk.StringVar(self) for key in FIELDS}
        self.entries = {}
        for row, key in enumerate(FIELDS, 4):
            ttk.Label(self, text=PC[key]).grid(
                row=row, column=0, sticky='w', pady=3, padx=(24, 12))
            entry = ttk.Entry(self, textvariable=self.values[key], width=20)
            entry.grid(row=row, column=1, sticky='w', pady=3)
            entry.bind('<Return>', lambda event: self.apply())
            self.entries[key] = entry
        self.entries['address'].bind('<FocusOut>', self._fill_mask)
        ttk.Button(self, text=PC['apply'], command=self.apply).grid(
            row=8, column=1, sticky='w', pady=(10, 4))
        self.message = ttk.Label(self, wraplength=420, justify='left')
        self.message.grid(row=9, column=0, columnspan=2, sticky='w')
        self.mac = ttk.Label(self, style='Muted.TLabel')
        self.mac.grid(row=10, column=0, columnspan=2, sticky='w', pady=(16, 4))
        self._language_row(11)
        self.refresh()

    def _language_row(self, row: int) -> None:
        frame = ttk.Frame(self)
        frame.grid(row=row, column=0, columnspan=2, sticky='w')
        ttk.Label(frame, text=PC['language']).pack(side='left')
        self.language = tk.StringVar(self, self.system.language)
        for code in ('fr', 'en'):
            ttk.Radiobutton(frame, text=PC[code], value=code, variable=self.language,
                            command=self._language_changed).pack(side='left', padx=(8, 0))

    def refresh(self) -> None:
        """Show the PC's current settings."""
        device = self.device
        self.heading.configure(text=PC['heading'].format(name=device.name))
        address = device.address
        automatic = device.dhcp.enabled  # the fields stay empty, as in Windows
        shown = {
            'address': str(address.ip) if address else '',
            'mask': str(address.netmask) if address else '',
            'gateway': str(device.gateway or ''),
            'dns': str(device.dns or ''),
        }
        for key, value in shown.items():
            self.values[key].set('' if automatic else value)
            self.entries[key].state(['disabled' if automatic else '!disabled'])
        self.typed = {}
        self.shown_mode = 'automatic' if automatic else 'manual'
        self.mode.set(self.shown_mode)
        self.mac.configure(text=PC['mac'].format(mac=device.nic.mac.windows()))
        self.language.set(self.system.language)
        self._say('')

    def apply(self) -> bool:
        if self.mode.get() == 'automatic':
            self.device.use_dhcp()
            self.on_change()
            return self._say(PC['applied_dhcp'], 'Success')
        values = {key: variable.get() for key, variable in self.values.items()}
        try:
            address, gateway, dns = read_settings(values)
            self.device.configure(address, gateway, dns)
        except FormError as error:
            return self._say(PC_ERRORS[error.code].format(**error.data), 'Error')
        except AddressError as error:
            return self._say(PC_ERRORS[error.args[0]].format(address=address,
                                                             network=address.network), 'Error')
        self.on_change()
        if address and gateway and gateway not in address.network:
            text = PC_ERRORS['gateway-outside'].format(gateway=gateway, network=address.network)
            self._say(text, 'Error')
        else:
            self._say(PC['applied'], 'Success')
        return True

    def _mode_changed(self) -> None:
        """Automatic: the fields are emptied and greyed, and what was typed comes back with
        the other choice."""
        mode = self.mode.get()
        if mode == self.shown_mode:
            return
        self.shown_mode = mode
        for key, entry in self.entries.items():
            if mode == 'automatic':
                self.typed[key] = self.values[key].get()
                self.values[key].set('')
                entry.state(['disabled'])
            else:
                self.values[key].set(self.typed.get(key, ''))
                entry.state(['!disabled'])

    def _say(self, text: str, kind: str = '') -> bool:
        self.message.configure(text=text, style=f'{kind}.TLabel' if kind else 'TLabel')
        return kind == 'Success'

    def _fill_mask(self, event=None) -> None:
        if not self.values['mask'].get().strip():
            self.values['mask'].set(classful_mask(self.values['address'].get()))

    def _language_changed(self) -> None:
        self.system.language = self.language.get()
        self.on_language()
