"""Colours, fonts and sizes of the workbench."""

from __future__ import annotations

import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

BACKGROUND = '#eef1f5'
PANEL = '#ffffff'
CANVAS = '#fbfcfd'
TEXT = '#1f2933'
MUTED = '#66788a'
BORDER = '#d5dce4'
ACCENT = '#1d6fd1'
SELECTED = '#dbe9fb'
CABLE = '#3a4651'
UP = '#22a447'
DOWN = '#d64545'
ERROR = '#c62828'
SUCCESS = '#2e7d32'
PROTOCOLS = {'ARP': '#e0a100', 'DHCP': '#c2185b', 'DNS': '#6d4c41', 'ICMP': '#7c4dff',
             'OSPF': '#ef6c00', 'UDP': '#00897b', 'VXLAN': '#1565c0'}
DROPPED = '#d64545'

# A console: white on black, as PuTTY or Windows Terminal show it.
CONSOLE = {'ios': ('#111417', '#e6e6e6'), 'windows': ('#0c0c0c', '#cccccc')}
MONOSPACE = ('Cascadia Mono', 'Consolas', 'Menlo', 'DejaVu Sans Mono', 'Liberation Mono',
             'Courier New')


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

    def __init__(self, root: tk.Misc) -> None:
        # canvas drawings are in pixels at 96 dpi; a denser screen draws them bigger
        self.scale = max(1.0, root.winfo_fpixels('1i') / 96)
        families = set(tkfont.families(root))
        mono = next((name for name in MONOSPACE if name in families), 'TkFixedFont')
        base = tkfont.nametofont('TkDefaultFont', root)
        size = abs(base.actual('size'))
        family = base.actual('family')
        self.font = (family, size)
        self.bold = (family, size, 'bold')
        self.small = (family, max(size - 1, 7))
        self.title = (family, size + 3, 'bold')
        self.mono = (mono, size + 1)
        self._style(root)

    def px(self, value: float) -> int:
        """VALUE drawing pixels at 96 dpi, in screen pixels."""
        return round(value * self.scale)

    def _style(self, root: tk.Misc) -> None:
        style = ttk.Style(root)
        if 'clam' in style.theme_names() and sys.platform.startswith('linux'):
            style.theme_use('clam')  # the default Linux theme looks dated
            self._clam_sizes(style)
        root.configure(background=BACKGROUND)
        style.configure('.', font=self.font)
        style.configure('TFrame', background=BACKGROUND)
        style.configure('Panel.TFrame', background=PANEL)
        style.configure('TLabel', background=BACKGROUND, foreground=TEXT)
        style.configure('Panel.TLabel', background=PANEL)
        style.configure('Muted.TLabel', foreground=MUTED, font=self.small)
        style.configure('Title.TLabel', font=self.title)
        style.configure('Heading.TLabel', font=self.bold)
        style.configure('Error.TLabel', foreground=ERROR)
        style.configure('Success.TLabel', foreground=SUCCESS)
        style.configure('TLabelframe', background=BACKGROUND)
        style.configure('TLabelframe.Label', background=BACKGROUND, foreground=TEXT,
                        font=self.bold)
        style.configure('TCheckbutton', background=BACKGROUND)
        style.configure('TRadiobutton', background=BACKGROUND)
        style.configure('Palette.TButton', padding=(4, 4))

    def _clam_sizes(self, style: ttk.Style) -> None:
        """clam draws its check boxes, radio dots and arrows at a size in pixels: on a denser
        screen, they grow with the text instead of shrinking beside it."""
        margin = tuple(self.px(side) for side in (1, 1, 4, 1))  # clam's own, at 96 dpi
        for name in ('TCheckbutton', 'TRadiobutton'):
            style.configure(name, indicatorsize=self.px(10), indicatormargin=margin)
        for name in ('TCombobox', 'TScrollbar'):
            style.configure(name, arrowsize=self.px(14))
