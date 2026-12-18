"""An Ubuntu server's window: the terminal's keys (readline's, as bash has them), Up on the
shell's own history, Ctrl+C and sudo, and the settings form. Skipped where Python has no Tk,
or where there is no screen."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

if importlib.util.find_spec('tkinter') is None:
    raise unittest.SkipTest('this Python has no tkinter')

import tkinter

from helpers import tk_root
from test_ui_terminal import Keyboard

from netlabs.ui import theme
from netlabs.ui.app import App
from netlabs.ui.text import LINUX, LINUX_ERRORS, TERMINAL_CLOSED

SAMPLES = Path(__file__).resolve().parent.parent / 'labs'
PROMPT = 'ubuntu@SRV1:~$ '
# the lab's own lines, the programs' errors, and jobs that end (the last: no echo comes back)
REPLIES = ('ls', 'whoami x', '/usr/bin/ip a', 'a | b', 'pnig', 'ip -s a', 'ip rule', 'sudo -l',
           'hostname -f', 'hostname foo', 'ifconfig', 'tracert', 'ping -f 1.1.1.1',
           'tracepath -b 1.1.1.1', 'ping SRV1', 'ping srv', 'ip foo', 'ping -c 1 192.168.1.1',
           'tracepath -n 192.168.2.10', 'ping -c 1 192.168.1.99')


class LinuxWindowTest(unittest.TestCase):
    def setUp(self):
        self.root = tk_root()
        self.addCleanup(self._close)
        self.app = App(self.root, running=False)
        self.app.open_sample(SAMPLES / '11-linux.netlab')
        self.window = self.app.open_device('SRV1')
        self.terminal = self.window.terminal
        self.keys = Keyboard(self.terminal)

    def _close(self):
        try:
            self.root.destroy()
        except tkinter.TclError:
            pass

    def screen(self) -> str:
        return self.terminal.contents()

    def test_the_terminal_opens_logged_in(self):
        self.assertEqual(self.terminal.kind, 'bash')
        self.assertIn('bash', theme.CONSOLE)
        self.assertTrue(self.screen().startswith('To run a command as administrator'))
        self.assertTrue(self.screen().endswith(PROMPT))

    def test_readline_keys(self):
        keys, terminal = self.keys, self.terminal
        keys.write('ip route show')
        keys.press('w', control=True)
        self.assertEqual(terminal.line, 'ip route ')
        keys.press('a', control=True)
        keys.press('d', control=True)
        self.assertEqual(terminal.line, 'p route ')
        keys.press('f', control=True)
        keys.press('k', control=True)
        self.assertEqual(terminal.line, 'p')
        keys.press('b', control=True)
        keys.press('u', control=True)
        self.assertEqual((terminal.line, terminal.cursor), ('p', 0))
        keys.press('e', control=True)
        keys.press('u', control=True)
        self.assertEqual(terminal.line, '')
        keys.write('whoami')
        keys.press('l', control=True)
        self.assertEqual(self.screen(), PROMPT + 'whoami')

    def test_ctrl_c_drops_the_line_and_stops_sudo(self):
        self.keys.write('ip a')
        self.keys.press('c', control=True)
        self.assertTrue(self.screen().endswith(PROMPT + 'ip a^C\n' + PROMPT))
        self.keys.enter('sudo whoami')
        self.keys.write('secret')
        self.assertTrue(self.screen().endswith('[sudo] password for ubuntu: '))
        self.keys.press('c', control=True)
        self.assertTrue(self.screen().endswith(
            '[sudo] password for ubuntu: \nsudo: a password is required\n' + PROMPT))

    def test_one_line_per_line(self):
        self.keys.enter('whoami')
        self.keys.enter('')
        self.keys.enter('sudo whoami')
        self.keys.enter('bad')
        self.assertTrue(self.screen().endswith(
            PROMPT + 'whoami\nubuntu\n' + PROMPT + '\n' + PROMPT + 'sudo whoami\n'
            '[sudo] password for ubuntu: \nSorry, try again.\n[sudo] password for ubuntu: '))

    def test_each_reply_ends_where_the_prompt_starts(self):
        """One newline before the prompt; after "0 received", ping's own blank line too."""
        lab = self.app.project.lab
        lab.run(5)
        for line in REPLIES:
            self.keys.enter(line)
            for _ in range(200):
                if self.terminal.job is None:
                    break
                lab.run(0.25)
                self.terminal.poll()
            screen = self.screen()
            self.assertTrue(screen.endswith('\n' + PROMPT), line)
            blank = screen.endswith('\n\n' + PROMPT)
            self.assertEqual(blank, line == REPLIES[-1], screen[-200:])

    def test_ctrl_c_stops_ping(self):
        self.keys.enter('ping 127.0.0.1')
        self.app.project.lab.run(2.5)
        self.terminal.poll()
        self.keys.press('c', control=True)
        screen = self.screen()
        self.assertIn('\n^C\n--- 127.0.0.1 ping statistics ---\n', screen)
        self.assertTrue(screen.endswith(' ms\n' + PROMPT), screen[-80:])

    def test_up_recalls_the_shell_s_own_history(self):
        keys, terminal = self.keys, self.terminal
        keys.enter('hostname')
        keys.enter(' whoami')  # a space first: bash does not keep it
        keys.press('Up')
        self.assertEqual(terminal.line, 'hostname')
        keys.press('u', control=True)
        keys.enter('sudo -i')
        keys.enter('ubuntu')
        keys.press('Up')
        self.assertEqual(terminal.line, '')  # root's shell has its own, empty
        keys.enter('exit')
        keys.press('Up')
        self.assertEqual(terminal.line, 'sudo -i')

    def test_ctrl_d_logs_out_and_the_session_opens_again(self):
        self.keys.press('d', control=True)
        self.assertFalse(self.terminal.winfo_manager())
        self.window.console.reopen()
        self.assertTrue(self.screen().endswith(PROMPT))
        self.assertIn('exit', TERMINAL_CLOSED)

    def test_the_form_sets_netplan_and_the_account(self):
        window = self.window
        window.tabs.select(window.form)
        form, server = window.form, self.app.project.devices['SRV1']
        self.assertEqual(form.values['address'].get(), '192.168.1.10/24')
        form.values['address'].set('192.168.1.20')
        form.apply()
        self.assertEqual(form.message.cget('text'),
                         LINUX_ERRORS['address'].format(value='192.168.1.20'))
        form.values['address'].set('192.168.1.20/24')
        self.assertTrue(form.apply())
        self.assertEqual(str(server.netplan.address), '192.168.1.20/24')
        form.mode.set('dhcp')
        self.assertTrue(form.apply())
        self.assertTrue(server.netplan.dhcp)
        form.values['user'].set('Root')
        self.assertFalse(form.change_account())
        form.values['user'].set('etudiant')
        form.values['password'].set('secret')
        self.assertTrue(form.change_account())
        self.assertEqual(form.account.cget('text'),
                         LINUX['account_applied'].format(user='etudiant'))
        self.assertTrue(self.screen().endswith('etudiant@SRV1:~$ '))


if __name__ == '__main__':
    unittest.main()
