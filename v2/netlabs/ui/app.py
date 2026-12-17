"""The main window: palette, diagram, instructions and simulation, and the project file.

In real time the lab's clock follows the wall clock; in simulation it moves only when the
student asks (see simulation.py). Either way one tick, every few milliseconds, shows what the
lab did: console output, port lights, frames.
"""

from __future__ import annotations

import json
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from .. import __version__
from ..devices.catalogue import MODELS
from ..engine.scheduler import SECOND
from ..lab import LabError
from ..project import SUFFIX, Project, ProjectError, load
from . import preferences, theme
from .canvas import Schema
from .device_window import DeviceWindow
from .header import Header, menus
from .inspector import Inspector
from .simulation import SimulationPanel
from .text import (ABOUT, APP, CLOCK, DIALOGS, FILE_TYPE, HINTS, MENUS, MODEL_LABELS,
                   INSPECTOR, NOTES_TAB, PALETTE, REFUSED, SIMULATION_TAB, TITLE, TOOLS, UNTITLED,
                   error_text, summary)

TICK = 20  # ms between two looks at the lab
PALETTE_ICON = 52  # a palette button's picture, in pixels at 96 dpi
LONGEST_TICK = 0.25  # seconds: a window that froze for longer does not make the lab jump


class App:
    """The workbench in ROOT. RUNNING: the lab's clock runs (tests drive it themselves)."""

    def __init__(self, root: tk.Tk, project: Project | None = None, running: bool = True):
        self.root = root
        chosen = preferences.load().get('theme')
        self.look = theme.Theme(root, chosen if chosen in theme.PALETTES else 'light')
        self.project = project or Project()
        self.path: str | None = None
        self.name = UNTITLED
        self.windows: dict[str, DeviceWindow] = {}
        self.mode = tk.StringVar(root, 'realtime')
        self.tool = tk.StringVar(root, 'select')
        self.ticks = 0
        self.wall = time.monotonic()
        root.title(APP)
        root.minsize(self.look.px(900), self.look.px(560))
        self.view = menus(self)
        self._header()
        self._body()
        self._status()
        root.rowconfigure(2, weight=1)
        root.columnconfigure(0, weight=1)
        root.protocol('WM_DELETE_WINDOW', self.quit)
        self._opened()
        self.timer = root.after(TICK, self._tick) if running else None

    # ---- building the window ----

    def _header(self) -> None:
        self.header = Header(self.root, self)
        self.header.grid(row=0, column=0, sticky='we')
        tk.Frame(self.root, background=theme.BORDER, height=1).grid(row=1, column=0,
                                                                    sticky='we')

    def _body(self) -> None:
        """Three cards side by side: the palette, the diagram, the instructions and the
        simulation."""
        look = self.look
        panes = ttk.PanedWindow(self.root, orient='horizontal', style='Page.TPanedwindow')
        panes.grid(row=2, column=0, sticky='nsew', padx=look.px(12), pady=(look.px(12), 0))
        palette, diagram, side = (theme.Card(panes, look, padding) for padding in (8, 14, 8))
        self._diagram(diagram.body)
        self._palette(palette.body)
        self.side = ttk.Notebook(side.body)
        self.side.pack(fill='both', expand=True)
        self.notes = tk.Text(self.side, wrap='word', font=look.font, background=theme.PANEL,
                             foreground=theme.TEXT, insertbackground=theme.TEXT,
                             borderwidth=0, highlightthickness=0,
                             padx=look.px(12), pady=look.px(10), spacing1=look.px(3),
                             spacing3=look.px(3), undo=True)
        self.inspector = Inspector(self.side, self)
        self.simulation = SimulationPanel(self.side, self)
        self.side.add(self.notes, text=NOTES_TAB)
        self.side.add(self.inspector, text=INSPECTOR['tab'])
        self.side.add(self.simulation, text=SIMULATION_TAB)
        self.side.configure(width=max(look.px(360), self.simulation.least_width()))
        palette.fit()
        side.fit()
        panes.add(palette, weight=0)
        panes.add(diagram, weight=1)
        panes.add(side, weight=0)

    def _palette(self, body) -> None:
        ttk.Label(body, text=PALETTE, style='Heading.TLabel').pack(
            anchor='w', padx=self.look.px(4), pady=(0, self.look.px(6)))
        for model_id, label in MODEL_LABELS.items():
            ttk.Button(body, text=label, compound='top', style='Palette.TButton',
                       image=self.schema.picture(MODELS[model_id], PALETTE_ICON),
                       command=lambda chosen=model_id: self.schema.set_tool('place', chosen)
                       ).pack(fill='x', pady=1)

    def _diagram(self, body) -> None:
        """The lab's name and size, the tools, and the diagram under them."""
        look = self.look
        top = ttk.Frame(body)
        top.pack(fill='x', pady=(0, look.px(10)))
        self.heading = ttk.Label(top, style='Large.TLabel')
        self.heading.grid(row=0, column=0, sticky='w')
        self.summary = ttk.Label(top, style='Muted.TLabel')
        self.summary.grid(row=1, column=0, sticky='w')
        tools = ttk.Frame(top)
        tools.grid(row=0, column=1, rowspan=2, sticky='e')
        top.columnconfigure(0, weight=1)
        for tool in ('select', 'cable'):
            ttk.Radiobutton(tools, text=TOOLS[tool], value=tool, variable=self.tool,
                            style='Pill.Toolbutton', command=self._tool_chosen).pack(
                side='left', padx=(look.px(4), 0))
        self.schema = Schema(body, self)
        self.schema.frame.pack(fill='both', expand=True)
        for variable, label in ((self.schema.show_ports, 'ports'),
                                (self.schema.show_addresses, 'addresses')):
            self.view.add_checkbutton(label=MENUS[label], variable=variable,
                                      command=self.schema.redraw)

    def _status(self) -> None:
        bar = ttk.Frame(self.root, style='Page.TFrame',
                        padding=(self.look.px(18), self.look.px(6)))
        bar.grid(row=3, column=0, sticky='we')
        self.hint = ttk.Label(bar, style='PageMuted.TLabel')
        self.hint.pack(side='left')
        self.clock = ttk.Label(bar, style='PageMuted.TLabel')
        self.clock.pack(side='right')

    # ---- time ----

    def _tick(self) -> None:
        try:
            self.advance()
            self.poll()
        finally:
            self.timer = self.root.after(TICK, self._tick)

    def advance(self) -> None:
        """In real time, run the lab up to now."""
        now = time.monotonic()
        elapsed = min(now - self.wall, LONGEST_TICK)
        self.wall = now
        if self.mode.get() == 'realtime':
            self.project.lab.run(elapsed)

    def poll(self) -> None:
        """Show what the lab did: consoles, frames, port lights, the clock."""
        for window in list(self.windows.values()):
            window.poll()
        self.simulation.flush()
        self.schema.refresh()
        self.selection_drawn()
        now = self.project.lab.clock.now / SECOND
        self.clock.configure(text=CLOCK.format(time=f'{now:.1f}'.replace('.', ',')))
        self.ticks += 1
        if self.ticks % 25 == 0:
            self.update_title()

    # ---- the project file ----

    def _snapshot(self) -> str:
        self.project.notes = self.notes.get('1.0', 'end-1c')
        return json.dumps(self.project.to_dict(), sort_keys=True)

    @property
    def modified(self) -> bool:
        return self._snapshot() != self.saved

    def _opened(self) -> None:
        self.notes.delete('1.0', 'end')
        self.notes.insert('1.0', self.project.notes)
        self.notes.edit_reset()
        self.schema.selected = None
        self.schema.set_tool('select')
        self.mode.set('realtime')
        self.simulation.stop()
        self.simulation.clear()
        self.saved = self._snapshot()
        self.schema.redraw()
        self.update_title()

    def _replace(self, project: Project, path: str | None, name: str) -> None:
        for window in self.windows.values():
            window.destroy()
        self.windows.clear()
        self.simulation.stop()
        self.project, self.path, self.name = project, path, name
        self._opened()
        if project.refused:
            lines = [REFUSED.format(name=device, line=line) for device, line in project.refused]
            messagebox.showwarning(DIALOGS['refused'], '\n'.join(lines[:20]), parent=self.root)

    def new(self) -> None:
        if self._may_discard():
            self._replace(Project(), None, UNTITLED)

    def open(self, path: str | None = None) -> None:
        if not self._may_discard():
            return
        path = path or filedialog.askopenfilename(
            parent=self.root, title=DIALOGS['open'],
            filetypes=[(FILE_TYPE, f'*{SUFFIX}')], initialdir=self._folder())
        if path:
            self._load(path, path)

    def open_sample(self, path: Path) -> None:
        """A sample lab opens as a new project: saving it asks where."""
        if self._may_discard():
            self._load(str(path), None)

    def _load(self, path: str, keep: str | None) -> None:
        try:
            project = load(path)
        except ProjectError as error:
            self.error(error_text(error))
            return
        self._replace(project, keep, Path(path).stem)

    def save(self) -> bool:
        if self.path is None:
            return self.save_as()
        snapshot = self._snapshot()
        try:
            self.project.save(self.path)
        except OSError as error:
            self.error(DIALOGS['save_failed'].format(path=self.path, reason=error.strerror))
            return False
        self.saved = snapshot
        self.update_title()
        return True

    def save_as(self) -> bool:
        path = filedialog.asksaveasfilename(
            parent=self.root, title=DIALOGS['save'], defaultextension=SUFFIX,
            filetypes=[(FILE_TYPE, f'*{SUFFIX}')], initialdir=self._folder(),
            initialfile=self.name + SUFFIX)
        if not path:
            return False
        self.path, self.name = path, Path(path).stem
        return self.save()

    def _folder(self) -> str:
        return str(Path(self.path).parent) if self.path else str(Path.home())

    def _may_discard(self) -> bool:
        """True when the project may be closed: saved, or the student chose."""
        if not self.modified:
            return True
        answer = messagebox.askyesnocancel(
            APP, DIALOGS['save_changes'].format(name=self.name), parent=self.root)
        if answer is None:
            return False
        return self.save() if answer else True

    def quit(self) -> None:
        if not self._may_discard():
            return
        if self.timer is not None:
            self.root.after_cancel(self.timer)
        self.simulation.stop()
        self.root.destroy()

    # ---- devices and cables ----

    def add_device(self, model_id: str, position: tuple[int, int]):
        device = self.project.add(model_id, position=position)
        self.schema.selected = ('device', device.name)
        self.changed()
        return device

    def remove_device(self, name: str) -> None:
        question = DIALOGS['delete'].format(name=name)
        if not messagebox.askyesno(APP, question, parent=self.root):
            return
        window = self.windows.pop(name, None)
        if window is not None:
            window.destroy()
        self.project.remove(name)
        self.schema.selected = None
        self.changed()

    def rename_device(self, name: str) -> None:
        new = simpledialog.askstring(DIALOGS['rename'],
                                     DIALOGS['rename_prompt'].format(name=name),
                                     initialvalue=name, parent=self.root)
        if new is None or new.strip() == name:
            return
        try:
            self.project.rename(name, new)
        except LabError as error:
            self.error(error_text(error))
            return
        new = new.strip()
        if name in self.windows:
            self.windows[new] = self.windows.pop(name)
            self.windows[new].retitle()
        self.schema.selected = ('device', new)
        self.changed()

    def plug(self, first: tuple[str, str], second: tuple[str, str]) -> None:
        lab = self.project.lab
        try:
            lab.plug(lab.port(*first), lab.port(*second))
        except LabError as error:
            self.error(error_text(error))
        self.changed()

    def unplug(self, link) -> None:
        if link in self.project.lab.links:
            self.project.lab.unplug(link)
        self.schema.selected = None
        self.changed()

    def open_device(self, name: str) -> DeviceWindow:
        window = self.windows.get(name)
        if window is None:
            window = DeviceWindow(self, self.project.devices[name])
            self.windows[name] = window
        window.show()
        return window

    # ---- what the window shows ----

    def changed(self) -> None:
        """Something in the lab changed: draw it again."""
        self.schema.redraw()
        self.update_title()
        self.update_hint()

    def update_title(self) -> None:
        star = ' *' if self.modified else ''
        self.root.title(TITLE.format(name=self.name, star=star))
        lab = self.project.lab
        self.heading.configure(text=self.name + star)
        self.summary.configure(text=summary(len(lab.devices), len(lab.links)))

    def update_hint(self) -> None:
        schema, lab = self.schema, self.project.lab
        if schema.tool == 'place':
            text = HINTS['place'].format(model=MODELS[schema.model].label)
        elif schema.tool == 'cable' and schema.cable_end is not None:
            device, port = schema.cable_end
            text = HINTS['cable-second'].format(device=device, port=port)
        elif schema.tool == 'cable':
            text = HINTS['cable-first']
        elif self.mode.get() == 'simulation':
            text = HINTS['simulation']
        elif not lab.devices:
            text = HINTS['empty']
        elif not lab.links and len(lab.devices) > 1:
            text = HINTS['no-cable']
        else:
            text = HINTS['ready']
        self.hint.configure(text=text)

    def selection_drawn(self) -> None:
        """The diagram was drawn: the side panel shows the chosen device as it is now."""
        kind, thing = self.schema.selected or (None, None)
        self.inspector.show(thing if kind == 'device' else None)

    def device_chosen(self) -> None:
        """A click chose a device: its panel comes forward, unless the simulation is shown."""
        if self.side.select() != str(self.simulation):
            self.side.select(self.inspector)

    def tool_changed(self) -> None:
        """The diagram's tool changed (a palette button, Escape, a cable laid)."""
        self.tool.set(self.schema.tool)
        self.update_hint()

    def _tool_chosen(self) -> None:
        self.schema.set_tool(self.tool.get())

    def _mode_chosen(self) -> None:
        if self.mode.get() == 'simulation':
            self.simulation.start()
            self.side.select(self.simulation)
        else:
            self.simulation.stop()
            self.wall = time.monotonic()
        self.update_hint()

    def error(self, text: str) -> None:
        messagebox.showerror(DIALOGS['error'], text, parent=self.root)

    def about(self) -> None:
        messagebox.showinfo(APP, ABOUT.format(version=__version__), parent=self.root)
