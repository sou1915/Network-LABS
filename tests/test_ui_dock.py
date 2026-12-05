"""Terminals and the simulation open as tabs in a panel under the canvas, not in windows of their own: one tab per
device, the panel folds to its tabs (the device dock comes back) or grows, and it leaves with its last tab."""
import os
import unittest


@unittest.skipUnless(os.environ.get('DISPLAY'), 'GUI requires X display')
class DockTest(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        from network_labs.__main__ import App
        from network_labs.appliances import microvm
        self.root = tk.Tk()
        self.root.geometry('1400x900')
        self.window = App(self.root).open_native_lab()
        self.window.load_spec(microvm.router_on_a_stick_example('/k', '/d'))
        self.root.update()

    def tearDown(self):
        self.root.destroy()

    def test_terminals_and_the_simulation_are_tabs_under_the_canvas(self):
        window, dock = self.window, self.window.console_dock
        self.assertFalse(dock.shown())
        self.assertTrue(window.device_dock.winfo_ismapped())
        r1 = window.open_cli('R1')
        self.root.update()
        self.assertTrue(dock.shown())
        self.assertIs(r1.window.winfo_toplevel(), window.window.winfo_toplevel())  # no window of its own
        self.assertEqual(self.root.winfo_children().count(r1.window), 0)
        self.assertFalse(window.device_dock.winfo_ismapped())  # the canvas keeps its height
        vm1 = window.open_cli('VM1')
        simulation = window.open_simulation('VM1', '198.51.100.10')
        self.root.update()
        self.assertEqual(list(dock.pages), ['cli:R1', 'cli:VM1', 'simulation'])
        self.assertEqual(dock.current, 'simulation')
        self.assertTrue(simulation.window.winfo_ismapped() and not vm1.window.winfo_ismapped())
        self.assertIs(window.open_cli('R1'), r1)  # one tab per device: back to it
        self.root.update()
        self.assertEqual(dock.current, 'cli:R1')
        self.assertTrue(r1.window.winfo_ismapped() and not simulation.window.winfo_ismapped())

        canvas_height = window.canvas.winfo_height()
        dock.pressed('fold')
        self.root.update()
        self.assertEqual(dock.size, 'folded')
        self.assertTrue(window.device_dock.winfo_ismapped())  # folded: the devices are back under the canvas
        self.assertGreater(window.canvas.winfo_height(), canvas_height)
        dock.select('cli:VM1')  # a tab opens the panel again
        self.assertEqual(dock.size, 'normal')
        dock.pressed('tall')
        self.root.update()
        self.assertEqual(dock.size, 'tall')
        self.assertLess(window.canvas.winfo_height(), canvas_height)

        r1.close()  # its × (or exit): the tab goes, the device's terminal can open again
        self.root.update()
        self.assertEqual(list(dock.pages), ['cli:VM1', 'simulation'])
        self.assertNotIn('R1', window.cli_windows)
        dock.close_all()
        self.root.update()
        self.assertFalse(dock.shown())
        self.assertEqual(len(window.content.panes()), 1)
        self.assertTrue(window.device_dock.winfo_ismapped())
        self.assertIsNot(window.open_simulation(), simulation)  # closed with the panel: a new one

    def test_the_panel_sits_above_the_lab_log(self):
        window, dock = self.window, self.window.console_dock
        window.choose_mode('live')
        window.open_cli('VM1')
        self.root.update()
        panes = [str(pane) for pane in window.content.panes()]
        self.assertEqual(panes[1:], [str(dock.frame), str(window.lower)])
        window.choose_mode('design')
        self.root.update()
        self.assertEqual([str(pane) for pane in window.content.panes()][1:], [str(dock.frame)])
        self.assertFalse(window.device_dock.winfo_ismapped())  # the terminal is still open under the canvas

    def test_a_terminal_on_a_json_draft_that_differs_from_the_drawing_says_why(self):
        """The JSON editor changed but not validated: the Terminal button tells why instead of failing silently."""
        import json
        from unittest.mock import patch
        window = self.window
        spec = json.loads(window.editor.get('1.0', 'end'))
        next(n for n in spec['nodes'] if n['name'] == 'VM1')['interfaces']['eth0'] = '192.0.2.99/24'  # valid, not drawn
        window.editor.delete('1.0', 'end')
        window.editor.insert('1.0', json.dumps(spec))
        with patch('tkinter.messagebox.showerror') as shown:
            self.assertIsNone(window.open_cli('VM1'))
        self.assertIn('diffère du dessin', shown.call_args.args[1])
        self.assertFalse(window.console_dock.shown())

    def test_choosing_a_device_no_longer_in_the_drawing_is_ignored(self):
        before = self.window.nodes.selection()
        self.window.choose_node('GONE')  # another project was loaded meanwhile: nothing to select
        self.assertEqual(self.window.nodes.selection(), before)


if __name__ == '__main__':
    unittest.main()
