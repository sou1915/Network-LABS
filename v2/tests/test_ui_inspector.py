"""The side panel that shows the device chosen on the diagram: its model, its interfaces with
their cable and address, and the buttons to its console and settings. Skipped where Python has
no Tk, or where there is no screen."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path
from types import SimpleNamespace

if importlib.util.find_spec('tkinter') is None:
    raise unittest.SkipTest('this Python has no tkinter')

import tkinter
from tkinter import ttk

from helpers import tk_root

from netlabs.ui import theme
from netlabs.ui.app import App
from netlabs.ui.text import INSPECTOR

SAMPLES = Path(__file__).resolve().parent.parent / 'labs'


def texts(widget) -> list[str]:
    """The text of every label under WIDGET, in the order they were made."""
    found = []
    for child in widget.winfo_children():
        if isinstance(child, (ttk.Label, tkinter.Label, ttk.Button)):
            found.append(str(child.cget('text')))
        found.extend(texts(child))
    return found


class InspectorTest(unittest.TestCase):

    def setUp(self):
        self.root = tk_root()
        self.addCleanup(self._close)
        self.app = App(self.root, running=False)
        self.app.open_sample(SAMPLES / '03-vlans-et-routeur.netlab')
        self.inspector = self.app.inspector

    def _close(self):
        try:
            self.root.destroy()
        except tkinter.TclError:
            pass

    def choose(self, name: str) -> None:
        x, y = self.app.schema.center(name)
        self.app.schema._press(SimpleNamespace(x=x, y=y))

    def test_nothing_chosen(self):
        self.assertEqual(texts(self.inspector), [INSPECTOR['empty']])

    def test_a_router(self):
        self.choose('R1')
        self.assertEqual(self.app.side.select(), str(self.inspector))
        shown = texts(self.inspector)
        self.assertEqual(shown[:4], ['', 'R1', 'Routeur Cisco 2911', 'Cisco IOS'])
        self.assertIn(INSPECTOR['console'], shown)
        self.assertIn(INSPECTOR['interfaces'], shown)
        cabled = shown.index('Gi0/0')
        self.assertEqual(shown[cabled - 1:cabled + 3],
                         ['●', 'Gi0/0', 'SW1 Gi0/1',
                          'Gi0/0.10  192.168.10.1/24\nGi0/0.20  192.168.20.1/24'])
        self.assertEqual(shown[-1], INSPECTOR['others'].format(count=2))

    def test_one_free_port(self):
        self.app.open_sample(SAMPLES / '06-internet.netlab')
        self.choose('R1')
        shown = texts(self.inspector)
        self.assertIn('203.0.113.2/24', shown)
        self.assertEqual(shown[-1], '1 autre port sans câble')

    def test_lights_and_addresses_follow_the_lab(self):
        self.choose('PC1')
        lab = self.app.project.lab
        before = texts(self.inspector)
        self.assertIn('SW1 Fa0/1', before)
        lab.run(40)  # the ports come up, and the PC keeps its fixed address
        self.app.poll()
        lights = [child.cget('foreground') for card in self.inspector.winfo_children()
                  for child in card.winfo_children() if isinstance(child, tkinter.Label)]
        self.assertEqual(lights, [theme.UP])
        self.assertIn('192.168.10.10/24', texts(self.inspector))

    def test_the_simulation_tab_stays_in_front(self):
        self.app.side.select(self.app.simulation)
        self.choose('SW1')
        self.assertEqual(self.app.side.select(), str(self.app.simulation))
        self.assertIn('SW1', texts(self.inspector))  # filled all the same

    def test_buttons_open_the_device_window(self):
        self.choose('R1')
        console = next(child for frame in self.inspector.winfo_children()
                       for child in frame.winfo_children()
                       if isinstance(child, ttk.Button)
                       and child.cget('text') == INSPECTOR['console'])
        console.invoke()
        window = self.app.windows['R1']
        self.assertEqual(window.tabs.select(), str(window.console))
