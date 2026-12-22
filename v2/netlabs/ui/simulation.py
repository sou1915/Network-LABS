"""Simulation mode: the lab's clock stops, and the student moves it on one step at a time.

A step runs the lab until a frame goes on a cable, with every other frame sent at that same
instant (Lab.step_frames). Each frame is listed and drawn as an envelope moving along its
cable; each decision a device made is listed with it, in French.
"""

from __future__ import annotations

import math
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from ..engine.events import Hop
from ..net import pcap, wire
from . import theme
from .canvas import ICON, TALL
from .explain import (DROPS, details, milliseconds, note_text, protocol_of, summary,
                      where)
from .text import SIMULATION

FLIGHT = 0.45  # seconds an envelope takes along its cable
PLAY_EVERY = 1000  # ms between two steps in play mode
HOLD = 50  # ms between two looks while a step waits for the real Internet
SHOWN = ('ARP', 'DHCP', 'DNS', 'ICMP', 'OSPF', 'TCP', 'UDP', 'VXLAN')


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
        """An envelope along HOP's cable, from the sender's end to the receiver's."""
        look = self.schema.look
        devices = (hop.sender.device, hop.receiver.device)
        if not all(device.name in self.schema.lab.positions for device in devices):
            return
        x0, y0, x1, y1 = self.schema.cable_ends(*devices)
        length = math.hypot(x1 - x0, y1 - y0)
        if length:  # off the port lights and the names at the cable's ends
            inset = min(look.px(14), length / 2)
            ux, uy = (x1 - x0) / length * inset, (y1 - y0) / length * inset
            x0, y0, x1, y1 = x0 + ux, y0 + uy, x1 - ux, y1 - uy
        colour = theme.PROTOCOLS.get(protocol_of(hop), theme.ACCENT)
        width, height = look.px(9), look.px(6)
        item = self.canvas.create_rectangle(x0 - width, y0 - height, x0 + width, y0 + height,
                                            fill=colour, outline=theme.CANVAS, width=look.px(1),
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
        self.canvas.create_text(x + look.px(ICON / 2), y - look.px(TALL / 2), text='✕',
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
    """The list of what happened, its controls, and the details of the chosen event."""

    def __init__(self, parent, app) -> None:
        super().__init__(parent, padding=8)
        self.app = app
        self.envelopes = Envelopes(app.schema)
        self.events: list = []  # everything heard since the list was cleared
        self.fresh: list = []  # heard, not shown yet
        self.shown: list[tuple[str, str]] = []  # (kind, text) of each entry, for tests
        self.origin = 0  # lab time when the simulation started
        self.listening = None  # the fabric we listen to
        self.playing = None
        self.held = None  # a step waiting for the real Internet: the timer that looks again
        self._controls()
        self.message = ttk.Label(self, text=SIMULATION['off'], justify='left',
                                 wraplength=app.look.px(380), style='Muted.TLabel')
        self.message.grid(row=1, column=0, sticky='we', pady=(6, 4))
        self._log()
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=3)
        self.rowconfigure(5, weight=1)

    def _controls(self) -> None:
        """The buttons at their text's width, and the protocols on two rows: all of them fit
        in the panel."""
        bar = ttk.Frame(self)
        bar.grid(row=0, column=0, sticky='we')
        shown = ttk.Frame(self)
        self.rows = (bar, shown)
        small = {'width': 0, 'style': 'Small.TButton'}
        self.step_button = ttk.Button(bar, text=SIMULATION['step'], command=self.step, width=0,
                                      style='Small.Accent.TButton')
        self.step_button.pack(side='left')
        self.play_button = ttk.Button(bar, text=SIMULATION['play'], command=self.toggle_play,
                                      **small)
        self.play_button.pack(side='left', padx=4)
        ttk.Button(bar, text=SIMULATION['clear'], command=self.clear, **small).pack(side='left')
        ttk.Button(bar, text=SIMULATION['capture'], command=self.save_capture, **small).pack(
            side='left', padx=4)
        shown.grid(row=3, column=0, sticky='we', pady=(6, 0))
        ttk.Label(shown, text=SIMULATION['show']).grid(row=0, column=0, sticky='w')
        self.filters = {}
        for number, name in enumerate(SHOWN):
            variable = tk.BooleanVar(self, True)
            ttk.Checkbutton(shown, text=name, variable=variable, command=self._refill,
                            style='Chip.Toolbutton').grid(
                row=number // 4, column=1 + number % 4, sticky='we', padx=(4, 0), pady=2)
            self.filters[name] = variable
        self._enable(False)

    def least_width(self) -> int:
        """The panel's width with all its buttons and protocols whole, padding included."""
        self.update_idletasks()
        return max(row.winfo_reqwidth() for row in self.rows) + 2 * self.app.look.px(8)

    def _log(self) -> None:
        look = self.app.look
        box = theme.box(self, look)
        box.grid(row=2, column=0, sticky='nsew')
        self.log = tk.Text(box, wrap='word', height=14, font=look.font, cursor='arrow',
                           foreground=theme.TEXT, padx=look.px(8), pady=look.px(6),
                           spacing1=look.px(3), state='disabled', **theme.FIELD)
        self.log.grid(row=0, column=0, sticky='nsew')
        self.log.tag_configure('time', foreground=theme.MUTED, font=look.small)
        self.log.tag_configure('frame', font=look.bold)
        self.log.tag_configure('body', lmargin1=look.px(18), lmargin2=look.px(18))
        self.log.tag_configure('note', foreground=theme.MUTED, lmargin1=look.px(18),
                               lmargin2=look.px(30))
        self.log.tag_configure('drop', foreground=theme.DROPPED)
        self.log.tag_configure('chosen', background=theme.SELECTED)
        for name, colour in theme.PROTOCOLS.items():
            self.log.tag_configure(name, foreground=colour)
        self.log.bind('<Button-1>', self._chosen)
        ttk.Label(self, text=SIMULATION['details'], style='Heading.TLabel').grid(
            row=4, column=0, sticky='w', pady=(8, 2))
        box = theme.box(self, look)
        box.grid(row=5, column=0, sticky='nsew')
        self.details = tk.Text(box, height=8, font=look.mono, wrap='word',
                               foreground=theme.TEXT, padx=look.px(6), pady=look.px(4),
                               state='disabled', **theme.FIELD)
        self.details.grid(row=0, column=0, sticky='nsew')
        self._say_details(SIMULATION['pick'])

    # ---- starting and stopping ----

    def start(self) -> None:
        """Listen to the lab: from now on its clock moves only when asked."""
        fabric = self.app.project.lab.fabric
        if self.listening is not fabric:
            self.stop()
            fabric.listeners.append(self._heard)
            self.listening = fabric
        if not self.events:
            self.origin = self.app.project.lab.clock.now
        self._enable(True)
        self.message.configure(text=SIMULATION['idle'])

    def stop(self) -> None:
        if self.listening is not None and self._heard in self.listening.listeners:
            self.listening.listeners.remove(self._heard)
        self.listening = None
        self._pause()
        if self.held is not None:
            self.after_cancel(self.held)
            self.held = None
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
        if self.held is not None:  # the step asked for is still waiting
            return True
        moved = self.app.project.lab.step_frames(wait=False)
        self.app.poll()
        if moved is None:  # the real Internet may still answer first: look again soon
            self.message.configure(text=SIMULATION['internet'])
            self.held = self.after(HOLD, self._look_again)
            return True
        if not moved:
            self.message.configure(text=SIMULATION['done' if self.events else 'idle'])
            self._pause()
        else:
            self.message.configure(text='')
        return moved

    def _look_again(self) -> None:
        self.held = None
        self.step()

    def flush(self) -> None:
        """Show what the lab did since the last look: at one instant, a device's decisions
        come before the frames they made it send."""
        if not self.fresh:
            return
        fresh = sorted(self.fresh, key=lambda event: (_time(event), isinstance(event, Hop)))
        self.fresh = []
        if any(isinstance(event, Hop) for event in fresh):
            self.envelopes.clear()
        for event in fresh:
            self.events.append(event)
            self._write(len(self.events) - 1)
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
        self.shown = []
        self.origin = self.app.project.lab.clock.now
        self._edit(lambda: self.log.delete('1.0', 'end'))
        self.envelopes.clear()
        self._say_details(SIMULATION['pick'])

    def _write(self, index: int) -> None:
        """Add event INDEX to the list, unless its protocol is hidden."""
        event = self.events[index]
        protocol = protocol_of(event)
        shown = self.filters.get(protocol)
        if shown is not None and not shown.get():
            return
        tag = f'e{index}'
        when = milliseconds(_time(event) - self.origin)
        log = self.log
        self.log.configure(state='normal')
        if isinstance(event, Hop):
            log.insert('end', '■ ', (protocol, tag))
            log.insert('end', f'{where(event)} · {protocol}', ('frame', tag))
            log.insert('end', f'  {when}\n', ('time', tag))
            log.insert('end', summary(event.frame) + '\n', ('body', tag))
            self.shown.append(('frame', f'{where(event)} {summary(event.frame)}'))
        else:
            kind = 'drop' if event.code in DROPS else 'note'
            log.insert('end', '• ' + note_text(event) + '\n', ('note', kind, tag))
            self.shown.append((kind, note_text(event)))
        log.configure(state='disabled')
        log.see('end')

    def save_capture(self, path: str | None = None) -> int:
        """Save the frames of the list as a pcap capture; how many were saved."""
        hops = [event for event in self.events if isinstance(event, Hop)]
        if not hops:
            self.message.configure(text=SIMULATION['nothing_captured'])
            return 0
        path = path or filedialog.asksaveasfilename(
            parent=self, title=SIMULATION['capture_title'], defaultextension='.pcap',
            filetypes=[(SIMULATION['capture_type'], '*.pcap')],
            initialdir=str(Path(self.app.path).parent) if self.app.path else str(Path.home()),
            initialfile=f'{self.app.name}.pcap')
        if not path:
            return 0
        data = pcap.dump((hop.sent, wire.encode(hop.frame)) for hop in hops)
        try:
            Path(path).write_bytes(data)
        except OSError as error:
            messagebox.showerror(SIMULATION['capture_title'], str(error), parent=self)
            return 0
        self.message.configure(text=SIMULATION['captured'].format(count=len(hops)))
        return len(hops)

    def _refill(self) -> None:
        self.shown = []
        self._edit(lambda: self.log.delete('1.0', 'end'))
        for index in range(len(self.events)):
            self._write(index)

    def _chosen(self, event) -> None:
        index = self.log.index(f'@{event.x},{event.y}')
        tags = [tag for tag in self.log.tag_names(index) if tag[0] == 'e' and tag[1:].isdigit()]
        if not tags:
            return
        self.log.tag_remove('chosen', '1.0', 'end')
        self.log.tag_add('chosen', *self.log.tag_ranges(tags[0])[:2])
        picked = self.events[int(tags[0][1:])]
        self._say_details(details(picked.frame) if isinstance(picked, Hop)
                          else note_text(picked))

    def _edit(self, change) -> None:
        self.log.configure(state='normal')
        change()
        self.log.configure(state='disabled')

    def _say_details(self, text: str) -> None:
        self.details.configure(state='normal')
        self.details.delete('1.0', 'end')
        self.details.insert('1.0', text)
        self.details.configure(state='disabled')


def _time(event) -> int:
    return event.sent if isinstance(event, Hop) else event.time
