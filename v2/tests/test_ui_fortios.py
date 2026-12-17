"""A FortiGate's console in the workbench: its window, the first login, ? and Tab, FortiOS's
Ctrl keys and its --More--. Skipped where Python has no Tk, or where there is no screen."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

if importlib.util.find_spec('tkinter') is None:
    raise unittest.SkipTest('this Python has no tkinter')

from helpers import tk_root
from test_ui_terminal import Keyboard

from netlabs.ui import theme
from netlabs.ui.app import App
from netlabs.ui.pager import Pager
from netlabs.ui.terminal import Terminal
from netlabs.ui.text import TABS

SAMPLE = Path(__file__).resolve().parent.parent / 'labs/10-fortigate.netlab'


class FortiConsoleTest(unittest.TestCase):
    def setUp(self):
        self.root = tk_root()
        self.addCleanup(self.root.destroy)
        self.app = App(self.root, running=False)
        self.app.open_sample(SAMPLE)
        self.window = self.app.open_device('FGT1')
        self.console = self.window.terminal
        self.keys = Keyboard(self.console)

    def screen(self) -> str:
        return self.console.contents()

    def login(self) -> None:
        for line in ('admin', '', 'secret', 'secret'):
            self.keys.enter(line)

    def run_lab(self, seconds: float) -> None:
        for _ in range(round(seconds * 10)):
            self.app.project.lab.run(0.1)
            self.console.poll()

    def test_the_window_is_a_console(self):
        self.assertIsNone(self.window.form)
        self.assertEqual([self.window.tabs.tab(tab, 'text') for tab in self.window.tabs.tabs()],
                         [TABS['cli']])
        self.assertEqual(self.console.kind, 'fortios')
        self.assertTrue(self.screen().endswith('FGT1 login: '))
        self.login()
        self.assertIn('Password: \nYou are forced to change your password', self.screen())
        self.assertNotIn('secret', self.screen())
        self.assertTrue(self.screen().endswith('Welcome !\nFGT1 # '))
        self.keys.enter('get system status | grep Hostname')
        self.assertTrue(self.screen().endswith('Hostname: FGT1\nFGT1 # '))

    def test_question_mark_and_tab(self):
        self.login()
        self.keys.write('config sys')
        self.keys.press('Tab')
        self.assertEqual(self.console.line, 'config system ')
        self.keys.press('question', '?')
        self.assertIn('config system ?\ndns\nglobal\ninterface\nFGT1 # config system ',
                      self.screen())

    def test_ctrl_keys(self):
        self.login()
        keys, console = self.keys, self.console
        keys.write('show firewall policy')
        keys.press('b', control=True)
        self.assertEqual(console.cursor, len('show firewall '))
        keys.press('a', control=True)
        keys.press('d', control=True)
        self.assertEqual(console.line, 'how firewall policy')
        keys.press('f', control=True)
        self.assertEqual(console.cursor, len('how'))
        keys.press('e', control=True)
        self.assertEqual(console.cursor, len(console.line))

    def test_ctrl_c_in_config_drops_the_line_and_out_of_it_logs_out(self):
        self.login()
        self.keys.enter('config firewall policy')
        self.keys.write('edit 9')
        self.keys.press('c', control=True)
        self.assertTrue(self.screen().endswith('FGT1 (policy) # edit 9\nFGT1 (policy) # '))
        self.keys.enter('end')
        self.keys.press('c', control=True)
        self.assertTrue(self.screen().endswith('FGT1 # \nFGT1 login: '))
        self.keys.press('Up')
        self.assertEqual(self.console.line, 'end')

    def test_ctrl_c_stops_the_sniffer(self):
        self.login()
        self.keys.enter("diagnose sniffer packet port1 'icmp'")
        self.run_lab(1)
        self.assertIsNotNone(self.console.job)
        self.keys.press('c', control=True)
        self.assertIsNone(self.console.job)
        self.assertTrue(self.screen().endswith(
            '0 packets received by filter\n0 packets dropped by kernel\nFGT1 # '))

    def test_more_keys(self):
        self.login()
        self.keys.enter('show full-configuration')
        self.assertIsNotNone(self.console.pager)
        start = self.screen().rindex('FGT1 # show full-configuration')
        shown = self.screen()[start:].split('\n')[1:]
        self.assertEqual(len(shown), 24)  # 23 lines, then --More--
        self.keys.press('Return')
        self.assertEqual(len(self.screen()[start:].split('\n')[1:]), 25)
        self.keys.write('x')
        self.assertEqual(len(self.screen()[start:].split('\n')[1:]), 48)
        self.keys.write('q')
        self.assertIsNone(self.console.pager)
        self.assertTrue(self.screen().endswith('\nFGT1 # '))


class FortiPagerTest(unittest.TestCase):
    def test_return_q_and_other_keys(self):
        pager = Pager('\n'.join(str(n) for n in range(10)), 4, lambda: None, fortios=True)
        self.assertEqual(pager.first(), '0\n1\n2\n')
        self.assertEqual(pager.key('Return'), '3\n')
        self.assertEqual(pager.key('space'), '4\n5\n6\n')
        self.assertEqual(pager.key('q'), '')
        self.assertTrue(pager.done)


class ConsoleColoursTest(unittest.TestCase):
    def test_a_fortios_session_is_shown_as_fortios(self):
        root = tk_root()
        self.addCleanup(root.destroy)
        from netlabs.lab import Lab
        from netlabs.vendors.fortios.system import FortiosSystem
        lab = Lab()
        system = FortiosSystem(lab.add('fortigate-vm', 'FGT1'))
        console = Terminal(root, system.session(), theme.Theme(root))
        self.assertEqual((console.kind, console.cli), ('fortios', True))


if __name__ == '__main__':
    unittest.main()
