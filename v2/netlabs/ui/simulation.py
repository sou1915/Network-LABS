"""Simulation mode: the lab's clock stops, and the student moves it on one step at a time.

A step runs the lab until a frame goes on a cable (with every other frame sent at that same
instant). Each frame is listed and drawn as an envelope moving along its cable; each
decision a device made is listed under it, in French.
"""

from __future__ import annotations

import time
import tkinter as tk
from tkinter import ttk

from ..engine.events import Hop
from ..engine.scheduler import SECOND
from . import theme
from .canvas import ICON
from .explain import DROPS, details, note_text, protocol_of, seconds, summary, where
from .text import SIMULATION

HORIZON = 120 * SECOND  # a step looks this far ahead for the next frame
FLIGHT = 0.45  # seconds an envelope takes along its cable
PLAY_EVERY = 1000  # ms between two steps in play mode
SHOWN = ('ARP', 'ICMP', 'UDP')


def advance(clock, events: list) -> bool:
    """Run CLOCK's events until a frame goes on a cable, then the others due at that same
    instant. EVENTS is where the lab's listener puts what it hears. False when nothing
    happened (nothing was due within HORIZON)."""
    start = len(events)
    deadline = clock.now + HORIZON
    while True:
        upcoming = clock.next_time()
        if upcoming is None or upcoming > deadline:
            return len(events) > start
        sent = any(isinstance(event, Hop) for event in events[start:])
        if sent and upcoming > clock.now:
            return True
        clock.step()


class Envelopes:
    """Frames drawn on the diagram: an envelope per frame, a red cross where one is
    dropped."""

    def __init__(self, schema) -> None:
        self.schema = schema
        self.canvas = schema.canvas
        self.flying: list[tuple] = []
        self.started = 0.0
        self.timer = None

    def clear(self) -> None:
        self.canvas.delete('packet')
        self.flying = []

    def send(self, hop: Hop) -> None:
        look = self.schema.look
        names = (hop.sender.device.name, hop.receiver.device.name)
        if not all(name in self.schema.lab.positions for name in names):
            return
        (x0, y0), (x1, y1) = (self.schema.center(name) for name in names)
        length = max(((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5, 1)
        stop = min(look.px(ICON / 2 + 12), length / 2)
        x1, y1 = x1 - (x1 - x0) / length * stop, y1 - (y1 - y0) / length * stop
        colour = theme.PROTOCOLS.get(protocol_of(hop), theme.ACCENT)
        width, height = look.px(9), look.px(6)
        item = self.canvas.create_rectangle(x0 - width, y0 - height, x0 + width, y0 + height,
                                            fill=colour, outline='#ffffff', width=look.px(1),
                                            tags=('packet',))
        self.flying.append((item, x0, y0, x1, y1))
        self.started = time.monotonic()
        if self.timer is None:
            self._move()

    def drop(self, name: str) -> None:
        if name not in self.schema.lab.positions:
            return
        x, y = self.schema.center(name)
        look = self.schema.look
        self.canvas.create_text(x + look.px(ICON / 2), y - look.px(ICON / 2), text='✕',
                                fill=theme.DROPPED, font=(look.bold[0], look.bold[1] + 6,
                                                          'bold'), tags=('packet',))

    def _move(self) -> None:
        done = min((time.monotonic() - self.started) / FLIGHT, 1.0)
        eased = 1 - (1 - done) ** 2
        width, height = self.schema.look.px(9), self.schema.look.px(6)
        for item, x0, y0, x1, y1 in self.flying:
            x, y = x0 + (x1 - x0) * eased, y0 + (y1 - y0) * eased
            self.canvas.coords(item, x - width, y - height, x + width, y + height)
        self.canvas.tag_raise('packet')
        self.timer = self.canvas.after(25, self._move) if done < 1 else None


class SimulationPanel(ttk.Frame):
    """The event list, its controls, and the details of the chosen event."""

    def __init__(self, parent, app) -> None:
        super().__init__(parent, padding=8)
        self.app = app
        self.envelopes = Envelopes(app.schema)
        self.events: list = []  # everything heard since the list was cleared
        self.fresh: list = []  # heard, not shown yet
        self.rows: dict[str, object] = {}
        self.listening = None  # the fabric we listen to
        self.playing = None
        self._controls()
        self._table()
        self.message = ttk.Label(self, text=SIMULATION['off'], wraplength=360, justify='left',
                                 style='Muted.TLabel')
        self.message.grid(row=1, column=0, sticky='we', pady=(4, 4))
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)

    def _controls(self) -> None:
        bar = ttk.Frame(self)
        bar.grid(row=0, column=0, sticky='we')
        self.step_button = ttk.Button(bar, text=SIMULATION['step'], command=self.step)
        self.step_button.pack(side='left')
        self.play_button = ttk.Button(bar, text=SIMULATION['play'], command=self.toggle_play)
        self.play_button.pack(side='left', padx=4)
        ttk.Button(bar, text=SIMULATION['clear'], command=self.clear).pack(side='left')
        shown = ttk.Frame(self)
        shown.grid(row=3, column=0, sticky='we', pady=(6, 0))
        ttk.Label(shown, text=SIMULATION['show']).pack(side='left')
        self.filters = {}
        for name in SHOWN:
            variable = tk.BooleanVar(self, True)
            ttk.Checkbutton(shown, text=name, variable=variable,
                            command=self._refill).pack(side='left', padx=(6, 0))
            self.filters[name] = variable
        self._enable(False)

    def _table(self) -> None:
        columns = ('time', 'where', 'type', 'what')
        self.table = ttk.Treeview(self, columns=columns, show='headings', height=12,
                                  selectmode='browse')
        widths = {'time': 70, 'where': 150, 'type': 50, 'what': 420}
        for column in columns:
            self.table.heading(column, text=SIMULATION[column], anchor='w')
            self.table.column(column, width=self.app.look.px(widths[column]),
                              stretch=column == 'what', anchor='w')
        self.table.tag_configure('note', foreground=theme.MUTED)
        self.table.tag_configure('drop', foreground=theme.DROPPED)
        self.table.grid(row=2, column=0, sticky='nsew')
        self.table.bind('<<TreeviewSelect>>', self._chosen)
        ttk.Label(self, text=SIMULATION['details'], style='Heading.TLabel').grid(
            row=4, column=0, sticky='w', pady=(8, 2))
        self.details = tk.Text(self, height=9, font=self.app.look.mono, wrap='word',
                               background=theme.PANEL, borderwidth=1, relief='solid',
                               state='disabled')
        self.details.grid(row=5, column=0, sticky='nsew')

    # ---- starting and stopping ----

    def start(self) -> None:
        """Listen to the lab: from now on its clock moves only when asked."""
        fabric = self.app.project.lab.fabric
        if self.listening is not fabric:
            self.stop()
            fabric.listeners.append(self._heard)
            self.listening = fabric
        self._enable(True)
        self.message.configure(text=SIMULATION['idle'])

    def stop(self) -> None:
        if self.listening is not None and self._heard in self.listening.listeners:
            self.listening.listeners.remove(self._heard)
        self.listening = None
        self._pause()
        self.envelopes.clear()
        self.fresh = []
        self._enable(False)
        self.message.configure(text=SIMULATION['off'])

    def _enable(self, on: bool) -> None:
        state = ['!disabled'] if on else ['disabled']
        self.step_button.state(state)
        self.play_button.state(state)

    def _heard(self, event) -> None:
        self.fresh.append(event)

    # ---- stepping ----

    def step(self) -> bool:
        """Move the lab on to its next frames; False when nothing was left to happen."""
        if self.listening is None:
            return False
        moved = advance(self.app.project.lab.clock, self.fresh)
        self.app.poll()
        if not moved:
            self.message.configure(text=SIMULATION['done' if self.events else 'idle'])
            self._pause()
        else:
            self.message.configure(text='')
        return moved

    def flush(self) -> None:
        """Show what the lab did since the last look."""
        if not self.fresh:
            return
        fresh, self.fresh = self.fresh, []
        if any(isinstance(event, Hop) for event in fresh):
            self.envelopes.clear()
        for event in fresh:
            self.events.append(event)
            self._row(event)
            if isinstance(event, Hop):
                self.envelopes.send(event)
            elif event.code in DROPS:
                self.envelopes.drop(event.device.name)

    def toggle_play(self) -> None:
        if self.playing is None:
            self.play_button.configure(text=SIMULATION['pause'])
            self._play()
        else:
            self._pause()

    def _play(self) -> None:
        self.playing = None
        if self.step():
            self.playing = self.after(PLAY_EVERY, self._play)
        else:
            self._pause()

    def _pause(self) -> None:
        if self.playing is not None:
            self.after_cancel(self.playing)
        self.playing = None
        self.play_button.configure(text=SIMULATION['play'])

    # ---- the list ----

    def clear(self) -> None:
        self.events = []
        self.rows.clear()
        self.table.delete(*self.table.get_children())
        self.envelopes.clear()
        self._say_details('')

    def _row(self, event) -> None:
        protocol = protocol_of(event)
        if protocol is not None and not self.filters[protocol].get():
            return
        if isinstance(event, Hop):
            values = (seconds(event.sent), where(event), protocol, summary(event.frame))
            tag = 'hop'
        else:
            values = (seconds(event.time), event.device.name, protocol or '', note_text(event))
            tag = 'drop' if event.code in DROPS else 'note'
        row = self.table.insert('', 'end', values=values, tags=(tag,))
        self.rows[row] = event
        self.table.see(row)

    def _refill(self) -> None:
        self.rows.clear()
        self.table.delete(*self.table.get_children())
        for event in self.events:
            self._row(event)

    def _chosen(self, event=None) -> None:
        chosen = self.table.selection()
        if not chosen:
            return
        picked = self.rows[chosen[0]]
        text = details(picked.frame) if isinstance(picked, Hop) else note_text(picked)
        self._say_details(text)

    def _say_details(self, text: str) -> None:
        self.details.configure(state='normal')
        self.details.delete('1.0', 'end')
        self.details.insert('1.0', text)
        self.details.configure(state='disabled')

    def rows_text(self) -> list[tuple]:
        """The rows of the list, as shown (for tests)."""
        return [tuple(self.table.item(row, 'values')) for row in self.table.get_children()]
