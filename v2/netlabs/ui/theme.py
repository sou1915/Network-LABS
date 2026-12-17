"""Colours, fonts and sizes of the workbench: the Studio's look (fusion/studio), cards with
round corners on the page, mint for what is chosen, in its light or its dark colours."""

from __future__ import annotations

import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from .icons import rounded

# The Studio's light colours (studio.css, :root.light); use() swaps in the dark ones.
BACKGROUND = '#ecf1fa'  # the page, between the cards
PANEL = '#ffffff'  # a card
DIM = '#f0f4fa'  # a button, a field
CANVAS = '#f8fbff'  # the diagram
DOT = '#d5e1f1'  # the diagram's grid
TEXT = '#112243'
MUTED = '#566780'
BORDER = '#dce4f0'
ACCENT = '#00765f'  # chosen: text
TINT = '#d7f8ef'  # chosen: background
MINT = '#56e9c3'  # the main button
BLUE = '#436bdb'
GLOW = '#e3ebff'
SELECTED = GLOW
CABLE = '#1f8a72'
UP = '#12b886'
DOWN = '#d6455d'
ERROR = '#b62c4f'
SUCCESS = '#00765f'
PROTOCOLS = {'ARP': '#d99a00', 'DHCP': '#c2185b', 'DNS': '#6d4c41', 'ICMP': '#7c4dff',
             'OSPF': '#ef6c00', 'UDP': '#00897b', 'VXLAN': '#1565c0'}
DROPPED = '#d6455d'

NAMES = ('BACKGROUND', 'PANEL', 'DIM', 'CANVAS', 'DOT', 'TEXT', 'MUTED', 'BORDER', 'ACCENT',
         'TINT', 'MINT', 'BLUE', 'GLOW', 'CABLE', 'UP', 'DOWN', 'ERROR', 'SUCCESS', 'DROPPED')
LIGHT = {name: globals()[name] for name in NAMES} | {'PROTOCOLS': PROTOCOLS}
# The Studio's dark colours (studio.css, :root), and protocols bright enough to read on them
DARK = {'BACKGROUND': '#0b101c', 'PANEL': '#131c2d', 'DIM': '#1b263a', 'CANVAS': '#0e1626',
        'DOT': '#283450', 'TEXT': '#f0f5ff', 'MUTED': '#9aaac1', 'BORDER': '#28354b',
        'ACCENT': '#5ce6c2', 'TINT': '#153433', 'MINT': '#62f0cb', 'BLUE': '#678aff',
        'GLOW': '#202e51', 'CABLE': '#3fc9a5', 'UP': '#2fd89b', 'DOWN': '#ff7a8c',
        'ERROR': '#ff8796', 'SUCCESS': '#5ce6c2', 'DROPPED': '#ff7a8c',
        'PROTOCOLS': {'ARP': '#f2c14e', 'DHCP': '#f06292', 'DNS': '#c9ab9f', 'ICMP': '#b49cff',
                      'OSPF': '#ffa057', 'UDP': '#4fd1c1', 'VXLAN': '#6fb3ff'}}
PALETTES = {'light': LIGHT, 'dark': DARK}

# A console: white on black, as PuTTY or Windows Terminal show it.
CONSOLE = {'ios': ('#111417', '#e6e6e6'), 'windows': ('#0c0c0c', '#cccccc')}
MONOSPACE = ('Cascadia Mono', 'Consolas', 'Menlo', 'JetBrains Mono', 'DejaVu Sans Mono',
             'Liberation Mono', 'Courier New')
SANS = ('Inter', 'Segoe UI Variable Text', 'Segoe UI', 'SF Pro Text', 'Helvetica Neue',
        'Cantarell', 'Noto Sans', 'DejaVu Sans')


def _field() -> dict:
    """A tk.Text on a card."""
    return {'background': CANVAS, 'borderwidth': 0, 'relief': 'flat', 'highlightthickness': 1,
            'highlightbackground': BORDER, 'highlightcolor': BORDER}


FIELD = _field()


def use(name: str) -> None:
    """Draw from now on with the colours of palette NAME, 'light' or 'dark'."""
    global FIELD, SELECTED
    globals().update(PALETTES[name])
    SELECTED = GLOW
    FIELD = _field()


def _colours(palette: dict) -> list[str]:
    """Every colour of PALETTE, in the same order whatever the palette."""
    protocols = palette['PROTOCOLS']
    return [palette[name] for name in NAMES] + [protocols[name] for name in sorted(protocols)]


def translation(old: str, new: str) -> dict[str, str]:
    """Each colour of palette OLD, in lower case, to its place in palette NEW."""
    return {a.lower(): b for a, b in zip(_colours(PALETTES[old]), _colours(PALETTES[new]))}


OPTIONS = ('background', 'foreground', 'highlightbackground', 'highlightcolor',
           'insertbackground', 'selectbackground', 'selectforeground', 'activebackground',
           'activeforeground', 'selectcolor', 'disabledforeground')


def recolour(widget: tk.Misc, colours: dict[str, str]) -> None:
    """Give WIDGET and everything in it, their text tags and drawings included, the colour
    that COLOURS maps each of their colours to (styled ttk parts follow their style)."""
    keys = widget.keys()
    changes = {option: colours[value] for option in OPTIONS if option in keys
               and (value := str(widget.cget(option)).lower()) in colours}
    if changes:
        widget.configure(**changes)
    if isinstance(widget, tk.Text):
        for tag in widget.tag_names():
            changes = {option: colours[value] for option in ('foreground', 'background')
                       if (value := str(widget.tag_cget(tag, option)).lower()) in colours}
            if changes:
                widget.tag_configure(tag, **changes)
    elif isinstance(widget, tk.Canvas):
        for item in widget.find_all():
            for option in ('fill', 'outline'):
                try:
                    value = str(widget.itemcget(item, option)).lower()
                except tk.TclError:
                    continue  # a line has no outline, a picture neither
                if value in colours:
                    widget.itemconfigure(item, **{option: colours[value]})
    for child in widget.winfo_children():
        recolour(child, colours)


def make_dpi_aware() -> None:
    """On Windows, draw at the screen's real resolution instead of a blurred, enlarged one
    (as IDLE does). Call it before the first window is created."""
    if sys.platform != 'win32':
        return
    try:
        import ctypes
        ctypes.OleDLL('shcore').SetProcessDpiAwareness(1)  # system DPI aware
    except (ImportError, AttributeError, OSError):
        pass


class Theme:
    """What every widget of the workbench draws with, made once per Tk root."""

    def __init__(self, root: tk.Misc, name: str = 'light') -> None:
        use(name)
        self.name = name  # the palette: 'light' or 'dark'
        # canvas drawings are in pixels at 96 dpi; a denser screen draws them bigger
        self.scale = max(1.0, root.winfo_fpixels('1i') / 96)
        families = set(tkfont.families(root))
        mono = next((name for name in MONOSPACE if name in families), 'TkFixedFont')
        base = tkfont.nametofont('TkDefaultFont', root)
        size = abs(base.actual('size'))
        family = next((name for name in SANS if name in families), base.actual('family'))
        self.font = (family, size)
        self.bold = (family, size, 'bold')
        self.small = (family, max(size - 1, 7))
        self.title = (family, size + 3, 'bold')
        self.large = (family, size + 6, 'bold')
        self.mono = (mono, size + 1)
        self.mono_small = (mono, max(size - 1, 7))
        self._style(root)

    def switch(self, root: tk.Misc, name: str) -> None:
        """Draw everything in palette NAME from now on, what is already shown included."""
        if name == self.name:
            return
        colours = translation(self.name, name)
        use(name)
        self.name = name
        self._style(root)
        recolour(root, colours)

    def px(self, value: float) -> int:
        """VALUE drawing pixels at 96 dpi, in screen pixels."""
        return round(value * self.scale)

    def _style(self, root: tk.Misc) -> None:
        style = ttk.Style(root)
        if 'clam' in style.theme_names():
            style.theme_use('clam')  # the one built-in theme that takes these colours
            self._clam_sizes(style)
        root.configure(background=BACKGROUND)
        flat = {'bordercolor': BORDER, 'lightcolor': PANEL, 'darkcolor': PANEL}
        style.configure('.', font=self.font, background=PANEL, foreground=TEXT,
                        troughcolor=DIM, selectbackground=GLOW, selectforeground=TEXT,
                        fieldbackground=PANEL, focuscolor=BLUE, **flat)
        style.configure('Page.TFrame', background=BACKGROUND)
        style.configure('Page.TLabel', background=BACKGROUND)
        style.configure('Muted.TLabel', foreground=MUTED, font=self.small)
        style.configure('PageMuted.TLabel', background=BACKGROUND, foreground=MUTED,
                        font=self.small)
        style.configure('Title.TLabel', font=self.title)
        style.configure('Large.TLabel', font=self.large)
        style.configure('Heading.TLabel', font=self.bold)
        style.configure('Caps.TLabel', font=(self.small[0], self.small[1], 'bold'),
                        foreground=MUTED)
        style.configure('Mono.TLabel', font=self.mono_small)
        style.configure('Brand.TLabel', font=(self.large[0], self.large[1] - 1, 'bold'))
        style.configure('Badge.TLabel', font=self.small, foreground=BLUE, background=GLOW,
                        padding=(self.px(8), self.px(2)))
        style.configure('Error.TLabel', foreground=ERROR)
        style.configure('Success.TLabel', foreground=SUCCESS)
        style.configure('TLabelframe.Label', font=self.bold)
        self._buttons(style)
        self._tabs(style)
        style.configure('TEntry', padding=(self.px(6), self.px(4)))
        style.map('TEntry', bordercolor=[('focus', BLUE)], lightcolor=[('focus', BLUE)])
        style.configure('TScrollbar', background=DIM, troughcolor=PANEL, arrowcolor=MUTED,
                        gripcount=0, **_edges(DIM))
        style.map('TScrollbar', background=[('active', BORDER)],
                  bordercolor=[('active', BORDER)], arrowcolor=[('active', BLUE)])
        self._defaults(root)
        style.configure('Page.TPanedwindow', background=BACKGROUND)
        style.configure('Sash', sashthickness=self.px(12), gripcount=0, background=BACKGROUND,
                        **_edges(BACKGROUND))

    def _buttons(self, style: ttk.Style) -> None:
        pad = (self.px(14), self.px(6))
        style.configure('TButton', background=DIM, padding=pad, font=self.bold, **_edges(DIM))
        style.map('TButton', foreground=[('disabled', MUTED), ('active', BLUE)],
                  bordercolor=[('active', BLUE)], background=[('pressed', GLOW)])
        for name in ('Small.TButton', 'Small.Accent.TButton'):
            style.configure(name, font=self.font, padding=(self.px(9), self.px(4)))
        style.configure('Icon.TButton', padding=(self.px(9), self.px(7)))
        style.configure('Accent.TButton', background=MINT, foreground='#092828',
                        **_edges(MINT))
        style.map('Accent.TButton', background=[('disabled', DIM), ('active', '#8fffe0')],
                  foreground=[('disabled', MUTED), ('active', '#092828')],
                  bordercolor=[('disabled', DIM), ('active', MINT)],
                  lightcolor=[('disabled', DIM)], darkcolor=[('disabled', DIM)])
        style.configure('Palette.TButton', background=PANEL, padding=(self.px(4), self.px(6)),
                        font=self.small, justify='center', **_edges(PANEL))
        style.map('Palette.TButton', background=[('active', DIM)],
                  bordercolor=[('active', BORDER)], foreground=[('active', TEXT)])
        style.configure('Pill.Toolbutton', background=PANEL, foreground=MUTED, font=self.bold,
                        padding=(self.px(14), self.px(7)), **_edges(PANEL))
        style.map('Pill.Toolbutton', background=[('selected', TINT), ('active', DIM)],
                  foreground=[('selected', ACCENT), ('active', BLUE)],
                  bordercolor=[('selected', TINT), ('active', DIM)],
                  lightcolor=[('selected', TINT), ('active', DIM)],
                  darkcolor=[('selected', TINT), ('active', DIM)])
        style.configure('Chip.Toolbutton', background=DIM, foreground=MUTED, font=self.small,
                        padding=(self.px(8), self.px(3)), anchor='center', **_edges(DIM))
        style.map('Chip.Toolbutton', background=[('selected', TINT), ('active', GLOW)],
                  foreground=[('selected', ACCENT), ('active', BLUE)],
                  bordercolor=[('selected', TINT), ('active', GLOW)],
                  lightcolor=[('selected', TINT), ('active', GLOW)],
                  darkcolor=[('selected', TINT), ('active', GLOW)])
        for name in ('TCheckbutton', 'TRadiobutton'):
            style.map(name, background=[('active', PANEL)], indicatorbackground=[
                ('selected', ACCENT), ('active', DIM)], indicatorforeground=[('selected', PANEL)])

    def _defaults(self, root: tk.Misc) -> None:
        """Tk's own menus (the menu bar too, except on Windows and macOS) and lists, made
        from now on, in the page's colours."""
        for option, value in (('background', PANEL), ('foreground', TEXT),
                              ('activeBackground', TINT), ('activeForeground', ACCENT),
                              ('selectColor', ACCENT), ('relief', 'flat'),
                              ('activeBorderWidth', 0), ('borderWidth', self.px(1))):
            root.option_add(f'*Menu.{option}', value)
        for option, value in (('background', PANEL), ('foreground', TEXT),
                              ('selectBackground', GLOW), ('selectForeground', TEXT),
                              ('highlightBackground', BORDER), ('highlightColor', BLUE),
                              ('highlightThickness', 1), ('borderWidth', 0)):
            root.option_add(f'*Listbox.{option}', value)

    def _tabs(self, style: ttk.Style) -> None:
        style.configure('TNotebook', background=PANEL, borderwidth=0,
                        tabmargins=(self.px(10), self.px(10), self.px(10), 0), **_edges(PANEL))
        pad = (self.px(14), self.px(6))
        style.configure('TNotebook.Tab', background=PANEL, foreground=MUTED, font=self.bold,
                        padding=pad, borderwidth=0, **_edges(PANEL))
        style.map('TNotebook.Tab', padding=[('selected', pad)],  # clam's map makes it shorter
                  background=[('selected', TINT), ('active', DIM)],
                  foreground=[('selected', ACCENT), ('active', BLUE)],
                  lightcolor=[('selected', TINT)], bordercolor=[('selected', TINT)],
                  expand=[('selected', (0, 0, 0, 0))])

    def _clam_sizes(self, style: ttk.Style) -> None:
        """clam draws its check boxes, radio dots and arrows at a size in pixels: on a denser
        screen, they grow with the text instead of shrinking beside it."""
        margin = tuple(self.px(side) for side in (1, 1, 4, 1))  # clam's own, at 96 dpi
        for name in ('TCheckbutton', 'TRadiobutton'):
            style.configure(name, indicatorsize=self.px(11), indicatormargin=margin)
        style.configure('TCombobox', arrowsize=self.px(14))
        style.configure('TScrollbar', arrowsize=self.px(12))  # a thin bar


def _edges(colour: str) -> dict:
    """clam's three border colours, all COLOUR: a flat edge."""
    return {'bordercolor': colour, 'lightcolor': colour, 'darkcolor': colour}


class Card(tk.Canvas):
    """A white card with round corners on the page; its widgets go in `body`."""

    def __init__(self, parent, look: Theme, padding: int = 14) -> None:
        super().__init__(parent, background=BACKGROUND, highlightthickness=0, borderwidth=0)
        self.look = look
        self.radius = look.px(16)
        self.inset = look.px(max(padding, 6))
        self.body = ttk.Frame(self)
        self.window = self.create_window(self.inset, self.inset, window=self.body, anchor='nw')
        self.bind('<Configure>', self._resized)

    def fit(self) -> None:
        """Ask for the room the body needs, its padding included."""
        self.body.update_idletasks()
        self.configure(width=self.body.winfo_reqwidth() + 2 * self.inset,
                       height=self.body.winfo_reqheight() + 2 * self.inset)

    def _resized(self, event) -> None:
        self.delete('card')
        width, height = event.width - 1, event.height - 1
        points = rounded(0, 0, width, height, self.radius)
        self.create_polygon([value for point in points for value in point], fill=PANEL,
                            outline=BORDER, tags=('card',))
        self.tag_lower('card')
        self.itemconfigure(self.window, width=max(1, event.width - 2 * self.inset),
                           height=max(1, event.height - 2 * self.inset))
