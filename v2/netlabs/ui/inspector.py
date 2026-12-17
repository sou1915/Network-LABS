"""The device chosen on the diagram, as the Studio's side panel shows it: its picture and
model, buttons to its console and settings, and its interfaces, each with its light, its
cable and its address."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import theme
from .explain import short
from .text import INSPECTOR, MODEL_LABELS

PICTURE = 64  # pixels at 96 dpi


class Inspector(ttk.Frame):
    def __init__(self, parent, app) -> None:
        super().__init__(parent, padding=app.look.px(12))
        self.app = app
        self.shown = None  # what the panel shows now, to rebuild it only on a change
        self.columnconfigure(0, weight=1)

    def show(self, name: str | None) -> None:
        """Show device NAME (None: nothing chosen), unless it is shown as it is already."""
        device = self.app.project.lab.devices.get(name) if name else None
        rows = _rows(device) if device is not None else []
        state = (name, device.model.id if device else None, rows)
        if state == self.shown:
            return
        self.shown = state
        for child in self.winfo_children():
            child.destroy()
        if device is None:
            ttk.Label(self, text=INSPECTOR['empty'], style='Muted.TLabel', justify='left',
                      wraplength=self.app.look.px(300)).grid(row=0, column=0, sticky='w')
            return
        self._top(device)
        self._interfaces(rows)

    def _top(self, device) -> None:
        look = self.app.look
        top = ttk.Frame(self)
        top.grid(row=0, column=0, sticky='we')
        top.columnconfigure(1, weight=1)
        tile = tk.Frame(top, background=theme.GLOW, padx=look.px(6), pady=look.px(6))
        tile.grid(row=0, column=0, rowspan=2, padx=(0, look.px(12)))
        ttk.Label(tile, image=self.app.schema.picture(device.model, PICTURE),
                  background=theme.GLOW).pack()
        ttk.Label(top, text=device.name, style='Large.TLabel').grid(row=0, column=1,
                                                                    sticky='sw')
        ttk.Label(top, text=MODEL_LABELS[device.model.id].replace('\n', ' '),
                  style='Muted.TLabel').grid(row=1, column=1, sticky='nw')
        ttk.Label(top, text=INSPECTOR['systems'][device.model.system],
                  style='Badge.TLabel').grid(row=0, column=2, sticky='ne')
        buttons = ttk.Frame(self)
        buttons.grid(row=1, column=0, sticky='we', pady=(look.px(14), look.px(4)))
        window_tabs = (('console', 'console'), ('settings', 'form'))
        if device.model.system == 'none':
            window_tabs = (('settings', 'form'),)
        for column, (label, part) in enumerate(window_tabs):
            buttons.columnconfigure(column, weight=1, uniform='buttons')
            ttk.Button(buttons, text=INSPECTOR[label], style='Accent.TButton' if column == 0
                       else 'TButton', command=lambda chosen=part: self._open(device.name,
                                                                              chosen)).grid(
                row=0, column=column, sticky='we', padx=(0 if column == 0 else look.px(8), 0))

    def _open(self, name: str, part: str) -> None:
        window = self.app.open_device(name)
        widget = getattr(window, part, None)
        if widget is not None:
            window.tabs.select(widget)

    def _interfaces(self, rows: list[tuple]) -> None:
        look = self.app.look
        ttk.Separator(self).grid(row=2, column=0, sticky='we', pady=look.px(12))
        ttk.Label(self, text=INSPECTOR['interfaces'], style='Caps.TLabel').grid(
            row=3, column=0, sticky='w', pady=(0, look.px(6)))
        shown = [row for row in rows if row[2] != 'free' or row[4]]
        for number, (port, light, state, peer, address) in enumerate(shown, 4):
            card = tk.Frame(self, background=theme.PANEL, highlightthickness=1,
                            highlightbackground=theme.BORDER, padx=look.px(10),
                            pady=look.px(7))
            card.grid(row=number, column=0, sticky='we', pady=look.px(3))
            card.columnconfigure(1, weight=1)
            tk.Label(card, text='●', foreground=light, background=theme.PANEL,
                     font=look.small).grid(row=0, column=0, padx=(0, look.px(6)))
            ttk.Label(card, text=short(port), style='Heading.TLabel').grid(row=0, column=1,
                                                                           sticky='w')
            ttk.Label(card, text=peer or INSPECTOR[state], style='Muted.TLabel').grid(
                row=0, column=2, sticky='e')
            if address:
                ttk.Label(card, text=address, style='Mono.TLabel').grid(
                    row=1, column=0, columnspan=3, sticky='w', pady=(look.px(3), 0))
        free = len(rows) - len(shown)
        if free:
            text = INSPECTOR['other'] if free == 1 else INSPECTOR['others'].format(count=free)
            ttk.Label(self, text=text, style='Muted.TLabel').grid(
                row=len(shown) + 4, column=0, sticky='w', pady=(look.px(6), 0))


def _rows(device) -> list[tuple]:
    """(port, light, state, peer, addresses) for each port of DEVICE: state is 'up', 'down'
    or 'free' (no cable); the addresses are the port's IPv4 address and its subinterfaces',
    one per line, or None."""
    stack = getattr(device, 'stack', None)
    rows = []
    for name, port in device.ports.items():
        if port.link is None:
            state, light = 'free', theme.BORDER
        else:
            state, light = ('up', theme.UP) if port.is_up else ('down', theme.DOWN)
        peer = port.peer
        peer_text = f'{peer.device.name} {short(peer.name)}' if peer is not None else None
        lines = []
        if stack is not None:
            lines = [str(interface.address) if key == name
                     else f'{short(key)}  {interface.address}'
                     for key, interface in stack.interfaces.items()
                     if interface.address and (key == name or key.startswith(f'{name}.'))]
        elif getattr(device, 'address', None):
            lines = [str(device.address)]
        rows.append((name, light, state, peer_text, '\n'.join(lines) or None))
    return rows

