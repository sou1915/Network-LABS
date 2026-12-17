"""The lab as a diagram: devices, cables, and the tools that change them.

Positions are kept at 96 dpi (the project file's coordinates) and drawn bigger on a denser
screen. Every change redraws the whole diagram: a lab has tens of items, not thousands.
"""

from __future__ import annotations

import base64
import math
import tkinter as tk
from tkinter import ttk

from . import icons, theme
from .art import picture_of
from .explain import short
from .text import SCHEMA

ICON = 76  # a device's picture: its width, in pixels at 96 dpi
TALL = ICON * 90 / 110  # and its height (art.py draws in 110 x 90)
MARGIN = 40
GRID = 22  # between two dots of the diagram's background


class Schema:
    """The diagram of APP's project, in a frame of PARENT (see `frame`)."""

    def __init__(self, parent, app) -> None:
        self.app = app
        self.look = app.look
        self.frame = ttk.Frame(parent)
        self.canvas = tk.Canvas(self.frame, background=theme.CANVAS, highlightthickness=1,
                                highlightbackground=theme.BORDER, highlightcolor=theme.BORDER)
        across = ttk.Scrollbar(self.frame, orient='horizontal', command=self.canvas.xview)
        down = ttk.Scrollbar(self.frame, orient='vertical', command=self.canvas.yview)
        self.canvas.configure(xscrollcommand=across.set, yscrollcommand=down.set)
        self.canvas.grid(row=0, column=0, sticky='nsew')
        down.grid(row=0, column=1, sticky='ns')
        across.grid(row=1, column=0, sticky='we')
        self.frame.rowconfigure(0, weight=1)
        self.frame.columnconfigure(0, weight=1)
        self.tool = 'select'  # 'select', 'place' or 'cable'
        self.model: str | None = None  # the model the place tool puts down
        self.selected = None  # ('device', name) or ('link', link)
        self.cable_end: tuple[str, str] | None = None  # (device, port) of a cable's first end
        self.drag = None  # [name, dx, dy, moved] while a device is moved
        self.items: dict[int, tuple] = {}
        self.images: dict[str, tk.PhotoImage] = {}
        self.drawn = None  # what the last drawing showed of the lab's state
        self.dotted = (0, 0)  # how far the background's dots reach
        self.show_ports = tk.BooleanVar(self.canvas, True)
        self.show_addresses = tk.BooleanVar(self.canvas, True)
        self._bind()

    def _bind(self) -> None:
        canvas = self.canvas
        canvas.bind('<ButtonPress-1>', self._press)
        canvas.bind('<B1-Motion>', self._motion)
        canvas.bind('<ButtonRelease-1>', self._release)
        canvas.bind('<Double-Button-1>', self._double)
        canvas.bind('<Motion>', self._hover)
        right = '<Button-2>' if canvas.tk.call('tk', 'windowingsystem') == 'aqua' else '<Button-3>'
        canvas.bind(right, self._context)
        for key in ('<Delete>', '<BackSpace>'):
            canvas.bind(key, lambda event: self.delete_selected())
        canvas.bind('<Escape>', lambda event: self.set_tool('select'))
        canvas.bind('<Configure>', lambda event: self._dots())

    @property
    def lab(self):
        return self.app.project.lab

    # ---- drawing ----

    def redraw(self) -> None:
        canvas = self.canvas
        canvas.delete('schema')
        self.items.clear()
        for link in self.lab.links:
            self._draw_link(link)
        for name in self.lab.devices:
            self._draw_device(name)
        canvas.tag_raise('packet')
        self.drawn = self._state()
        self.app.selection_drawn()
        box = canvas.bbox('schema') or (0, 0, 0, 0)
        canvas.configure(scrollregion=(0, 0, box[2] + self.look.px(MARGIN),
                                       box[3] + self.look.px(MARGIN)))
        self._dots()

    def _dots(self) -> None:
        """The background's grid of dots, as far as the window or the drawing reaches."""
        canvas, step = self.canvas, self.look.px(GRID)
        region = canvas.cget('scrollregion').split() or [0, 0, 0, 0]
        width = max(canvas.winfo_width(), int(float(region[2])))
        height = max(canvas.winfo_height(), int(float(region[3])))
        if width <= self.dotted[0] and height <= self.dotted[1]:
            return
        self.dotted = (width + 10 * step, height + 10 * step)
        canvas.delete('dots')
        size = max(1, self.look.px(1.2))
        for x in range(step // 2, self.dotted[0], step):
            for y in range(step // 2, self.dotted[1], step):
                canvas.create_rectangle(x, y, x + size, y + size, fill=theme.DOT, width=0,
                                        tags=('dots',))
        canvas.tag_lower('dots')

    def refresh(self) -> None:
        """Draw again if a port came up or down, or a PC changed its address."""
        if self._state() != self.drawn:
            self.redraw()

    def _state(self):
        ports = [(link.a.is_up, link.b.is_up) for link in self.lab.links]
        addresses = [getattr(device, 'address', None) for device in self.lab.devices.values()]
        return ports, addresses

    def center(self, name: str) -> tuple[float, float]:
        """Where device NAME is drawn, on the canvas."""
        x, y = self.lab.positions[name]
        return x * self.look.scale, y * self.look.scale

    def picture(self, model, size: int = ICON) -> tk.PhotoImage:
        """MODEL's picture, SIZE pixels wide at 96 dpi."""
        key = f'{picture_of(model)}-{size}'
        if key not in self.images:
            data = base64.b64encode(icons.png(picture_of(model), self.look.px(size)))
            self.images[key] = tk.PhotoImage(master=self.canvas, data=data)
        return self.images[key]

    def _draw_device(self, name: str) -> None:
        canvas, look = self.canvas, self.look
        device = self.lab.devices[name]
        x, y = self.center(name)
        wide, high = look.px(ICON) / 2, look.px(TALL) / 2
        items = []
        if self.selected == ('device', name):  # a tile with round corners behind it
            pad = look.px(5)
            points = icons.rounded(x - wide - pad, y - high - pad, x + wide + pad,
                                   y + high + pad, look.px(12))
            items.append(canvas.create_polygon([value for point in points for value in point],
                                               fill=theme.SELECTED, outline=theme.BLUE,
                                               width=look.px(1.5), tags=('schema',)))
        items.append(canvas.create_image(x, y, image=self.picture(device.model),
                                         tags=('schema',)))
        items.append(canvas.create_text(x, y + high + look.px(4), text=name, anchor='n',
                                        font=look.bold, fill=theme.TEXT, tags=('schema',)))
        address = getattr(device, 'address', None)
        if address is not None and self.show_addresses.get():
            items.append(canvas.create_text(x, y + high + look.px(22), text=str(address),
                                            anchor='n', font=look.mono_small,
                                            fill=theme.MUTED, tags=('schema',)))
        for item in items:
            self.items[item] = ('device', name)

    def cable_ends(self, a, b) -> tuple[float, float, float, float]:
        """Where a cable between devices A and B is drawn: from the edge of one drawing to
        the edge of the other, so that it runs between the names, not under them; from
        centre to centre when the drawings touch."""
        (xa, ya), (xb, yb) = self.center(a.name), self.center(b.name)
        length = math.hypot(xb - xa, yb - ya) or 1
        ux, uy = (xb - xa) / length, (yb - ya) / length
        out_a, out_b = self._edge(a, ux, uy), self._edge(b, -ux, -uy)
        if out_a + out_b + self.look.px(16) >= length:
            return xa, ya, xb, yb
        return xa + ux * out_a, ya + uy * out_a, xb - ux * out_b, yb - uy * out_b

    def _draw_link(self, link) -> None:
        canvas, look = self.canvas, self.look
        xa, ya, xb, yb = self.cable_ends(link.a.device, link.b.device)
        selected = self.selected == ('link', link)
        line = canvas.create_line(xa, ya, xb, yb, width=look.px(4 if selected else 2.5),
                                  fill=theme.BLUE if selected else theme.CABLE,
                                  capstyle='round', tags=('schema',))
        canvas.tag_lower(line)
        self.items[line] = ('link', link)
        if (xa, ya) == self.center(link.a.device.name):
            return  # the drawings touch: no room for the lights
        length = math.hypot(xb - xa, yb - ya)
        ux, uy = (xb - xa) / length, (yb - ya) / length
        labels = self.show_ports.get() and length > look.px(100)
        for port, (x, y), (dx, dy) in ((link.a, (xa, ya), (ux, uy)),
                                       (link.b, (xb, yb), (-ux, -uy))):
            lx, ly = x + dx * look.px(6), y + dy * look.px(6)
            radius = look.px(4.5)
            colour = theme.UP if port.is_up else theme.DOWN
            dot = canvas.create_oval(lx - radius, ly - radius, lx + radius, ly + radius,
                                     fill=colour, outline=theme.CANVAS, width=look.px(1.5),
                                     tags=('schema',))
            self.items[dot] = ('link', link)
            if labels:
                self._port_label(link, port, x + dx * look.px(20), y + dy * look.px(20),
                                 dx, dy)

    def _edge(self, device, ux: float, uy: float) -> float:
        """How far from DEVICE's centre a cable in direction (UX, UY) leaves its drawing (the
        picture, and the name and address under it)."""
        look = self.look
        side = look.px(ICON / 2 + 2)
        above = look.px(TALL / 2 + 2)
        below = look.px(TALL / 2 + 22)
        if getattr(device, 'address', None) is not None and self.show_addresses.get():
            below += look.px(16)
        reach = [side / abs(ux)] if abs(ux) > 1e-6 else []
        if uy > 1e-6:
            reach.append(below / uy)
        elif uy < -1e-6:
            reach.append(above / -uy)
        return min(reach)

    def _port_label(self, link, port, x: float, y: float, ux: float, uy: float) -> None:
        """The port's short name beside the cable: above it (right of an upright one), away
        from the names, which are under the pictures."""
        gap = self.look.px(7)
        nx, ny = -uy, ux
        if ny > 1e-6 or (abs(ny) <= 1e-6 and nx < 0):
            nx, ny = -nx, -ny
        if abs(nx) > 0.35:
            anchor = 'e' if nx < 0 else 'w'
        else:
            anchor = 's'
        label = self.canvas.create_text(x + nx * gap, y + ny * gap, text=short(port.name),
                                        anchor=anchor, font=self.look.small,
                                        fill=theme.MUTED, tags=('schema',))
        self.items[label] = ('link', link)

    # ---- finding what is under the mouse ----

    def _point(self, event) -> tuple[float, float]:
        return self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)

    def _hit(self, x: float, y: float):
        """The device (first) or the cable under (X, Y), or None."""
        near = self.look.px(4)
        found = [self.items[item] for item in
                 reversed(self.canvas.find_overlapping(x - near, y - near, x + near, y + near))
                 if item in self.items]
        devices = [thing for thing in found if thing[0] == 'device']
        return (devices or found or [None])[0]

    # ---- tools ----

    def set_tool(self, tool: str, model: str | None = None) -> None:
        self.tool = tool
        self.model = model
        self.cable_end = None
        self.canvas.delete('band')
        self.canvas.configure(cursor='' if tool == 'select' else 'crosshair')
        self.app.tool_changed()

    def _press(self, event) -> None:
        self.canvas.focus_set()
        x, y = self._point(event)
        if self.tool == 'place':
            scale = self.look.scale
            self.app.add_device(self.model, (round(x / scale), round(y / scale)))
            self.set_tool('select')
            return
        hit = self._hit(x, y)
        if self.tool == 'cable':
            if hit and hit[0] == 'device':
                self._port_menu(hit[1], event)
            return
        self.selected = hit
        if hit and hit[0] == 'device':
            cx, cy = self.center(hit[1])
            self.drag = [hit[1], x - cx, y - cy, False]
            self.app.device_chosen()
        self.redraw()

    def _motion(self, event) -> None:
        if self.drag is None:
            return
        name, dx, dy, _ = self.drag
        x, y = self._point(event)
        scale = self.look.scale
        self.lab.positions[name] = (max(round((x - dx) / scale), ICON / 2 + 8),
                                    max(round((y - dy) / scale), TALL / 2 + 8))
        self.drag[3] = True
        self.redraw()

    def _release(self, event) -> None:
        if self.drag is not None and self.drag[3]:
            self.app.changed()
        self.drag = None

    def _double(self, event) -> None:
        hit = self._hit(*self._point(event))
        if self.tool == 'select' and hit and hit[0] == 'device':
            self.app.open_device(hit[1])

    def _hover(self, event) -> None:
        if self.cable_end is None:
            return
        x, y = self._point(event)
        x0, y0 = self.center(self.cable_end[0])
        if not self.canvas.find_withtag('band'):
            self.canvas.create_line(x0, y0, x, y, dash=(6, 4), width=self.look.px(2),
                                    fill=theme.ACCENT, tags=('band',))
        self.canvas.coords('band', x0, y0, x, y)

    def _port_menu(self, name: str, event) -> None:
        """The ports of NAME, to pick the cable's end; ports with a cable are greyed out."""
        menu = tk.Menu(self.canvas, tearoff=0)
        for port_name, port in self.lab.devices[name].ports.items():
            if port.link is None:
                menu.add_command(label=port_name,
                                 command=lambda chosen=port_name: self.cable_to(name, chosen))
            else:
                peer = port.peer
                label = SCHEMA['taken'].format(port=port_name, device=peer.device.name,
                                               other=short(peer.name))
                menu.add_command(label=label, state='disabled')
        menu.tk_popup(event.x_root, event.y_root)

    def cable_to(self, name: str, port: str) -> None:
        """Choose one end of the cable being laid: the first end, then the second."""
        if self.cable_end is None:
            self.cable_end = (name, port)
            self.app.tool_changed()
            return
        first = self.cable_end
        self.set_tool('select')
        self.app.plug(first, (name, port))

    def _context(self, event) -> None:
        hit = self._hit(*self._point(event))
        if hit is None:
            return
        self.selected = hit
        self.redraw()
        menu = tk.Menu(self.canvas, tearoff=0)
        if hit[0] == 'device':
            name = hit[1]
            menu.add_command(label=SCHEMA['open'], command=lambda: self.app.open_device(name))
            menu.add_command(label=SCHEMA['rename'], command=lambda: self.app.rename_device(name))
            menu.add_separator()
            menu.add_command(label=SCHEMA['delete'], command=lambda: self.app.remove_device(name))
        else:
            link = hit[1]
            menu.add_command(label=SCHEMA['unplug'], command=lambda: self.app.unplug(link))
        menu.tk_popup(event.x_root, event.y_root)

    def delete_selected(self) -> None:
        if self.selected is None:
            return
        kind, thing = self.selected
        if kind == 'device':
            self.app.remove_device(thing)
        else:
            self.app.unplug(thing)
