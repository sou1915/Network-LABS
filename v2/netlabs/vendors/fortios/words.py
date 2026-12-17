"""How FortiOS reads a typed line: words, quotes, abbreviations, `| grep`, and its errors."""

from __future__ import annotations

import re

from ...cli.reply import Reply, fail


def split(line: str) -> list[str]:
    """The words of LINE. Quotes keep spaces in a word ("Security Administrator"); a
    backslash keeps the character after it."""
    words: list[str] = []
    word, quote, started, escaped = '', '', False, False
    for char in line:
        if escaped:
            word, escaped = word + char, False
        elif char == '\\':
            escaped, started = True, True
        elif quote:
            if char == quote:
                quote = ''
            else:
                word += char
        elif char in '"\'':
            quote, started = char, True
        elif char.isspace():
            if started:
                words.append(word)
            word, started = '', False
        else:
            word, started = word + char, True
    if started:
        words.append(word)
    return words


def expand(word: str, choices) -> str | None:
    """CHOICES' word that WORD names: itself, or the one it begins (`g sy stat`)."""
    if word in choices:
        return word
    found = [choice for choice in choices if choice.startswith(word)]
    return found[0] if len(found) == 1 else None


def parse_error(word: str) -> Reply:
    """What FortiOS prints for a word it does not take (Administration Guide, CLI error
    codes)."""
    return fail(f"Command parse error before '{word}'\nCommand fail. Return code -61")


def value_error(word: str, missing: bool = False) -> Reply:
    lines = ['entry not found in datasource', ''] if missing else []
    lines.append(f"value parse error before '{word}'")
    lines.append(f'Command fail. Return code {-3 if missing else -651}')
    return fail('\n'.join(lines))


def pipe(line: str) -> tuple[str, list[str] | None]:
    """LINE without its `| grep ...` (outside quotes), and the grep words."""
    quote = ''
    for index, char in enumerate(line):
        if quote:
            quote = '' if char == quote else quote
        elif char in '"\'':
            quote = char
        elif char == '|':
            return line[:index], split(line[index + 1:])
    return line, None


def grep(text: str, words: list[str]) -> str | None:
    """TEXT through `grep [-i] [-v] PATTERN` (None: not a grep this lab knows)."""
    if not words or words[0] != 'grep':
        return None
    flags = 0
    invert = False
    rest = words[1:]
    while rest and rest[0].startswith('-') and rest[0] in ('-i', '-v'):
        flags |= re.IGNORECASE if rest[0] == '-i' else 0
        invert = invert or rest[0] == '-v'
        rest = rest[1:]
    if len(rest) != 1:
        return None
    try:
        pattern = re.compile(rest[0], flags)
    except re.error:
        return None
    lines = [line for line in text.split('\n') if bool(pattern.search(line)) != invert]
    return '\n'.join(lines)
