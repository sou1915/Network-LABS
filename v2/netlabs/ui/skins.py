"""Round corners for ttk, as the Studio has them. Tk draws its buttons, tabs and fields square;
here each is given a picture of a rounded rectangle, drawn by icons.py in the theme's colours,
that ttk stretches to the widget's size while keeping the corners (a nine-slice image)."""

from __future__ import annotations

import base64
import tkinter as tk
from tkinter import ttk

from . import icons
from .icons import Picture, rounded

# Each picture: its corner radius in pixels at 96 dpi, its fill and its 1-pixel edge (None:
# none). Colours in capitals are the theme's (theme.NAMES), the others are the Studio's own.
SKINS = {
    'button': (11, 'DIM', 'BORDER'), 'button-active': (11, 'DIM', 'BLUE'),
    'button-pressed': (11, 'GLOW', 'BLUE'),
    'accent': (11, 'MINT', None), 'accent-active': (11, '#8fffe0', None),
    'plain': (11, 'PANEL', None), 'plain-active': (11, 'DIM', None),
    'plain-chosen': (11, 'TINT', None),
    'chip': (8, 'DIM', None), 'chip-active': (8, 'GLOW', None), 'chip-chosen': (8, 'TINT', None),
    'field': (9, 'PANEL', 'BORDER'), 'field-focus': (9, 'PANEL', 'BLUE'),
    'badge': (7, 'GLOW', None), 'tile': (14, 'GLOW', None), 'card': (12, 'PANEL', 'BORDER'),
    'box': (12, 'CANVAS', 'BORDER'),
}
# Each element: its pictures by state, the first that matches wins; the last is the default.
ELEMENTS = {
    'button': (('disabled', 'button'), ('pressed', 'button-pressed'),
               ('active', 'button-active'), 'button'),
    'accent': (('disabled', 'button'), ('pressed', 'accent-active'),
               ('active', 'accent-active'), 'accent'),
    'plain': (('pressed', 'plain-active'), ('active', 'plain-active'), 'plain'),
    'pill': (('selected', 'plain-chosen'), ('active', 'plain-active'), 'plain'),
    'chip': (('selected', 'chip-chosen'), ('active', 'chip-active'), 'chip'),
    'field': (('focus', 'field-focus'), 'field'),
    'badge': ('badge',), 'tile': ('tile',), 'card': ('card',), 'box': ('box',),
}


def picture(radius: int, fill: str, edge: str | None, line: int) -> bytes:
    """A PNG of a rounded rectangle just big enough to keep its corners when stretched."""
    size = 2 * radius + 2
    shapes = [(rounded(0, 0, size, size, radius), edge or fill)]
    if edge:
        shapes.append((rounded(line, line, size - line, size - line, radius - line), fill))
    return icons.encode(icons.render(Picture((size, size), shapes), size))


class Skins:
    """The pictures of one Tk root, made once and painted again when the theme changes."""

    def __init__(self, root: tk.Misc, px) -> None:
        self.px = px
        self.images = {name: tk.PhotoImage(master=root) for name in SKINS}

    def paint(self, colours: dict[str, str]) -> None:
        """Draw every picture in COLOURS (theme name to colour)."""
        for name, (radius, fill, edge) in SKINS.items():
            data = picture(self.px(radius), colours.get(fill, fill),
                           colours.get(edge, edge) if edge else None, self.px(1))
            self.images[name].configure(data=base64.b64encode(data), format='png')

    def install(self, style: ttk.Style) -> None:
        """The elements, once, and the layouts of the widgets drawn with them."""
        known = set(style.element_names())
        for name, states in ELEMENTS.items():
            element = f'Round.{name}'
            if element in known:
                continue
            *specs, default = states
            radius = SKINS[default][0]
            style.element_create(element, 'image', self.images[default],
                                 *((state, self.images[image]) for state, image in specs),
                                 border=self.px(radius), padding=0, sticky='nsew')
        for widget, element in (('TButton', 'button'), ('Accent.TButton', 'accent'),
                                ('Palette.TButton', 'plain')):
            style.layout(widget, _inside(f'Round.{element}', 'Button'))
        for widget, element in (('Pill.Toolbutton', 'pill'), ('Chip.Toolbutton', 'chip')):
            style.layout(widget, _inside(f'Round.{element}', 'Toolbutton'))
        for widget, element in (('Badge.TLabel', 'badge'), ('Tile.TLabel', 'tile')):
            style.layout(widget, _inside(f'Round.{element}', 'Label'))
        for widget, element in (('Card.TFrame', 'card'), ('Box.TFrame', 'box')):
            style.layout(widget, [(f'Round.{element}', {'sticky': 'nsew'})])
        style.layout('TNotebook.Tab', [('Round.pill', {'sticky': 'nsew', 'children': [
            ('Notebook.padding', {'side': 'top', 'sticky': 'nsew', 'children': [
                ('Notebook.label', {'side': 'top', 'sticky': ''})]})]})])
        style.layout('TEntry', [('Round.field', {'sticky': 'nsew', 'children': [
            ('Entry.padding', {'sticky': 'nsew', 'children': [
                ('Entry.textarea', {'sticky': 'nsew'})]})]})])
        style.layout('TCombobox', [('Round.field', {'sticky': 'nsew', 'children': [
            ('Combobox.downarrow', {'side': 'right', 'sticky': 'ns'}),
            ('Combobox.padding', {'sticky': 'nsew', 'children': [
                ('Combobox.textarea', {'sticky': 'nsew'})]})]})])


def _inside(element: str, kind: str) -> list:
    """A button's or a label's layout: its text, with its padding, on ELEMENT."""
    return [(element, {'sticky': 'nsew', 'children': [
        (f'{kind}.padding', {'sticky': 'nsew', 'children': [
            (f'{kind}.label', {'sticky': 'nsew'})]})]})]
