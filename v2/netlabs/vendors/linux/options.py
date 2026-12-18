"""Command-line options as GNU getopt reads them for ping and tracepath: `-c 2`, `-c2`, `-nq`,
and options after the target too."""

from __future__ import annotations


class Bad(Exception):
    """An option the lab does not simulate, or a value out of range: the key of the lab's
    sentence and its values."""

    def __init__(self, key: str, **values) -> None:
        super().__init__(key)
        self.key = key
        self.values = values


def getopt(args: list[str], flags: str, valued: str,
           program: str = 'ping') -> tuple[dict[str, object], list[str]]:
    """({option: True or its value}, the other words). FLAGS take no value, VALUED one."""
    options: dict[str, object] = {}
    rest: list[str] = []
    index = 0
    while index < len(args):
        word = args[index]
        index += 1
        if word == '--':
            rest += args[index:]
            break
        if not word.startswith('-') or word == '-':
            rest.append(word)
            continue
        position = 1
        while position < len(word):
            letter = word[position]
            position += 1
            if letter in flags:
                options[letter] = True
            elif letter in valued:
                if position < len(word):
                    value, position = word[position:], len(word)
                elif index < len(args):
                    value, index = args[index], index + 1
                else:
                    raise Bad(f'{program}_option', word=word)
                options[letter] = value
            else:
                raise Bad(f'{program}_option', word=f'-{letter}')
    return options, rest


def number(options: dict, letter: str, kind, low, high, default=None):
    """The value of option LETTER as KIND (int or float), between LOW and HIGH."""
    if letter not in options:
        return default
    text = options[letter]
    try:
        value = kind(text)
    except ValueError:
        raise Bad('option_value', option=letter, value=text, low=low, high=high) from None
    if not low <= value <= high:
        raise Bad('option_value', option=letter, value=text, low=low, high=high)
    return value
