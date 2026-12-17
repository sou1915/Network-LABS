"""--More--: an output longer than the screen stops after each screenful.

On IOS, Space shows the next screen, Return the next line, and any other key drops the rest
of the output. On FortiOS, Return shows the next line, Q drops the rest, and any other key
shows the next screen (Administration Guide: CLI basics, Screen paging). The session says
how long a screen is (`terminal length`, 0: no stop); a Windows console never stops. Each
line of the output counts as one line of the screen, even a line wider than the window.
"""

from __future__ import annotations

from typing import Callable

MORE = ' --More-- '
SCREEN_KEYS = ('space',)
LINE_KEYS = ('Return', 'KP_Enter')
FORTIOS_QUIT = ('q', 'Q', '')  # '' : a Ctrl key


class Pager:
    """The lines of one output not shown yet, and what comes after them (the prompt)."""

    def __init__(self, text: str, length: int, then: Callable[[], None],
                 fortios: bool = False) -> None:
        self.lines = text.split('\n') if text else []
        self.length = length
        self.then = then
        self.fortios = fortios

    def first(self) -> str:
        """What is shown at once: all of it, or a screen less the line of --More--."""
        return self._take(self._screen() if self.length else len(self.lines))

    def key(self, keysym: str) -> str:
        """What KEYSYM shows at --More--: a screen, a line, or nothing (the rest dropped)."""
        if self.fortios:
            if keysym in LINE_KEYS:
                return self._take(1)
            if keysym in FORTIOS_QUIT:
                self.lines = []
                return ''
            return self._take(self._screen())
        if keysym in SCREEN_KEYS:
            return self._take(self._screen())
        if keysym in LINE_KEYS:
            return self._take(1)
        self.lines = []
        return ''

    @property
    def done(self) -> bool:
        return not self.lines

    def _screen(self) -> int:
        return max(self.length - 1, 1)

    def _take(self, count: int) -> str:
        shown, self.lines = self.lines[:count], self.lines[count:]
        return ''.join(line + '\n' for line in shown)
