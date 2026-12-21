"""An error nobody expected, in a callback of the workbench: the student sees a window."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

if importlib.util.find_spec('tkinter') is None:
    raise unittest.SkipTest('this Python has no tkinter')

from helpers import tk_root

from netlabs import __main__ as program
from netlabs.ui import crash
from netlabs.ui.text import APP, ERRORS

SAMPLES = Path(__file__).resolve().parent.parent / 'labs'


def broken() -> None:
    raise ValueError('panne')


class CrashTest(unittest.TestCase):
    def setUp(self):
        self.root = tk_root()
        self.addCleanup(self.root.destroy)
        crash.watch(self.root)
        self.now = 100.0
        clock = mock.patch.object(crash.time, 'monotonic', lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.console = io.StringIO()

    def fail(self, times: int = 1):
        """Let a callback fail TIMES times; returns the windows shown."""
        with (mock.patch('tkinter.messagebox.showerror') as shown,
                contextlib.redirect_stderr(self.console)):
            for _ in range(times):
                self.root.after(0, broken)
                self.root.update()
        return shown.call_args_list

    def test_the_student_sees_the_error_and_where(self):
        [call] = self.fail()
        title, text = call.args
        self.assertEqual(title, APP)
        self.assertIn('ValueError: panne\ntest_ui_crash.py, ligne ', text)
        self.assertIn('(broken)', text)
        self.assertIn('Traceback', self.console.getvalue())

    def test_an_error_at_every_tick_is_shown_once(self):
        self.assertEqual(len(self.fail(times=5)), 1)
        self.now += 2 * crash.AGAIN
        self.assertEqual(len(self.fail()), 1)  # later: the student did it again

    def test_without_a_console(self):
        with (mock.patch('tkinter.messagebox.showerror') as shown,
                mock.patch('sys.stderr', None)):
            self.root.after(0, broken)
            self.root.update()
        self.assertEqual(shown.call_count, 1)


class ProgramTest(unittest.TestCase):
    """python -m netlabs FILE"""

    def test_a_broken_file_leaves_the_workbench_open(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        data = json.loads((SAMPLES / '01-deux-pc.netlab').read_text(encoding='utf-8'))
        data['devices'][0]['windows'] = True
        path = Path(folder.name) / 'abime.netlab'
        path.write_text(json.dumps(data), encoding='utf-8')
        tk_root().destroy()  # skipped without a screen
        opened = []

        def loop(root, n=0) -> None:
            root.update()
            opened.append(bool(root.winfo_exists()))
            root.destroy()
        with (mock.patch('tkinter.messagebox.showerror') as shown,
                mock.patch('tkinter.Misc.mainloop', loop)):
            self.assertEqual(program.main([str(path)]), 0)
        self.assertEqual(opened, [True])
        name = data['devices'][0]['name']
        self.assertEqual(shown.call_args.args[1], ERRORS['bad-windows'].format(name=name))


if __name__ == '__main__':
    unittest.main()
