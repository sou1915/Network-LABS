"""An error the workbench did not expect, shown in a window.

Tk only prints what fails in a callback: started without a console (NetworkLABS.pyw, a
shortcut), the workbench would stay silent and the student would not know why.
"""

from __future__ import annotations

import sys
import time
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import messagebox

from .text import APP, DIALOGS

AGAIN = 1.0  # seconds: an error that comes back sooner (at every tick) is not shown again


def watch(root: tk.Tk) -> None:
    """Show each unexpected error of ROOT's callbacks, and print it where there is a console."""
    last: dict[str, float] = {}

    def report(kind, error, trace) -> None:
        if sys.stderr is not None:  # None without a console, on Windows
            traceback.print_exception(kind, error, trace)
        details = describe(kind, error, trace)
        before = last.get(details)
        last[details] = time.monotonic()
        if before is not None and last[details] - before < AGAIN:
            return
        try:
            messagebox.showerror(APP, DIALOGS['crash'].format(details=details), parent=root)
        except tk.TclError:
            pass  # the window is closing
        last[details] = time.monotonic()  # the student read it: count from now
    root.report_callback_exception = report


def describe(kind, error, trace) -> str:
    """The error, then where it happened, in two lines."""
    frame = traceback.extract_tb(trace)[-1]
    text = ''.join(traceback.format_exception_only(kind, error)).strip()
    return f'{text[:300]}\n{Path(frame.filename).name}, ligne {frame.lineno} ({frame.name})'
