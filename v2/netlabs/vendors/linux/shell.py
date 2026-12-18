"""How bash cuts a typed line into words, for the part of its syntax the lab simulates: one
command and its arguments, with quotes ('...', "...") and backslashes.

The rest of the syntax (tubes, redirections, lists, variables, globs, ~, history expansion,
braces, assignments) is refused with the sign that starts it: the lab says it does not
simulate it. A word that starts with # starts a comment, as in an interactive bash
(interactive_comments is on).
"""

from __future__ import annotations

SIGNS = '|&;<>()$`*?[]{}~!'  # unquoted, each starts syntax the lab does not simulate


class Unsupported(Exception):
    """The line uses shell syntax the lab does not simulate, starting with SIGN."""

    def __init__(self, sign: str) -> None:
        super().__init__(sign)
        self.sign = sign


def split(line: str) -> list[str]:
    """The words of LINE. Raises Unsupported."""
    words: list[str] = []
    word: list[str] | None = None  # the word being read (None: between words)
    index = 0
    while index < len(line):
        char = line[index]
        if char in ' \t':
            if word is not None:
                words.append(''.join(word))
                word = None
            index += 1
            continue
        if word is None:
            if char == '#':
                break
            word = []
        if char == "'":
            end = line.find("'", index + 1)
            if end < 0:
                raise Unsupported("'")  # bash would wait for the rest on another line
            word.append(line[index + 1:end])
            index = end + 1
        elif char == '"':
            index = _double(line, index + 1, word)
        elif char == '\\':
            if index + 1 == len(line):
                raise Unsupported('\\')  # a line continued on the next one
            word.append(line[index + 1])
            index += 2
        elif char in SIGNS:
            raise Unsupported(char)
        else:
            word.append(char)
            index += 1
    if word is not None:
        words.append(''.join(word))
    if words and '=' in words[0] and words[0].split('=')[0].isidentifier():
        raise Unsupported('=')  # an assignment (NAME=value)
    return words


def _double(line: str, index: int, word: list[str]) -> int:
    """The text between double quotes from INDEX into WORD; where reading goes on."""
    while index < len(line):
        char = line[index]
        if char == '"':
            return index + 1
        if char in '$`':
            raise Unsupported(char)
        if char == '\\' and index + 1 < len(line) and line[index + 1] in '"\\$`':
            word.append(line[index + 1])
            index += 2
            continue
        if char == '!':
            raise Unsupported(char)  # history expansion works between double quotes too
        word.append(char)
        index += 1
    raise Unsupported('"')
