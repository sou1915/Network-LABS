"""The window of one device: its console, and a form for what beginners set first.

An IOS device has its CLI (the console port) and a configuration form; a FortiGate, its
CLI; a PC has its IP settings and a Command Prompt; an Ubuntu server, its settings and a
terminal; the Internet node, its settings alone.
Closing the window hides it: the console keeps its text, as a terminal left open on a real
console cable.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import theme
from .internet_form import InternetForm
from .ios_form import IosForm
from .linux_form import LinuxForm
from .pc_form import PcForm
from .terminal import Terminal
from .text import (ABORT_HINT, CMD_CLOSED, CMD_OPEN, TABS, TERMINAL_CLOSED, TERMINAL_OPEN,
                   WINDOW_TITLE)


class CommandPrompt(ttk.Frame):
    """A PC's Command Prompt, or a terminal on an Ubuntu server: after `exit` the window is
    closed and can be opened again."""

    def __init__(self, parent, system, look, closed: str = CMD_CLOSED,
                 reopen: str = CMD_OPEN) -> None:
        super().__init__(parent)
        self.system = system
        self.terminal = Terminal(self, system.session(), look, on_closed=self._closed)
        self.terminal.pack(fill='both', expand=True)
        self.closed = ttk.Frame(self, padding=24)
        ttk.Label(self.closed, text=closed).pack(anchor='w')
        ttk.Button(self.closed, text=reopen, command=self.reopen).pack(anchor='w', pady=8)

    def _closed(self) -> None:
        self.terminal.close()
        self.terminal.pack_forget()
        self.closed.pack(fill='both', expand=True)

    def reopen(self) -> None:
        """A new Command Prompt window (also after the language of Windows changed)."""
        self.terminal.close()
        self.closed.pack_forget()
        self.terminal.pack(fill='both', expand=True)
        self.terminal.start(self.system.session())
        self.terminal.text.focus_set()

    def poll(self) -> None:
        if self.terminal.winfo_manager():
            self.terminal.poll()


class DeviceWindow:
    """The window of DEVICE in APP's project."""

    def __init__(self, app, device) -> None:
        self.app = app
        self.device = device
        self.system = app.project.systems[device.name]
        look = app.look
        self.top = tk.Toplevel(app.root)
        self.top.configure(background=theme.PANEL)
        height = 700 if device.kind == 'internet' else 600  # its router commands, whole
        self.top.geometry(f'{look.px(900)}x{look.px(height)}')
        self.top.minsize(look.px(640), look.px(420))
        self.top.protocol('WM_DELETE_WINDOW', self.hide)
        self.tabs = ttk.Notebook(self.top)
        self.tabs.pack(fill='both', expand=True, padx=6, pady=6)
        if device.model.system == 'ios':
            self.console = Terminal(self.tabs, self.system.session(), look)
            self.form = IosForm(self.tabs, self.system, look, app.changed)
            self.tabs.add(self.console, text=TABS['cli'])
            self.tabs.add(self.form, text=TABS['config'])
            hint = ABORT_HINT['ios']
        elif device.model.system == 'fortios':
            self.console = Terminal(self.tabs, self.system.session(), look)
            self.form = None
            self.tabs.add(self.console, text=TABS['cli'])
            hint = ABORT_HINT['fortios']
        elif device.model.system == 'linux':
            self.form = LinuxForm(self.tabs, device, self.system, app.changed, self._reopen)
            self.console = CommandPrompt(self.tabs, self.system, look, TERMINAL_CLOSED,
                                         TERMINAL_OPEN)
            self.tabs.add(self.console, text=TABS['terminal'])
            self.tabs.add(self.form, text=TABS['linux'])
            hint = ABORT_HINT['bash']
        elif device.kind == 'internet':
            self.console = None
            self.form = InternetForm(self.tabs, device, look, app.changed)
            self.tabs.add(self.form, text=TABS['internet'])
            hint = None
        else:
            self.form = PcForm(self.tabs, device, self.system, app.changed, self._language)
            self.console = CommandPrompt(self.tabs, self.system, look)
            self.tabs.add(self.form, text=TABS['ip'])
            self.tabs.add(self.console, text=TABS['cmd'])
            hint = ABORT_HINT['windows']
        if hint is not None:
            ttk.Label(self.top, text=hint, style='Muted.TLabel').pack(anchor='w', padx=10,
                                                                       pady=(0, 6))
        self.tabs.bind('<<NotebookTabChanged>>', self._tab_changed)
        self.retitle()

    @property
    def terminal(self) -> Terminal | None:
        if self.console is None:
            return None
        return self.console if isinstance(self.console, Terminal) else self.console.terminal

    def show(self) -> None:
        self.top.deiconify()
        self.top.lift()
        self._tab_changed()

    def hide(self) -> None:
        self.top.withdraw()

    def retitle(self) -> None:
        self.top.title(WINDOW_TITLE.format(name=self.device.name, model=self.device.model.label))
        if self.form is not None:
            self.form.refresh()

    def poll(self) -> None:
        if self.console is not None:
            self.console.poll()

    def destroy(self) -> None:
        if self.terminal is not None:
            self.terminal.close()
        self.top.destroy()

    def _tab_changed(self, event=None) -> None:
        current = self.tabs.nametowidget(self.tabs.select())
        if self.form is not None and current is self.form:
            self.form.refresh()
        elif self.terminal is not None:
            self.terminal.text.focus_set()

    def _language(self) -> None:
        self.app.changed()
        self.console.reopen()

    def _reopen(self) -> None:
        self.console.reopen()
