"""An error nobody expected, in a callback of the workbench: the student sees a window."""

from __future__ import annotations

import contextlib
import faulthandler
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

if importlib.util.find_spec('tkinter') is None:
    raise unittest.SkipTest('this Python has no tkinter')

import tkinter

from helpers import tk_root

from netlabs import __main__ as program
from netlabs.ui import crash
from netlabs.ui.text import APP, ERRORS

SAMPLES = Path(__file__).resolve().parent.parent / 'labs'
LIMIT = 20_000  # ms: the program ends by then, whatever happens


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


# The first window is gone, its memory used again, and macOS checks the application's menu:
# it asks NSApp whether each item is enabled, and NSApp asks the first Tk interpreter.
MENUS = """
import gc
import ctypes
import ctypes.util

from helpers import tk_root

objc = ctypes.CDLL(ctypes.util.find_library('objc'))
objc.objc_getClass.restype = objc.sel_registerName.restype = ctypes.c_void_p


def send(target, message, *numbers):
    kind = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                            *[ctypes.c_long] * len(numbers))
    name = ctypes.c_void_p(objc.sel_registerName(message.encode()))
    answer = kind(('objc_msgSend', objc))(ctypes.c_void_p(target), name, *numbers)
    return answer


first, second = tk_root(), tk_root()
second.update()
first.destroy()
del first
gc.collect()
for size in (1000, 2000, 4000, 8000, 16000):
    for number in range(100):
        second.tk.eval(f'set filler({size},{number}) [string repeat U {size}]')
app = send(objc.objc_getClass(b'NSApplication'), 'sharedApplication')
menu = send(send(send(app, 'mainMenu'), 'itemAtIndex:', 0), 'submenu')
count = send(menu, 'numberOfItems')
assert count
for index in range(count):
    send(app, 'validateUserInterfaceItem:', send(menu, 'itemAtIndex:', index))
print('done')
"""


@unittest.skipUnless(sys.platform == 'darwin', 'the menus of macOS')
class MacMenuTest(unittest.TestCase):
    def test_the_menus_outlive_the_first_window(self):
        """In a process of its own: what it looks for is a crash of Python."""
        tk_root().destroy()  # skipped without a screen
        tests = Path(__file__).resolve().parent
        paths = os.pathsep.join((str(tests.parent), str(tests)))
        done = subprocess.run([sys.executable, '-X', 'faulthandler', '-c', MENUS],
                              env={**os.environ, 'PYTHONPATH': paths}, capture_output=True,
                              text=True, timeout=60)
        self.assertEqual((done.returncode, done.stdout), (0, 'done\n'), done.stderr)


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
        mainloop = tkinter.Misc.mainloop

        def loop(root, n=0) -> None:
            """The real event loop: update() would not return where a tick takes over 20 ms."""
            root.after(LIMIT, root.destroy)
            mainloop(root, n)

        def told(title, text, parent) -> None:
            parent.after(50, look, parent)

        def look(root) -> None:
            opened.append(bool(root.winfo_exists()))
            root.destroy()
        # stuck where no timer runs: say where, instead of holding the whole run
        faulthandler.dump_traceback_later(3 * LIMIT // 1000, exit=True, file=sys.__stderr__)
        self.addCleanup(faulthandler.cancel_dump_traceback_later)
        with (mock.patch('tkinter.messagebox.showerror', side_effect=told) as shown,
                mock.patch('tkinter.Misc.mainloop', loop)):
            self.assertEqual(program.main([str(path)]), 0)
        self.assertEqual(opened, [True])
        name = data['devices'][0]['name']
        self.assertEqual(shown.call_args.args[1], ERRORS['bad-windows'].format(name=name))


if __name__ == '__main__':
    unittest.main()
