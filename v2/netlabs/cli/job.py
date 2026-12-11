"""Output that comes over time, as a ping prints one mark per echo."""

from __future__ import annotations

from typing import Callable


class OutputJob:
    """Text written as lab time passes; `done` once the command has finished."""

    def __init__(self) -> None:
        self._buffer: list[str] = []
        self.done = False
        self.stop: Callable[[], None] | None = None

    def write(self, text: str) -> None:
        self._buffer.append(text)

    def finish(self, text: str = '') -> None:
        self.write(text)
        self.done = True

    def take(self) -> str:
        """The text written since the last call."""
        text = ''.join(self._buffer)
        self._buffer.clear()
        return text

    def abort(self) -> None:
        """Stop the command, as the escape sequence or Ctrl+C does."""
        if self.stop is not None and not self.done:
            self.stop()
