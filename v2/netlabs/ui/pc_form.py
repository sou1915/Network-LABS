"""A PC's IPv4 settings, as Windows' "Internet Protocol Version 4 (TCP/IPv4) Properties"
dialog sets them: address, subnet mask, default gateway and preferred DNS server."""

from __future__ import annotations

import tkinter as tk
from ipaddress import IPv4Address, IPv4Interface, IPv4Network
from tkinter import ttk

from ..devices.host import AddressError
from .text import PC, PC_ERRORS

FIELDS = ('address', 'mask', 'gateway', 'dns')


class FormError(ValueError):
    """A value the form cannot use; `code` says which (see PC_ERRORS)."""

    def __init__(self, code: str, **data) -> None:
        super().__init__(code)
        self.code = code
        self.data = data


def read_settings(values: dict[str, str]):
    """The address, gateway and DNS server typed in VALUES (each None when left empty)."""
    text = {key: values.get(key, '').strip() for key in FIELDS}
    address = None
    if text['address']:
        ip = _address(text['address'], 'address')
        if not text['mask']:
            raise FormError('mask-missing')
        address = IPv4Interface(f'{ip}/{_prefix(text["mask"])}')
    gateway = _address(text['gateway'], 'gateway') if text['gateway'] else None
    dns = _address(text['dns'], 'dns') if text['dns'] else None
    return address, gateway, dns


def _prefix(text: str) -> int:
    """The prefix length of a dotted subnet mask (Windows takes no other form)."""
    try:
        mask = IPv4Address(text)
        prefix = IPv4Network(f'0.0.0.0/{text}').prefixlen
    except ValueError:
        raise FormError('mask', value=text) from None
    if IPv4Network(f'0.0.0.0/{prefix}').netmask != mask:
        raise FormError('mask', value=text)  # 0.0.0.255 is a wildcard, not a mask
    return prefix


def _address(text: str, field: str) -> IPv4Address:
    try:
        return IPv4Address(text)
    except ValueError:
        raise FormError(field, value=text) from None


def classful_mask(text: str) -> str:
    """The mask Windows fills in once an address is typed: its class's (A, B or C)."""
    try:
        first = IPv4Address(text.strip()).packed[0]
    except ValueError:
        return ''
    if 1 <= first <= 126:
        return '255.0.0.0'
    if 128 <= first <= 191:
        return '255.255.0.0'
    if 192 <= first <= 223:
        return '255.255.255.0'
    return ''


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
        self.values = {key: tk.StringVar(self) for key in FIELDS}
        self.entries = {}
        for row, key in enumerate(FIELDS, 2):
            ttk.Label(self, text=PC[key]).grid(
                row=row, column=0, sticky='w', pady=3, padx=(0, 12))
            entry = ttk.Entry(self, textvariable=self.values[key], width=20)
            entry.grid(row=row, column=1, sticky='w', pady=3)
            entry.bind('<Return>', lambda event: self.apply())
            self.entries[key] = entry
        self.entries['address'].bind('<FocusOut>', self._fill_mask)
        ttk.Button(self, text=PC['apply'], command=self.apply).grid(
            row=6, column=1, sticky='w', pady=(10, 4))
        self.message = ttk.Label(self, wraplength=420, justify='left')
        self.message.grid(row=7, column=0, columnspan=2, sticky='w')
        self.mac = ttk.Label(self, style='Muted.TLabel')
        self.mac.grid(row=8, column=0, columnspan=2, sticky='w', pady=(16, 4))
        self._language_row(9)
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
        shown = {
            'address': str(address.ip) if address else '',
            'mask': str(address.netmask) if address else '',
            'gateway': str(device.gateway or ''),
            'dns': str(device.dns or ''),
        }
        for key, value in shown.items():
            self.values[key].set(value)
        self.mac.configure(text=PC['mac'].format(mac=device.nic.mac.windows()))
        self.language.set(self.system.language)
        self._say('')

    def apply(self) -> bool:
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

    def _say(self, text: str, kind: str = '') -> bool:
        self.message.configure(text=text, style=f'{kind}.TLabel' if kind else 'TLabel')
        return kind == 'Success'

    def _fill_mask(self, event=None) -> None:
        if not self.values['mask'].get().strip():
            self.values['mask'].set(classful_mask(self.values['address'].get()))

    def _language_changed(self) -> None:
        self.system.language = self.language.get()
        self.on_language()
