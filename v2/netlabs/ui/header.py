"""The top of the workbench: its menus, then a band with the logo and name, real time or
simulation in the middle, and on the right the theme (light or dark) and the project's file."""

from __future__ import annotations

import base64
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from ..project import SUFFIX
from . import icons, preferences, theme
from .text import BRAND, BUTTONS, MENUS, TOOLS

SAMPLES = Path(__file__).resolve().parents[1] / 'samples'
if not SAMPLES.is_dir():  # running from the source tree
    SAMPLES = Path(__file__).resolve().parents[2] / 'labs'


def menus(app) -> tk.Menu:
    """The menu bar of APP's window; returns its View menu, which the diagram fills."""
    root = app.root
    bar = tk.Menu(root)
    key = 'Command' if root.tk.call('tk', 'windowingsystem') == 'aqua' else 'Control'
    shown = 'Cmd' if key == 'Command' else 'Ctrl'
    files = tk.Menu(bar, tearoff=0)
    entries = (('new', app.new, 'n'), ('open', app.open, 'o'), ('save', app.save, 's'))
    for name, command, letter in entries:
        files.add_command(label=MENUS[name], command=command,
                          accelerator=f'{shown}+{letter.upper()}')
        root.bind(f'<{key}-{letter}>', lambda event, run=command: run())
    samples = tk.Menu(files, tearoff=0)
    for path in sorted(SAMPLES.glob(f'*{SUFFIX}')) if SAMPLES.is_dir() else []:
        samples.add_command(label=path.stem,
                            command=lambda chosen=path: app.open_sample(chosen))
    files.insert_cascade(2, label=MENUS['samples'], menu=samples)
    files.add_command(label=MENUS['save_as'], command=app.save_as)
    files.add_separator()
    files.add_command(label=MENUS['quit'], command=app.quit, accelerator=f'{shown}+Q')
    root.bind(f'<{key}-q>', lambda event: app.quit())
    bar.add_cascade(label=MENUS['file'], menu=files)
    view = tk.Menu(bar, tearoff=0)
    app.dark = tk.BooleanVar(root, app.look.name == 'dark')
    view.add_checkbutton(label=MENUS['dark'], variable=app.dark,
                         command=lambda: choose_theme(app))
    view.add_separator()
    bar.add_cascade(label=MENUS['view'], menu=view)
    helps = tk.Menu(bar, tearoff=0)
    helps.add_command(label=MENUS['about'], command=app.about)
    bar.add_cascade(label=MENUS['help'], menu=helps)
    root.configure(menu=bar)
    return view


def choose_theme(app) -> None:
    """Draw APP in the theme its View menu shows (dark or not), and remember it."""
    name = 'dark' if app.dark.get() else 'light'
    app.look.switch(app.root, name)
    app.header.show_theme()
    app.schema.redraw()
    preferences.save(theme=name)


class Header(tk.Frame):
    def __init__(self, parent, app) -> None:
        look = app.look
        super().__init__(parent, background=theme.PANEL, height=look.px(64))
        self.grid_propagate(False)
        self.columnconfigure(1, weight=1)
        self.app = app
        self.logo, self.moon, self.sun = (
            tk.PhotoImage(master=self, data=base64.b64encode(icons.png(name, look.px(size))))
            for name, size in (('logo', 30), ('moon', 18), ('sun', 18)))
        brand = ttk.Frame(self)
        brand.grid(row=0, column=0, sticky='w', padx=(look.px(20), 0))
        ttk.Label(brand, image=self.logo).pack(side='left', padx=(0, look.px(10)))
        ttk.Label(brand, text=BRAND, style='Brand.TLabel').pack(side='left')
        ttk.Label(brand, text=TOOLS['badge'], style='Badge.TLabel').pack(
            side='left', padx=(look.px(10), 0))
        modes = ttk.Frame(self)
        modes.grid(row=0, column=1)
        for mode in ('realtime', 'simulation'):
            ttk.Radiobutton(modes, text=TOOLS[mode], value=mode, variable=app.mode,
                            style='Pill.Toolbutton', command=app._mode_chosen).pack(
                side='left', padx=look.px(3))
        files = ttk.Frame(self)
        files.grid(row=0, column=2, sticky='e', padx=(0, look.px(20)))
        self.theme_button = ttk.Button(files, style='Icon.TButton', command=self._flip)
        self.theme_button.pack(side='left', padx=(0, look.px(8)))
        self.show_theme()
        ttk.Button(files, text=BUTTONS['open'], command=app.open).pack(side='left')
        ttk.Button(files, text=BUTTONS['save'], command=app.save,
                   style='Accent.TButton').pack(side='left', padx=(look.px(8), 0))
        self.rowconfigure(0, weight=1)

    def show_theme(self) -> None:
        """The button shows where it leads: the moon in the light theme, the sun in the dark."""
        self.theme_button.configure(image=self.sun if self.app.look.name == 'dark' else self.moon)

    def _flip(self) -> None:
        self.app.dark.set(not self.app.dark.get())
        choose_theme(self.app)
