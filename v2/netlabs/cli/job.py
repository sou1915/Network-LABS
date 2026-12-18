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


class Lines:
    """An output job written line by line: each line after the first starts a new one."""

    def __init__(self) -> None:
        self.job = OutputJob()
        self.started = False

    def put(self, line: str) -> None:
        self.job.write(('\n' if self.started else '') + line)
        self.started = True

    def add(self, text: str) -> None:
        """More text on the current line."""
        self.job.write(text)
        self.started = True


class Stream:
    """An output job written as a program writes its output; the newline that ends it is left
    to the terminal, which starts a new line for the prompt."""

    def __init__(self) -> None:
        self.job = OutputJob()
        self._newline = False  # a newline written, not passed on yet

    def write(self, text: str) -> None:
        if not text:
            return
        if self._newline:
            text = '\n' + text
        self._newline = text.endswith('\n')
        self.job.write(text[:-1] if self._newline else text)
