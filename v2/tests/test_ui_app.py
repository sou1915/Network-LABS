"""The main window: placing devices, laying cables, the project file, the clock and simulation
mode. Skipped where Python has no Tk, or where there is no screen."""

from __future__ import annotations

import importlib.util
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

if importlib.util.find_spec('tkinter') is None:
    raise unittest.SkipTest('this Python has no tkinter')

import tkinter
from tkinter import ttk

from helpers import FakeInternet, tk_root

from netlabs.engine.scheduler import SECOND
from netlabs.net import pcap, wire
from netlabs.ui import theme
from netlabs.ui.app import App
from netlabs.ui.text import HINTS, SIMULATION, UNTITLED
from netlabs.world.probes import World

SAMPLES = Path(__file__).resolve().parent.parent / 'labs'


class WorkbenchCase(unittest.TestCase):

    def setUp(self):
        self.root = tk_root()
        self.addCleanup(self._close)
        self.app = App(self.root, running=False)
        self.schema = self.app.schema

    def _close(self):
        try:
            self.root.destroy()
        except tkinter.TclError:
            pass  # the test quit the workbench

    def click(self, x: float, y: float, handler=None) -> None:
        (handler or self.schema._press)(SimpleNamespace(x=x, y=y))

    def hint(self) -> str:
        return self.app.hint.cget('text')


class DiagramTest(WorkbenchCase):

    def test_build_a_lab_with_the_tools(self):
        self.assertEqual(self.hint(), HINTS['empty'])
        for model, x in (('pc', 100), ('pc', 300)):
            self.schema.set_tool('place', model)
            self.assertEqual(self.app.tool.get(), 'place')
            self.click(x * self.app.look.scale, 120 * self.app.look.scale)
        lab = self.app.project.lab
        self.assertEqual(lab.positions, {'PC1': (100, 120), 'PC2': (300, 120)})
        self.assertEqual((self.schema.tool, self.hint()), ('select', HINTS['no-cable']))
        self.schema.set_tool('cable')
        self.schema.cable_to('PC1', 'Ethernet')
        self.assertEqual(self.hint(), HINTS['cable-second'].format(device='PC1', port='Ethernet'))
        self.schema.cable_to('PC2', 'Ethernet')
        self.assertEqual(len(lab.links), 1)
        self.assertEqual((self.app.tool.get(), self.hint()), ('select', HINTS['ready']))
        self.assertTrue(self.root.title().startswith(f'{UNTITLED} * – '))
        lab.run(3)
        self.app.poll()
        lights = [self.schema.canvas.itemcget(item, 'fill') for item in self.schema.items
                  if self.schema.canvas.type(item) == 'oval']
        self.assertEqual(lights, [theme.UP, theme.UP])

    def test_drag_select_and_delete(self):
        pc = self.app.add_device('pc', (100, 100))
        x, y = self.schema.center(pc.name)
        self.click(x, y)
        self.assertEqual(self.schema.selected, ('device', 'PC1'))
        self.click(x + 80, y + 40, self.schema._motion)
        self.click(x + 80, y + 40, self.schema._release)
        scale = self.app.look.scale
        self.assertEqual(self.app.project.lab.positions['PC1'],
                         (round(100 + 80 / scale), round(100 + 40 / scale)))
        with mock.patch('tkinter.messagebox.askyesno', return_value=False):
            self.schema.delete_selected()
        self.assertIn('PC1', self.app.project.devices)
        with mock.patch('tkinter.messagebox.askyesno', return_value=True):
            self.schema.delete_selected()
        self.assertEqual(self.app.project.devices, {})

    def test_a_cable_on_a_taken_port_is_refused(self):
        for model, x in (('pc', 100), ('pc', 300), ('cisco-2960', 200)):
            self.app.add_device(model, (x, 100))
        self.app.plug(('PC1', 'Ethernet'), ('SW1', 'FastEthernet0/1'))
        with mock.patch('tkinter.messagebox.showerror') as error:
            self.app.plug(('PC2', 'Ethernet'), ('SW1', 'FastEthernet0/1'))
        self.assertEqual(error.call_args.args[1],
                         'Le port FastEthernet0/1 de SW1 a déjà un câble.')
        link = next(iter(self.app.project.lab.links))
        self.app.unplug(link)
        self.assertFalse(self.app.project.lab.links)

    def test_rename(self):
        self.app.add_device('pc', (100, 100))
        self.app.add_device('pc', (300, 100))
        window = self.app.open_device('PC1')
        with mock.patch('tkinter.simpledialog.askstring', return_value='Poste'):
            self.app.rename_device('PC1')
        self.assertEqual(list(self.app.project.devices), ['Poste', 'PC2'])
        self.assertIs(self.app.windows['Poste'], window)
        self.assertEqual(window.top.title(), 'Poste – PC')
        with (mock.patch('tkinter.simpledialog.askstring', return_value='PC2'),
              mock.patch('tkinter.messagebox.showerror') as error):
            self.app.rename_device('Poste')
        self.assertEqual(error.call_args.args[1], 'Le nom « PC2 » est déjà pris.')


class ProjectFileTest(WorkbenchCase):
    def test_save_before_title_refresh(self):
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / 'quick.netlab')
            self.app.path = path
            self.app.notes.insert('1.0', 'Dernière consigne')
            self.assertTrue(self.app.save())
            self.assertFalse(self.app.modified)
            self.app.open(path)
            self.assertEqual(self.app.project.notes, 'Dernière consigne')


    def test_save_open_and_changes(self):
        self.app.add_device('pc', (100, 100))
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = str(Path(folder.name) / 'mon-lab.netlab')
        with mock.patch('tkinter.filedialog.asksaveasfilename', return_value=path):
            self.assertTrue(self.app.save())
        self.assertFalse(self.app.modified)
        self.assertTrue(self.root.title().startswith('mon-lab – '))
        self.app.notes.insert('1.0', 'Relier les deux PC.')
        self.assertTrue(self.app.modified)
        with mock.patch('tkinter.messagebox.askyesnocancel', return_value=None):
            self.app.new()  # cancelled
        self.assertIn('PC1', self.app.project.devices)
        with mock.patch('tkinter.messagebox.askyesnocancel', return_value=False):
            self.app.new()  # changes dropped
        self.assertEqual((self.app.project.devices, self.app.path), ({}, None))
        self.app.open(path)
        self.assertEqual((list(self.app.project.devices), self.app.name), (['PC1'], 'mon-lab'))
        self.assertEqual(self.app.notes.get('1.0', 'end-1c'), '')

    def test_a_sample_opens_as_a_new_project(self):
        self.app.open_sample(SAMPLES / '02-deux-reseaux.netlab')
        self.assertEqual((self.app.path, self.app.name), (None, '02-deux-reseaux'))
        self.assertTrue(self.app.notes.get('1.0', 'end-1c'))
        self.assertFalse(self.app.modified)
        self.assertEqual(len(self.app.project.lab.links), 4)

    def test_a_broken_file_is_refused(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / 'abime.netlab'
        path.write_text('{"format": 1,', encoding='utf-8')
        with mock.patch('tkinter.messagebox.showerror') as error:
            self.app.open(str(path))
        self.assertEqual(error.call_args.args[1],
                         'Le fichier est abîmé (JSON invalide à la ligne 1).')
        self.assertEqual(self.app.name, UNTITLED)

    def test_quit(self):
        self.app.add_device('pc', (100, 100))
        with mock.patch('tkinter.messagebox.askyesnocancel', return_value=None):
            self.app.quit()
        self.assertTrue(self.root.winfo_exists())
        with mock.patch('tkinter.messagebox.askyesnocancel', return_value=False):
            self.app.quit()
        with self.assertRaises(tkinter.TclError):
            self.root.winfo_exists()


class ClockTest(WorkbenchCase):

    def test_real_time_and_simulation(self):
        clock = self.app.project.lab.clock
        self.app.wall -= 5  # the window froze: the lab does not jump
        self.app.advance()
        self.assertEqual(clock.now, SECOND // 4)
        self.app.mode.set('simulation')
        self.app._mode_chosen()
        self.assertEqual(self.hint(), HINTS['simulation'])
        self.app.wall -= 5
        self.app.advance()
        self.assertEqual(clock.now, SECOND // 4)

    def test_simulation_steps(self):
        self.app.open_sample(SAMPLES / '01-deux-pc.netlab')
        panel = self.app.simulation
        self.app.mode.set('simulation')
        self.app._mode_chosen()
        self.assertEqual(self.app.side.select(), str(panel))
        window = self.app.open_device('PC1')
        window.terminal.type('ping -n 1 192.168.1.11\n')
        self.app.poll()
        steps = 0
        while panel.step():
            steps += 1
        self.assertEqual(steps, 7)
        self.assertEqual(panel.message.cget('text'), SIMULATION['done'])
        frames = [text for kind, text in panel.shown if kind == 'frame']
        self.assertEqual(frames[0], 'PC1 Ethernet → SW1 Fa0/1 '
                                    'Qui a 192.168.1.11 ? Répondre à 192.168.1.10')
        self.assertEqual(len(frames), 8)
        self.assertEqual(panel.shown[0], ('note', 'PC1 demande sur Ethernet : qui a l’adresse '
                                                  '192.168.1.11 ? (requête ARP envoyée à tous)'))
        self.assertIn('Réponse de 192.168.1.11 : octets=32', window.terminal.contents())
        panel.filters['ARP'].set(False)
        panel._refill()
        self.assertFalse([text for kind, text in panel.shown if 'Qui a' in text])
        self.app.mode.set('realtime')
        self.app._mode_chosen()
        self.assertIsNone(panel.listening)
        self.assertEqual(panel.message.cget('text'), SIMULATION['off'])

    def test_every_control_shows_whole(self):
        """The capture button and every protocol fit in the panel, whatever the fonts."""
        panel = self.app.simulation
        room = int(self.app.side.cget('width')) - 2 * self.app.look.px(8)
        self.assertGreaterEqual(room, self.app.look.px(340))
        for row in panel.rows:
            self.assertLessEqual(row.winfo_reqwidth(), room)
        self.assertEqual(len(panel.rows[1].grid_slaves()), 1 + len(panel.filters))

    def test_the_list_saved_as_a_capture(self):
        self.app.open_sample(SAMPLES / '01-deux-pc.netlab')
        panel = self.app.simulation
        self.app.mode.set('simulation')
        self.app._mode_chosen()
        self.assertEqual(panel.save_capture('unused.pcap'), 0)
        self.assertEqual(panel.message.cget('text'), SIMULATION['nothing_captured'])
        window = self.app.open_device('PC1')
        window.terminal.type('ping -n 1 192.168.1.11\n')
        self.app.poll()
        while panel.step():
            pass
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'ping.pcap'
            self.assertEqual(panel.save_capture(str(path)), 8)
            records = pcap.load(path.read_bytes())
        self.assertEqual(len(records), 8)
        self.assertEqual(wire.decode(records[0][1]).payload.target_ip.exploded, '192.168.1.11')
        self.assertEqual(panel.message.cget('text'), SIMULATION['captured'].format(count=8))

    def test_a_step_waits_for_the_real_internet_without_freezing(self):
        self.app.open_sample(SAMPLES / '06-internet.netlab')
        gate = threading.Event()  # the real Internet answers once the test opens the gate
        self.app.project.devices['Internet'].world = World(FakeInternet(gate=gate))
        panel = self.app.simulation
        self.app.mode.set('simulation')
        self.app._mode_chosen()
        window = self.app.open_device('PC1')
        window.terminal.type('ping -n 2 8.8.8.8\n')  # R1 drops the first: it asks ARP
        self.app.poll()
        waits = 0
        for _ in range(300):
            started = time.monotonic()
            if not panel.step():
                break
            # a step that waited for the answer would freeze until the probe gave up (4 s);
            # the first drawings of a window may take a moment (on Windows)
            self.assertLess(time.monotonic() - started, 2)
            if panel.held is not None:
                waits += 1
                self.assertEqual(panel.message.cget('text'), SIMULATION['internet'])
                gate.set()
                while panel.held is not None and time.monotonic() - started < 5:
                    time.sleep(0.02)
                    self.root.update()
        self.assertEqual(waits, 1)
        self.assertIn('Réponse de 8.8.8.8 : octets=32 temps=12 ms TTL=115',
                      window.terminal.contents())


class ThemeTest(unittest.TestCase):

    def test_boxes_and_arrows_grow_with_the_screen(self):
        root = tk_root()
        self.addCleanup(root.destroy)
        look = theme.Theme(root)
        look.scale = 2.0  # a screen at 192 dpi
        style = ttk.Style(root)
        look._clam_sizes(style)
        self.assertEqual(str(style.lookup('TRadiobutton', 'indicatorsize')), '22')
        self.assertEqual(str(style.lookup('TCheckbutton', 'indicatormargin')), '2 2 8 2')
        self.assertEqual(str(style.lookup('TCombobox', 'arrowsize')), '28')
        self.assertEqual(str(style.lookup('Vertical.TScrollbar', 'arrowsize')), '24')


if __name__ == '__main__':
    unittest.main()
