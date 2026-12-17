"""The configuration form of an IOS device.

The form does not change the device itself: it writes the IOS commands a student would type
and runs them in a console of its own, so IOS checks them as it checks typed lines. What
was typed, and what IOS answered, shows under "Commandes IOS équivalentes".
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ..vendors.ios.session import IosSession
from . import theme
from .text import IOS


class Section(ttk.LabelFrame):
    """One part of the form; `refresh` shows the device's state, `apply` sends commands."""

    def __init__(self, form: IosForm, title: str) -> None:
        super().__init__(form.content, text=title, padding=(12, 8))
        self.title = title
        self.form = form
        self.device = form.device
        self.settings_of = lambda: form.system.settings

    def entry(self, row: int, label: str, width: int = 18) -> tk.StringVar:
        variable = tk.StringVar(self)
        ttk.Label(self, text=label).grid(row=row, column=0, sticky='w', padx=(0, 8), pady=2)
        entry = ttk.Entry(self, textvariable=variable, width=width)
        entry.grid(row=row, column=1, sticky='w', pady=2)
        entry.bind('<Return>', lambda event: self.apply())
        return variable

    def choice(self, row: int, label: str, values: list[str]) -> tk.StringVar:
        variable = tk.StringVar(self, values[0] if values else '')
        ttk.Label(self, text=label).grid(row=row, column=0, sticky='w', padx=(0, 8), pady=2)
        box = ttk.Combobox(self, textvariable=variable, values=values, state='readonly',
                           width=24)
        box.grid(row=row, column=1, sticky='w', pady=2)
        box.bind('<<ComboboxSelected>>', lambda event: self.refresh())
        self.box = box
        return variable

    def button(self, row: int, text: str, command, column: int = 1) -> ttk.Button:
        button = ttk.Button(self, text=text, command=command)
        button.grid(row=row, column=column, sticky='w', pady=(6, 0))
        return button

    def refresh(self) -> None:
        """Show what the device has now."""

    def apply(self) -> None:
        """Send the commands that make the device match the form."""


class IosForm(ttk.Frame):
    """The form for an IOS SYSTEM. ON_CHANGE: called after commands ran."""

    def __init__(self, parent, system, look, on_change) -> None:
        super().__init__(parent, padding=10)
        from . import ios_sections
        self.system = system
        self.device = system.device
        self.on_change = on_change
        self.look = look
        # the parts are listed on the left, as in Packet Tracer; the chosen one shows
        self.menu = tk.Listbox(self, width=20, exportselection=False, activestyle='none',
                               font=look.font)
        self.menu.grid(row=0, column=0, rowspan=3, sticky='ns', padx=(0, 10))
        self.menu.bind('<<ListboxSelect>>', lambda event: self.show())
        self.content = ttk.Frame(self)
        self.content.grid(row=0, column=1, sticky='nsew')
        ttk.Label(self, text=IOS['commands'], style='Heading.TLabel').grid(
            row=1, column=1, sticky='w', pady=(8, 2))
        box = theme.box(self, look)
        box.grid(row=2, column=1, sticky='nsew')
        self.transcript = tk.Text(box, width=60, height=9, font=look.mono, wrap='char',
                                  foreground=theme.TEXT, state='disabled', **theme.FIELD)
        self.transcript.grid(row=0, column=0, sticky='nsew')
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        self.parts: list[Section] = [General(self)]
        if self.device.kind == 'router':
            self.parts += [RouterInterface(self), ios_sections.Routes(self)]
        else:
            self.parts += [ios_sections.SwitchPort(self), ios_sections.Vlans(self),
                           ios_sections.Management(self)]
        for part in self.parts:
            self.menu.insert('end', part.title)
        self.menu.selection_set(0)
        self.show()

    def show(self) -> None:
        """Show the part chosen in the list on the left."""
        chosen = self.menu.curselection()
        for index, part in enumerate(self.parts):
            if chosen and index == chosen[0]:
                part.refresh()
                part.pack(fill='x', anchor='n')
            else:
                part.pack_forget()

    def refresh(self) -> None:
        for part in self.parts:
            part.refresh()

    def run(self, lines: list[str], configure: bool = True) -> bool:
        """Type LINES in privileged EXEC mode (in configuration mode when CONFIGURE); False
        when IOS refused one of them."""
        if not lines:
            return True
        session = IosSession(self.system, quiet=True)
        session.mode = 'enable'
        typed = ['configure terminal', *lines, 'end'] if configure else lines
        shown = []
        accepted = True
        for line in typed:
            prompt = session.prompt()
            reply = session.execute(line)
            shown.append(prompt + line)
            if reply.text:
                shown.append(reply.text)
            accepted = accepted and not reply.failed
        session.close()
        self._show('\n'.join(shown))
        self.on_change()
        self.refresh()
        return accepted

    def _show(self, text: str) -> None:
        self.transcript.configure(state='normal')
        if self.transcript.get('1.0', 'end-1c'):
            self.transcript.insert('end', '\n\n')
        self.transcript.insert('end', text)
        self.transcript.see('end')
        self.transcript.configure(state='disabled')

    def transcript_text(self) -> str:
        return self.transcript.get('1.0', 'end-1c')


class General(Section):
    """The hostname, and saving the configuration."""

    def __init__(self, form: IosForm) -> None:
        super().__init__(form, IOS['general'])
        self.hostname = self.entry(0, IOS['hostname'])
        self.button(0, IOS['apply'], self.apply, column=2)
        ttk.Button(self, text=IOS['save'], command=self.save).grid(
            row=1, column=0, columnspan=3, sticky='w', pady=(6, 0))

    def refresh(self) -> None:
        self.hostname.set(self.device.hostname)

    def apply(self) -> None:
        name = self.hostname.get().strip()
        if name and name != self.device.hostname:
            self.form.run([f'hostname {name}'])

    def save(self) -> None:
        self.form.run(['write memory'], configure=False)


def interface_state(port) -> str:
    """'admin', 'up' or 'down', as `show ip interface brief` would say."""
    return 'admin' if port.shutdown else 'up' if port.is_up else 'down'


def address_lines(current, address: str, mask: str) -> list[str]:
    """The commands that give an interface ADDRESS and MASK (none if it has them)."""
    address, mask = address.strip(), mask.strip()
    if not address and not mask:
        return ['no ip address'] if current is not None else []
    if current is not None and (str(current.ip), str(current.netmask)) == (address, mask):
        return []
    return [f'ip address {address} {mask}']


def description_lines(current: str | None, text: str) -> list[str]:
    text = text.strip()
    if text == (current or ''):
        return []
    return [f'description {text}'] if text else ['no description']


class RouterInterface(Section):
    """A router interface: address, description, and whether it is shut down."""

    def __init__(self, form: IosForm) -> None:
        super().__init__(form, IOS['interface_title'])
        names = list(self.device.ports) + list(self.device.subinterfaces)
        self.name = self.choice(0, IOS['interface'], names)
        self.address = self.entry(1, IOS['address'])
        self.mask = self.entry(2, IOS['mask'])
        self.description = self.entry(3, IOS['description'], 30)
        self.enabled = tk.BooleanVar(self)
        ttk.Checkbutton(self, text=IOS['enabled'], variable=self.enabled).grid(
            row=4, column=0, columnspan=2, sticky='w', pady=2)
        self.state = ttk.Label(self, style='Muted.TLabel')
        self.state.grid(row=5, column=0, columnspan=2, sticky='w')
        self.button(6, IOS['apply'], self.apply)

    def refresh(self) -> None:
        self.box.configure(values=list(self.device.ports) + list(self.device.subinterfaces))
        name = self.name.get()
        address = self.device.interface(name).address
        self.address.set(str(address.ip) if address else '')
        self.mask.set(str(address.netmask) if address else '')
        self.description.set(self.settings_of().descriptions.get(name, ''))
        self.enabled.set(not self._shutdown(name))
        port = self.device.ports.get(name)
        state = interface_state(port) if port else 'admin' if self._shutdown(name) else 'up'
        self.state.configure(text=IOS['state'].format(state=IOS['states'][state]))

    def _shutdown(self, name: str) -> bool:
        if name in self.device.ports:
            return self.device.ports[name].shutdown
        return self.device.subinterfaces[name].shutdown

    def apply(self) -> None:
        name = self.name.get()
        lines = address_lines(self.device.interface(name).address, self.address.get(),
                              self.mask.get())
        lines += description_lines(self.settings_of().descriptions.get(name),
                                   self.description.get())
        if self.enabled.get() == self._shutdown(name):
            lines.append('no shutdown' if self.enabled.get() else 'shutdown')
        if lines:
            self.form.run([f'interface {name}', *lines])
