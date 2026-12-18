"""The lines Up and Down bring back on a console.

Each list keeps the last SIZE lines entered (IOS keeps two: EXEC and configuration). Up goes
back one line, from the newest; Down goes forward again, and past the newest it leaves an
empty line. Typing or entering a line starts again from the newest (forget()).
"""

from __future__ import annotations


class Recall:
    def __init__(self, size: int) -> None:
        self.size = size
        self.lists: dict[str, list[str]] = {}
        self.position: int | None = None  # in the list shown, None: not recalling

    def remember(self, name: str, line: str) -> None:
        lines = self.lists.setdefault(name, [])
        lines.append(line)
        del lines[:-self.size]

    def forget(self) -> None:
        self.position = None

    def older(self, name: str) -> str | None:
        """The line before the one shown, or None (nothing to recall)."""
        lines = self.lists.get(name, [])
        if not lines:
            return None
        position = len(lines) if self.position is None else self.position
        self.position = max(position - 1, 0)
        return lines[self.position]

    def newer(self, name: str) -> str | None:
        """The line after the one shown; '' past the newest; None when not recalling."""
        if self.position is None:
            return None
        lines = self.lists.get(name, [])
        if self.position + 1 >= len(lines):
            self.position = None
            return ''
        self.position += 1
        return lines[self.position]
