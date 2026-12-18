"""The console window: line editing, ? and Tab, history, console messages, commands that print
over time. Skipped where Python has no Tk, or where there is no screen."""

from __future__ import annotations

import importlib.util
import unittest
from types import SimpleNamespace

if importlib.util.find_spec('tkinter') is None:
    raise unittest.SkipTest('this Python has no tkinter')

from helpers import tk_root, two_lans

from netlabs.lab import Lab
from netlabs.ui import theme
from netlabs.ui.terminal import Terminal
from netlabs.vendors.ios.system import IosSystem
from netlabs.vendors.windows.system import WindowsSystem

CONTROL = 0x0004
KEYSYMS = {' ': 'space', '?': 'question', '/': 'slash', '.': 'period'}


class Keyboard:
    """Keys pressed in TERMINAL, as Tk reports them."""

    def __init__(self, terminal: Terminal) -> None:
        self.terminal = terminal

    def press(self, keysym: str, char: str = '', control: bool = False) -> None:
        event = SimpleNamespace(keysym=keysym, char=char, state=CONTROL if control else 0)
        self.terminal._key(event)

    def write(self, text: str) -> None:
        for char in text:
            self.press(KEYSYMS.get(char, char), char)

    def enter(self, text: str = '') -> None:
        self.write(text)
        self.press('Return')


class ConsoleCase(unittest.TestCase):
    """PC1 - SW1 - R1 - SW2 - PC2, and a console window on one of them."""

    def open(self, name: str, system_class) -> None:
        self.root = tk_root()
        self.addCleanup(self.root.destroy)
        self.lab = Lab()
        two_lans(self.lab)
        self.lab.run(3)
        self.closed = []
        self.system = system_class(self.lab.devices[name])
        self.console = Terminal(self.root, self.system.session(), theme.Theme(self.root),
                                on_closed=lambda: self.closed.append(True))
        self.keys = Keyboard(self.console)

    def run_lab(self, seconds: float) -> None:
        for _ in range(round(seconds * 10)):
            self.lab.run(0.1)
            self.console.poll()

    def screen(self) -> str:
        return self.console.contents()


class IosConsoleTest(ConsoleCase):

    def setUp(self):
        self.open('R1', IosSystem)

    def test_editing_keys(self):
        keys, console = self.keys, self.console
        keys.write('enabel')
        keys.press('BackSpace')
        keys.press('BackSpace')
        keys.write('le')
        self.assertTrue(self.screen().endswith('Router>enable'))
        keys.press('a', control=True)
        keys.press('k', control=True)
        self.assertEqual(console.line, '')
        keys.write('show ip route')
        keys.press('w', control=True)
        self.assertEqual(console.line, 'show ip ')
        keys.press('Home')
        keys.press('Delete')
        self.assertEqual(console.line, 'how ip ')
        keys.press('e', control=True)
        keys.press('u', control=True)
        self.assertEqual((console.line, self.screen()[-7:]), ('', 'Router>'))

    def test_question_mark_and_tab(self):
        self.keys.write('sh')
        self.keys.press('question', '?')
        self.assertTrue(self.screen().endswith('Router>sh?\nshow  \nRouter>sh'))
        self.keys.write('ow ')
        self.keys.press('question', '?')
        self.assertIn('  ip  ', self.screen())
        self.keys.press('u', control=True)
        self.keys.write('ena')
        self.keys.press('Tab')
        self.assertEqual(self.console.line, 'enable ')

    def test_history_of_each_mode(self):
        keys, console = self.keys, self.console
        for line in ('enable', 'configure terminal', 'interface g0/0', 'description lan'):
            keys.enter(line)
        keys.press('Up')
        self.assertEqual(console.line, 'description lan')
        keys.press('Up')
        keys.press('Up')
        self.assertEqual(console.line, 'interface g0/0')  # the oldest stays
        keys.press('Down')
        keys.press('Down')
        self.assertEqual(console.line, '')
        keys.press('z', control=True)
        self.assertIn('Router(config-if)#^Z\nRouter#', self.screen())
        keys.press('p', control=True)
        self.assertEqual(console.line, 'configure terminal')

    def test_a_password_is_not_shown(self):
        self.console.type('enable\nconfigure terminal\nenable secret cisco\nend\ndisable\n')
        self.keys.enter('enable')
        self.keys.write('cisco')
        self.assertTrue(self.screen().endswith('Router>enable\nPassword: '))
        self.keys.press('Return')
        self.assertTrue(self.screen().endswith('Password: \nRouter#'))
        self.assertNotIn('cisco', self.console.recall.lists['exec'])

    def test_messages_cut_in_where_they_come(self):
        self.console.type('enable\nconfigure terminal\ninterface g0/1\nshutdown\n')
        self.keys.write('desc')
        self.run_lab(3)
        self.assertIn('Router(config-if)#desc\n*Mar  1 00:00:', self.screen())
        self.assertTrue(self.screen().endswith('changed state to down\n'))
        self.keys.enter(' uplink')  # typed below the messages, entered as one line
        self.assertEqual(self.system.settings.descriptions['GigabitEthernet0/1'], 'uplink')

    def test_logging_synchronous_prints_the_line_again(self):
        self.console.type('enable\nconfigure terminal\nline con 0\nlogging synchronous\n'
                          'exit\ninterface g0/1\nshutdown\n')
        self.keys.write('desc')
        self.run_lab(3)
        self.assertTrue(self.screen().endswith('changed state to down\nRouter(config-if)#desc'))
        self.assertEqual(self.console.line, 'desc')

    def test_logging_synchronous_waits_for_the_output(self):
        self.console.type('enable\nconfigure terminal\nline con 0\nlogging synchronous\n'
                          'exit\ninterface g0/1\nshutdown\nend\nping 192.168.1.10\n')
        self.run_lab(12)
        screen = self.screen()
        self.assertLess(screen.index('Success rate is 80 percent'), screen.index('%LINK-5'))
        self.assertIn('(4/5), round-trip min/avg/max = 0/0/0 ms\nRouter#\n*Mar  1 00:00:00.000: '
                      '%LINK-5-CHANGED', screen)
        self.assertTrue(screen.endswith('changed state to down\nRouter#'))

    def test_without_it_messages_cut_the_output(self):
        self.console.type('enable\nconfigure terminal\ninterface g0/1\nshutdown\nend\n'
                          'ping 192.168.1.10\n')
        self.run_lab(12)
        screen = self.screen()
        self.assertLess(screen.index('%LINK-5'), screen.index('Success rate is 80 percent'))

    def test_the_escape_sequence_stops_a_ping(self):
        self.console.type('enable\nping 192.168.2.10\n')
        self.run_lab(1)
        self.keys.write('show')  # ignored while the ping prints
        self.keys.press('asciicircum', control=True)
        self.assertIsNone(self.console.job)
        self.assertTrue(self.screen().endswith('\nSuccess rate is 0 percent (0/0)\nRouter#'))
        self.keys.write('x')  # Ctrl+^ X: the X ends the sequence
        self.keys.write('show')
        self.assertEqual(self.console.line, 'show')

    def test_pasted_lines_wait_for_the_ping(self):
        self.console.type('enable\nping 192.168.1.10\nshow ip interface brief\n')
        self.assertEqual(self.console.typeahead, ['show ip interface brief\n'])
        self.run_lab(12)
        screen = self.screen()
        self.assertLess(screen.index('Success rate'), screen.index('Interface  '))
        self.assertTrue(screen.endswith('Router#'))

    def test_return_starts_a_new_session_after_exit(self):
        self.console.type('enable\nexit\n')
        self.assertIn('Press RETURN to get started.', self.screen())
        self.keys.write('show')
        self.assertEqual(self.console.line, '')
        self.keys.press('Return')
        self.assertTrue(self.screen().endswith('Router>'))


class MoreTest(ConsoleCase):
    """--More-- when an output is longer than the screen (terminal length, 24 lines)."""

    def setUp(self):
        self.open('SW1', IosSystem)
        self.console.type('enable\n')

    def shown(self, command: str = 'Switch#show running-config') -> list[str]:
        """The lines printed after COMMAND."""
        screen = self.screen()
        return screen[screen.rindex(command):].split('\n')[1:]

    def test_space_shows_a_screen_return_a_line(self):
        self.keys.enter('show running-config')
        self.assertEqual(len(self.shown()), 24)  # 23 lines, then --More--
        self.assertEqual(self.shown()[-1], ' --More-- ')
        self.keys.press('Return')
        self.assertEqual(len(self.shown()), 25)
        self.keys.press('space', ' ')
        self.assertEqual(len(self.shown()), 48)
        while self.console.pager is not None:
            self.keys.press('space', ' ')
        self.assertNotIn('--More--', self.screen())  # erased as the output goes on
        self.assertEqual(self.shown()[-2:], ['end', 'Switch#'])
        other = self.system.session()
        other.execute('enable')
        self.assertEqual('\n'.join(self.shown()[:-1]), other.execute('show running-config').text)

    def test_another_key_drops_the_rest(self):
        self.keys.enter('show running-config')
        self.keys.press('Shift_L')  # alone, it is no key for the console
        self.assertIsNotNone(self.console.pager)
        self.keys.write('q')
        self.assertEqual(len(self.shown()), 24)
        self.assertTrue(self.screen().endswith('\nSwitch#'))
        self.keys.enter('show running-config')
        self.keys.press('c', control=True)
        self.assertTrue(self.screen().endswith('\nSwitch#'))

    def test_terminal_length(self):
        self.keys.enter('terminal length 10')
        self.keys.enter('show running-config')
        self.assertEqual(len(self.shown()), 10)
        self.keys.write('q')
        self.keys.enter('terminal length 0')
        self.keys.enter('show running-config')
        self.assertIsNone(self.console.pager)
        self.assertEqual(self.shown()[-2:], ['end', 'Switch#'])
        self.keys.enter('exit')
        self.keys.press('Return')  # a new session: the default length again
        self.assertEqual(self.console.session.page_length, 24)

    def test_help_and_console_messages_wait(self):
        self.console.type('configure terminal\ninterface fa0/2\nshutdown\nend\n')
        self.keys.write('show ')
        self.keys.press('question', '?')
        self.assertTrue(self.screen().endswith('\n --More-- '))
        self.run_lab(1)
        self.assertNotIn('%LINK', self.screen())  # console messages wait for the end
        self.keys.write('q')
        self.assertTrue(self.screen().endswith('\nSwitch#show '))
        self.run_lab(0.1)
        self.assertIn('\nSwitch#show \n*Mar  1 00:00:00.000: %LINK-5-CHANGED', self.screen())

    def test_pasted_lines_wait(self):
        self.console.type('show running-config\nshow clock\n')
        self.assertEqual(self.console.typeahead, ['show clock\n'])
        self.keys.write('q')
        self.assertEqual(self.console.typeahead, [])
        self.assertIn('\nSwitch#show clock\n', self.screen())


class CommandPromptTest(ConsoleCase):

    def setUp(self):
        self.open('PC1', WindowsSystem)

    def test_ctrl_c_stops_a_ping(self):
        self.keys.enter('ping 192.168.2.10')
        self.run_lab(1.5)
        self.keys.press('c', control=True)
        self.assertIsNone(self.console.job)
        self.assertTrue(self.screen().endswith(
            'envoyés = 1, reçus = 0, perdus = 1 (perte 100%),\nControl-C\n^C\n'
            'C:\\Users\\Etudiant>'))

    def test_renew_prints_at_the_end_and_ctrl_c_stops_it(self):
        self.lab.devices['PC1'].use_dhcp()  # no DHCP server on this LAN
        self.keys.enter('ipconfig /renew')
        self.run_lab(5)
        self.assertTrue(self.screen().endswith('>ipconfig /renew\n'))
        self.keys.press('c', control=True)
        self.assertIsNone(self.console.job)
        self.assertTrue(self.screen().endswith('>ipconfig /renew\n^C\nC:\\Users\\Etudiant>'))

    def test_ctrl_c_escape_and_history(self):
        self.keys.enter('ver')
        self.keys.write('dir')
        self.keys.press('c', control=True)
        self.assertTrue(self.screen().endswith('>dir^C\nC:\\Users\\Etudiant>'))
        self.keys.write('ipconfig')
        self.keys.press('Escape')
        self.assertEqual(self.console.line, '')
        self.keys.press('Up')
        self.assertEqual(self.console.line, 'ver')  # a line dropped by Ctrl+C is not kept

    def test_cls_and_exit(self):
        self.keys.enter('ipconfig')
        self.keys.enter('cls')
        self.assertEqual(self.screen(), 'C:\\Users\\Etudiant>')
        self.keys.enter('exit')
        self.assertEqual(self.closed, [True])


if __name__ == '__main__':
    unittest.main()
