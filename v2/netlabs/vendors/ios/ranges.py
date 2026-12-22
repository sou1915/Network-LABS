"""`interface range`: one interface mode for several ports (`fa0/1 - 24 , g0/1 - 2`).

The session runs each command typed in this mode on every port of the range, as if it had
been typed in that port's own interface mode.
"""

from __future__ import annotations

import re

from ...cli.grammar import is_number
from ...cli.parser import CliError
from ...cli.reply import fail
from .handlers import command
from .text import lab_line

VIRTUAL = ('Vlan', 'Loopback', 'nve')  # interfaces that are no port
_TOKEN = re.compile(r'[^\s,-]+|[-,]')
_PORT = re.compile(r'([A-Za-z]+)(.*)')
_NUMBER = re.compile(r'(\d+/)?(\d+)')  # 0/1 on a 2911 or a 2960, 1 on a CSR1000V


@command
def interface_range(session, parsed):
    start = parsed.starts[parsed.words.index('range') + 1]
    try:
        ports = read_range(session.system.names, parsed.line[start:])
    except CliError as error:
        error.position += start
        return fail(session.error(error, parsed.line))
    if ports is None:  # VLAN, loopback or nve interfaces
        return fail(lab_line('not_simulated_rest', command=' '.join(parsed.words)))
    session.enter('if-range', tuple(ports))


def read_range(names, text: str) -> list[str] | None:
    """The ports TEXT names, in order; None for a range of VLAN, loopback or nve interfaces,
    which the lab does not simulate. Raises CliError with the position of the faulty word in
    TEXT."""
    tokens = [(match.group(), match.start()) for match in _TOKEN.finditer(text)]
    ports, index = [], 0
    while True:
        kind, slot, first, index = _first_port(names, tokens, index)
        if kind in VIRTUAL:
            return None
        if names.resolve(kind, f'{slot}{first}') is None:
            raise CliError('invalid', tokens[index - 1][1])
        last = first
        if index < len(tokens) and tokens[index][0] == '-':
            word, at = _next(tokens, index + 1)
            if not is_number(word) or int(word) < first:
                raise CliError('invalid', at)
            last, index = int(word), index + 2
        for number in range(first, last + 1):
            name = names.resolve(kind, f'{slot}{number}')
            if name is None:
                raise CliError('invalid', tokens[index - 1][1])
            if name not in ports:
                ports.append(name)
        if index == len(tokens):
            return ports
        if tokens[index][0] != ',':
            raise CliError('invalid', tokens[index][1])
        index += 1


def _first_port(names, tokens, index: int):
    """(type, slot, port, next index) for `fa0/1`, `fa 0/1` or `g1` (slot '')."""
    word, at = _next(tokens, index)
    match = _PORT.fullmatch(word)
    if match is None:
        raise CliError('invalid', at)
    typed, number = match[1].lower(), match[2]
    kinds = [kind for kind in names.kinds() if kind.lower().startswith(typed)]
    exact = [kind for kind in kinds if kind.lower() == typed]
    if len(kinds) > 1 and not exact:
        raise CliError('ambiguous', at)
    if not kinds:
        raise CliError('invalid', at)
    kind = (exact or kinds)[0]
    if not number:
        index += 1
        number, at = _next(tokens, index)
    if kind in VIRTUAL:
        return kind, '', 0, index + 1
    found = _NUMBER.fullmatch(number)
    if found is None:
        raise CliError('invalid', at)
    return kind, found[1] or '', int(found[2]), index + 1


def _next(tokens, index: int):
    if index >= len(tokens):
        raise CliError('incomplete')
    return tokens[index]
