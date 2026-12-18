"""What a Ctrl key does to the line being typed, on an IOS, a FortiOS or a bash console.

IOS: Ctrl+A/E start/end, B/F a character back/forward, P/N history, U/X delete before the
cursor, K after it, W the word before it, Z ends configuration mode.
FortiOS (Administration Guide: CLI basics, Shortcuts and key commands): Ctrl+A/E start/end,
B/F a word back/forward, P/N history, D deletes the current character, C aborts.
bash (readline's emacs keys, bash(1)): Ctrl+A/E start/end, B/F a character back/forward, P/N
history, D deletes the current character (on an empty line: the end of input, a logout),
K after the cursor, U before it, W the word before it, L clears the screen.
"""

from __future__ import annotations

HISTORY = {'p': 'older', 'n': 'newer'}


def control(kind: str, key: str, line: str, cursor: int):
    """Ctrl+KEY on LINE with the cursor at CURSOR: the new (line, cursor), the name of what
    the terminal does ('older', 'newer', 'ctrl_z', 'ctrl_c', 'ctrl_d', 'ctrl_l'), or None."""
    if key in HISTORY:
        return HISTORY[key]
    if kind == 'fortios':
        return _fortios(key, line, cursor)
    if kind == 'bash':
        return _bash(key, line, cursor)
    return _ios(key, line, cursor)


def _ios(key: str, line: str, cursor: int):
    moves = {'a': 0, 'e': len(line), 'b': cursor - 1, 'f': cursor + 1}
    if key in moves:
        return line, min(max(moves[key], 0), len(line))
    if key in ('u', 'x'):
        return line[cursor:], 0
    if key == 'k':
        return line[:cursor], cursor
    if key == 'w':  # the word before the cursor
        start = line[:cursor].rstrip().rfind(' ') + 1
        return line[:start] + line[cursor:], start
    if key == 'z':
        return 'ctrl_z'
    return None


def _fortios(key: str, line: str, cursor: int):
    if key == 'a':
        return line, 0
    if key == 'e':
        return line, len(line)
    if key == 'b':  # to the start of the word before the cursor
        return line, line[:cursor].rstrip().rfind(' ') + 1
    if key == 'f':  # to the end of the word after it
        after = line[cursor:]
        spaces = len(after) - len(after.lstrip())
        return line, cursor + spaces + len(after.lstrip().split(' ', 1)[0])
    if key == 'd':
        return line[:cursor] + line[cursor + 1:], cursor
    if key == 'c':
        return 'ctrl_c'
    return None


def _bash(key: str, line: str, cursor: int):
    if key == 'd':
        return 'ctrl_d' if not line else (line[:cursor] + line[cursor + 1:], cursor)
    if key == 'l':
        return 'ctrl_l'
    if key in ('u', 'x'):
        return None if key == 'x' else (line[cursor:], 0)
    return None if key == 'z' else _ios(key, line, cursor)
