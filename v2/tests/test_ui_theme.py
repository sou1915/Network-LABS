"""The light and dark themes: two palettes that match colour for colour, a switch that
recolours what is already shown, and a choice remembered for the next session. Skipped where
Python has no Tk, and the window tests where there is no screen."""

from __future__ import annotations

import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

if importlib.util.find_spec('tkinter') is None:
    raise unittest.SkipTest('this Python has no tkinter')

from netlabs.ui import preferences, theme

SAMPLES = Path(__file__).resolve().parent.parent / 'labs'


class PaletteTest(unittest.TestCase):

    def test_the_palettes_match(self):
        self.assertEqual(theme.LIGHT.keys(), theme.DARK.keys())
        self.assertEqual(theme.LIGHT['PROTOCOLS'].keys(), theme.DARK['PROTOCOLS'].keys())
        pairs = set(zip(theme._colours(theme.LIGHT), theme._colours(theme.DARK)))
        # one colour never turns into two, so the switch can go both ways
        self.assertEqual(len({light for light, dark in pairs}), len(pairs))
        self.assertEqual(len({dark for light, dark in pairs}), len(pairs))
        self.assertEqual(theme.translation('light', 'dark')['#ffffff'], '#131c2d')

    def test_use(self):
        self.addCleanup(theme.use, 'light')
        theme.use('dark')
        self.assertEqual((theme.PANEL, theme.SELECTED), ('#131c2d', '#202e51'))
        self.assertEqual(theme.FIELD['background'], '#0e1626')
        self.assertEqual(theme.PROTOCOLS['DNS'], theme.DARK['PROTOCOLS']['DNS'])
        theme.use('light')
        self.assertEqual((theme.PANEL, theme.FIELD['background']), ('#ffffff', '#f8fbff'))


def colours_left(widget, colours: set[str]) -> list[str]:
    """Where WIDGET or what it holds still shows one of COLOURS."""
    import tkinter
    found = []
    keys = widget.keys()
    for option in theme.OPTIONS:
        if option in keys and str(widget.cget(option)).lower() in colours:
            found.append(f'{widget} {option}')
    if isinstance(widget, tkinter.Text):
        found += [f'{widget} tag {tag}' for tag in widget.tag_names()
                  for option in ('foreground', 'background')
                  if str(widget.tag_cget(tag, option)).lower() in colours]
    if isinstance(widget, tkinter.Canvas):
        for item in widget.find_all():
            for option in ('fill', 'outline'):
                try:
                    if str(widget.itemcget(item, option)).lower() in colours:
                        found.append(f'{widget} item {item} {option}')
                except tkinter.TclError:
                    pass
    for child in widget.winfo_children():
        found += colours_left(child, colours)
    return found


class SwitchTest(unittest.TestCase):

    def setUp(self):
        from helpers import tk_root

        from netlabs.ui.app import App
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patch = mock.patch.dict(os.environ, {
            'NETLABS_SETTINGS': str(Path(folder.name) / 'settings.json')})
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(theme.use, 'light')
        self.root = tk_root()
        self.addCleanup(self._close)
        self.app = App(self.root, running=False)
        self.app.open_sample(SAMPLES / '06-internet.netlab')

    def _close(self):
        import tkinter
        try:
            self.root.destroy()
        except tkinter.TclError:
            pass

    def middle(self, skin: str) -> str:
        """The colour in the middle of one of the round pictures."""
        image = self.app.look.skins.images[skin]
        red, green, blue = image.get(image.width() // 2, image.height() // 2)
        return f'#{red:02x}{green:02x}{blue:02x}'

    def show_everything(self):
        """A device chosen, its window open on its form, and a frame in the simulation."""
        from types import SimpleNamespace
        x, y = self.app.schema.center('R1')
        self.app.schema._press(SimpleNamespace(x=x, y=y))
        self.app.open_device('R1')
        self.app.open_device('PC1')
        self.app.simulation._say_details('…')
        self.root.update_idletasks()

    def test_light_then_dark_then_light(self):
        from tkinter import ttk
        self.show_everything()
        light = set(theme._colours(theme.LIGHT))
        dark = set(theme._colours(theme.DARK))
        self.assertEqual(self.app.look.name, 'light')
        self.assertFalse(self.app.dark.get())
        self.app.header.theme_button.invoke()
        self.assertEqual(self.app.look.name, 'dark')
        self.assertTrue(self.app.dark.get())
        self.assertEqual(self.root.cget('background'), theme.DARK['BACKGROUND'])
        self.assertEqual(self.app.schema.canvas.cget('background'), theme.DARK['CANVAS'])
        self.assertEqual(ttk.Style(self.root).lookup('TButton', 'background'),
                         theme.DARK['PANEL'])  # behind the round corners
        self.assertEqual(self.middle('button'), theme.DARK['DIM'])
        self.assertEqual(colours_left(self.root, light - dark), [])
        self.assertEqual(preferences.load(), {'theme': 'dark'})
        self.app.header.theme_button.invoke()
        self.assertEqual(self.app.look.name, 'light')
        self.assertEqual(colours_left(self.root, dark - light), [])
        self.assertEqual(self.middle('button'), theme.LIGHT['DIM'])
        self.assertEqual(preferences.load(), {'theme': 'light'})

    def test_a_new_window_opens_in_the_chosen_theme(self):
        from helpers import tk_root

        from netlabs.ui.app import App
        from netlabs.ui.header import choose_theme
        self.app.dark.set(True)
        choose_theme(self.app)
        self.root.destroy()
        self.root = tk_root()
        self.app = App(self.root, running=False)
        self.app.open_sample(SAMPLES / '06-internet.netlab')
        self.assertEqual(self.app.look.name, 'dark')
        self.assertTrue(self.app.dark.get())
        self.assertEqual(self.root.cget('background'), theme.DARK['BACKGROUND'])
        self.show_everything()  # made in the dark theme: nothing light in it
        self.assertEqual(colours_left(self.root, set(theme._colours(theme.LIGHT))
                                      - set(theme._colours(theme.DARK))), [])
