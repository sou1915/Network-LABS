"""The « what to do next » card: add, cable, start, test, from the project's state, with a link that does the step."""
import os
import unittest
from unittest.mock import patch

from network_labs.appliances.ui_guide import next_step


def graph(nodes, links=()):
    return {'name': 'lab', 'nodes': [{'name': name, 'role': role, 'interfaces': {'eth0': address}}
                                     for name, role, address in nodes], 'links': [list(link) for link in links]}


PC_SW = graph([('SW1', 'switch', ''), ('PC1', 'host', '192.168.1.10/24')], [(('SW1', 'eth0'), ('PC1', 'eth0'))])


class NextStepTest(unittest.TestCase):
    def test_add_then_cable_then_start(self):
        self.assertEqual(next_step(graph([]), {})[0::2], (0, None))
        step, sentence, action = next_step(graph([('PC1', 'host', '')]), {})
        self.assertEqual((step, action), (0, None))
        self.assertIn('deuxième', sentence)
        step, sentence, action = next_step(graph([('SW1', 'switch', ''), ('PC1', 'host', '')]), {})
        self.assertEqual((step, action[0]), (1, 'cable'))
        self.assertIn('SW1', sentence)  # the device still without a cable
        self.assertEqual(next_step(PC_SW, {})[0::2], (2, ('start', 'Démarrer')))
        self.assertEqual(next_step(PC_SW, {'PC1': {'status': 'stopped'}})[0], 2)

    def test_model_mode_needs_no_start(self):
        self.assertEqual(next_step(PC_SW, {}, model=True)[2][0], 'simulate')

    def test_a_ping_needs_addresses_first(self):
        bare = graph([('SW1', 'switch', ''), ('PC1', 'host', ''), ('PC2', 'host', '')],
                     [(('SW1', 'eth0'), ('PC1', 'eth0')), (('SW1', 'eth1'), ('PC2', 'eth0'))])
        running = {'SW1': {'status': 'running'}}
        step, sentence, action = next_step(bare, running)
        self.assertEqual((step, action), (3, ('terminal', 'Terminal de PC1', 'PC1')))
        self.assertIn('192.168.1.10/24', sentence)
        self.assertIn('192.168.1.11/24', next_step(bare, running, dhcp={'PC1'})[1])  # PC1 asks a DHCP server: PC2's turn
        self.assertEqual(next_step(bare, running, dhcp={'PC1', 'PC2'})[2][0], 'simulate')

    def test_test_then_go_further(self):
        running = {'PC1': {'status': 'running'}}
        self.assertEqual(next_step(PC_SW, running)[2][0], 'simulate')
        self.assertEqual(next_step(PC_SW, running, tested=True)[0::2], (4, ('missions', 'Scénarios')))


@unittest.skipUnless(os.environ.get('DISPLAY'), 'GUI requires X display')
class GuideCardTest(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        from network_labs.__main__ import App
        self.root = tk.Tk()
        self.root.geometry('1400x900')
        self.window = App(self.root).open_native_lab()
        self.root.update()

    def tearDown(self):
        self.root.destroy()

    def test_the_card_follows_the_lab_and_its_link_does_the_step(self):
        from network_labs.appliances import microvm
        window, guide = self.window, self.window.guide
        self.assertEqual((guide.step, guide.card.winfo_manager()), (0, 'place'))  # a blank project: add a device
        window.load_spec(microvm.router_on_a_stick_example('/k', '/d'))
        self.root.update()
        self.assertEqual(guide.step, 2)
        with patch.object(window, 'launch') as launch:
            guide.act()
        launch.assert_called_once_with('start')
        window.draw(window.graph, {n['name']: {'status': 'running'} for n in window.graph['nodes']})
        self.assertEqual((guide.step, guide.action[0]), (3, 'simulate'))
        guide.act()  # the ping simulation, in the panel under the canvas: the card steps aside
        self.root.update()
        self.assertTrue(window.console_dock.shown())
        self.assertEqual(guide.card.winfo_manager(), '')
        window.console_dock.close_all()
        self.root.update()
        self.assertEqual((guide.step, guide.card.winfo_manager()), (4, 'place'))
        left, top = guide.corner(window.canvas)  # fit_view keeps the lab clear of it
        self.assertLess(left, window.canvas.winfo_width())
        self.assertLess(top, window.canvas.winfo_height())
        guide.put_away()
        self.assertEqual((guide.card.winfo_manager(), guide.corner(window.canvas)), ('', None))
        guide.shown.set(True)  # the gear menu's « Guide pas à pas »
        guide.refresh()
        self.assertEqual(guide.card.winfo_manager(), 'place')

    def test_a_terminal_opened_to_set_an_address_is_not_the_test(self):
        window, guide = self.window, self.window.guide
        from types import SimpleNamespace
        from network_labs.appliances import progress
        paths = {'missions': {}, 'paths': {'kernel': '/assets/vmlinux', 'disk': '/assets/guest.ext4'}, 'seen': []}
        with patch.object(progress, 'load', return_value=paths):
            window.quick_add('switch')
            window.quick_add('host')
        window.set_edit_mode('cable')
        window.node_pressed(SimpleNamespace(x=0, y=0), 'SW1')
        window.node_pressed(SimpleNamespace(x=0, y=0), 'PC1')
        window.set_edit_mode(None)
        window.draw(window.graph, {'SW1': {'status': 'running'}})
        self.assertEqual(guide.action, ('terminal', 'Terminal de PC1', 'PC1'))
        with patch.object(window, 'open_cli') as open_cli:
            guide.act()
        open_cli.assert_called_once_with('PC1')
        guide.tested_now()
        self.assertFalse(guide.tested)


if __name__ == '__main__':
    unittest.main()
