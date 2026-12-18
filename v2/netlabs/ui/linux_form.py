"""An Ubuntu server's settings: what netplan gives networkd for its card (DHCP, or an
address with its prefix, a gateway and a DNS server), and its user's account."""

from __future__ import annotations

import tkinter as tk
from ipaddress import IPv4Address, IPv4Interface
from tkinter import ttk

from ..devices.host import AddressError
from .text import LINUX, LINUX_ERRORS

FIELDS = ('address', 'gateway', 'dns')


class Refused(ValueError):
    def __init__(self, code: str, **data) -> None:
        super().__init__(code)
        self.code = code
        self.data = data


def read_settings(values: dict[str, str]):
    """The address (with its prefix), gateway and DNS server in VALUES; None when empty."""
    text = {key: values.get(key, '').strip() for key in FIELDS}
    address = gateway = dns = None
    try:
        if text['address']:
            if '/' not in text['address']:
                raise ValueError(text['address'])
            address = IPv4Interface(text['address'])
    except ValueError:
        raise Refused('address', value=text['address']) from None
    for key in ('gateway', 'dns'):
        try:
            value = IPv4Address(text[key]) if text[key] else None
        except ValueError:
            raise Refused(key, value=text[key]) from None
        gateway, dns = (value, dns) if key == 'gateway' else (gateway, value)
    return address, gateway, dns


class LinuxForm(ttk.Frame):
    """The settings of DEVICE. ON_CHANGE: called once they changed; ON_ACCOUNT: when the
    user changed (the terminal's session starts again)."""

    def __init__(self, parent, device, system, on_change, on_account) -> None:
        super().__init__(parent, padding=16)
        self.device = device
        self.system = system
        self.on_change = on_change
        self.on_account = on_account
        self.heading = ttk.Label(self, style='Title.TLabel')
        self.heading.grid(row=0, column=0, columnspan=2, sticky='w')
        ttk.Label(self, text=LINUX['note'], style='Muted.TLabel', wraplength=560,
                  justify='left').grid(row=1, column=0, columnspan=2, sticky='w', pady=(2, 12))
        self.mode = tk.StringVar(self, 'dhcp')
        for row, mode in enumerate(('dhcp', 'manual'), 2):
            ttk.Radiobutton(self, text=LINUX[mode], value=mode, variable=self.mode,
                            command=self._mode_changed).grid(
                row=row, column=0, columnspan=2, sticky='w', pady=2)
        self.values = {key: tk.StringVar(self) for key in FIELDS + ('user', 'password')}
        self.entries = {key: self._field(key, row) for row, key in enumerate(FIELDS, 4)}
        ttk.Button(self, text=LINUX['apply'], command=self.apply).grid(
            row=7, column=1, sticky='w', pady=(10, 4))
        self.message = ttk.Label(self, wraplength=560, justify='left')
        self.message.grid(row=8, column=0, columnspan=2, sticky='w')
        ttk.Label(self, text=LINUX['account'], style='Title.TLabel').grid(
            row=9, column=0, columnspan=2, sticky='w', pady=(18, 4))
        self._field('user', 10, apply=self.change_account)
        self._field('password', 11, apply=self.change_account).configure(show='•')
        ttk.Label(self, text=LINUX['password_note'], style='Muted.TLabel').grid(
            row=12, column=0, columnspan=2, sticky='w')
        ttk.Button(self, text=LINUX['account_apply'], command=self.change_account).grid(
            row=13, column=1, sticky='w', pady=(10, 4))
        self.account = ttk.Label(self, wraplength=560, justify='left')
        self.account.grid(row=14, column=0, columnspan=2, sticky='w')
        self.mac = ttk.Label(self, style='Muted.TLabel')
        self.mac.grid(row=15, column=0, columnspan=2, sticky='w', pady=(16, 4))
        self.refresh()

    def _field(self, key: str, row: int, apply=None) -> ttk.Entry:
        ttk.Label(self, text=LINUX[key]).grid(row=row, column=0, sticky='w', pady=3,
                                              padx=(24, 12))
        entry = ttk.Entry(self, textvariable=self.values[key], width=22)
        entry.grid(row=row, column=1, sticky='w', pady=3)
        entry.bind('<Return>', lambda event: (apply or self.apply)())
        return entry

    def refresh(self) -> None:
        """Show the server's current settings."""
        device, plan = self.device, self.device.netplan
        self.heading.configure(text=LINUX['heading'].format(name=device.name))
        self.mode.set('dhcp' if plan.dhcp else 'manual')
        shown = {'address': plan.address, 'gateway': plan.gateway,
                 'dns': plan.dns[0] if plan.dns else None}
        for key, value in shown.items():
            self.values[key].set('' if value is None else str(value))
        self._mode_changed()
        self.values['user'].set(self.system.user)
        self.values['password'].set('')
        self.mac.configure(text=LINUX['mac'].format(mac=device.nic.mac))
        self._say(self.message, '')
        self._say(self.account, '')

    def apply(self) -> bool:
        if self.mode.get() == 'dhcp':
            self.device.use_dhcp()
            self.on_change()
            return self._say(self.message, LINUX['applied_dhcp'], 'Success')
        values = {key: self.values[key].get() for key in FIELDS}
        try:
            address, gateway, dns = read_settings(values)
            self.device.configure(address, gateway, dns)
        except Refused as refused:
            return self._say(self.message, LINUX_ERRORS[refused.code].format(**refused.data),
                             'Error')
        except AddressError as error:
            text = LINUX_ERRORS[error.args[0]].format(address=address.ip,
                                                      network=address.network)
            return self._say(self.message, text, 'Error')
        self.on_change()
        if address and gateway and gateway not in address.network:
            text = LINUX_ERRORS['gateway-outside'].format(gateway=gateway,
                                                          network=address.network)
            return self._say(self.message, text, 'Error')
        return self._say(self.message, LINUX['applied'], 'Success')

    def change_account(self) -> bool:
        user = self.values['user'].get().strip()
        password = self.values['password'].get()
        try:
            self.system.set_account(user, password or None)
        except ValueError:
            return self._say(self.account, LINUX_ERRORS['user'], 'Error')
        self.values['password'].set('')
        self.on_change()
        self.on_account()
        return self._say(self.account, LINUX['account_applied'].format(user=user), 'Success')

    def _mode_changed(self) -> None:
        manual = self.mode.get() == 'manual'
        for entry in self.entries.values():
            entry.state(['!disabled' if manual else 'disabled'])

    def _say(self, label, text: str, kind: str = '') -> bool:
        label.configure(text=text, style=f'{kind}.TLabel' if kind else 'TLabel')
        return kind == 'Success'
