"""Reading a typed line against a command tree: abbreviations, values, `?` help and Tab.

The rules are the ones Cisco IOS made common: a keyword may be shortened to any
start that names only it, values are checked as they are read, and an error
points at the word where reading stopped.

Where a tree has `...` (words a real device takes but the lab does not simulate), `?` and
Tab add MORE to what they list, for the session to say so in its own words.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from ipaddress import IPv4Address
from typing import Protocol

from .grammar import MORE, Node, is_ipv4

_WORD = re.compile(r'\S+')
_TYPE = re.compile(r'([A-Za-z][A-Za-z-]*)(.*)')


class Interfaces(Protocol):
    """What a device tells the parser about its interface names."""

    def types(self) -> list[tuple[str, str]]:
        """(type, help) pairs, as `interface ?` lists them."""

    def resolve(self, kind: str, number: str) -> str | None:
        """The full name of interface KIND NUMBER, or None if the device has none."""

    def numbers(self, kind: str) -> tuple[str, str]:
        """What `?` shows after a type: ('<0-0>', 'GigabitEthernet interface number')."""


class CliError(Exception):
    """A line the tree does not take: 'invalid' (with the position of the faulty word),
    'incomplete' or 'ambiguous'."""

    def __init__(self, kind: str, position: int = 0) -> None:
        super().__init__(kind)
        self.kind = kind
        self.position = position


@dataclass
class Parsed:
    """A line read against a tree."""

    node: Node
    keywords: list[str] = field(default_factory=list)
    values: list = field(default_factory=list)
    args: dict = field(default_factory=dict)
    waiting_number: str | None = None  # an interface type typed without its number
    line: str = ''
    starts: list[int] = field(default_factory=list)  # where each token read starts in LINE
    words: list[str] = field(default_factory=list)  # each token read, keywords in full


def parse(root: Node, line: str, names: Interfaces | None = None) -> Parsed:
    """The command LINE names; raises CliError when the tree does not take it."""
    parsed = _walk(root, line, names)
    if parsed.waiting_number is not None or parsed.node.action is None:
        raise CliError('incomplete', len(line.rstrip()))
    parsed.line = line
    return parsed


def help_rows(root: Node, line: str, names: Interfaces | None = None) -> list[tuple[str, str]]:
    """What `?` lists after LINE (which ends with a space or is empty)."""
    parsed = _walk(root, line, names)
    if parsed.waiting_number is not None:
        return [names.numbers(parsed.waiting_number)]
    node = parsed.node
    if node.token == MORE:
        return [(MORE, '')]  # the lab knows nothing of what follows
    values, keywords = [], []
    for child in node.children:
        if child.token == MORE:
            continue
        if child.token == 'INTERFACE':
            keywords += names.types()
        elif child.is_keyword:
            keywords.append((child.token, child.help))
        else:
            values.append((child.shown, child.help))
    rows = sorted(values + keywords, key=lambda row: row[0])  # IOS sorts by character code
    if node.action is not None:
        rows.append(('<cr>', ''))
    if node.child(MORE) is not None:
        rows.append((MORE, ''))  # the real device lists more
    return rows


def completions(root: Node, line: str, names: Interfaces | None = None) -> list[str]:
    """The keywords that complete the last, unfinished word of LINE."""
    start = _last_word_start(line)
    partial = line[start:].lower()
    parsed = _walk(root, line[:start], names)
    if parsed.waiting_number is not None:
        return []
    found = []
    for child in parsed.node.children:
        if child.token == 'INTERFACE':
            found += [kind for kind, _ in names.types() if kind.lower().startswith(partial)]
        elif child.is_keyword and child.token.lower().startswith(partial):
            found.append(child.token)
    more = parsed.node.token == MORE or parsed.node.child(MORE) is not None
    return sorted(found) + ([MORE] if more else [])


def complete(root: Node, line: str, names: Interfaces | None = None) -> str:
    """LINE with its last word completed by Tab, when only one keyword fits."""
    if not line or line[-1].isspace():
        return line
    try:
        options = [word for word in completions(root, line, names) if word != MORE]
    except CliError:
        return line
    if len(options) != 1:
        return line
    word = options[0]
    space = '' if word[:1].isupper() else ' '  # an interface type is followed by its number
    return line[:_last_word_start(line)] + word + space


def _last_word_start(line: str) -> int:
    stripped = line.rstrip()
    if len(stripped) != len(line):
        return len(line)
    return max(stripped.rfind(' '), stripped.rfind('\t')) + 1


def _walk(root: Node, line: str, names: Interfaces | None) -> Parsed:
    words = [(match.group(), match.start()) for match in _WORD.finditer(line)]
    parsed = Parsed(root)
    index = 0
    while index < len(words):
        word, start = words[index]
        if parsed.waiting_number is not None:
            raise CliError('invalid', start)
        child, used, value = _step(parsed.node, words, index, names)
        if child is None:
            raise CliError('invalid', start)
        if child.token in ('LINE', MORE):
            value = line[start:].strip()
            used = len(words) - index
        parsed.starts.append(start)
        typed = ' '.join(text for text, _ in words[index:index + used])
        parsed.words.append(child.token if child.is_keyword else typed)
        if child.is_keyword:
            parsed.keywords.append(child.token)
        else:
            parsed.values.append(value)
        if child.name:
            parsed.args[child.name] = value  # a named keyword gives its own word
        if child.token == 'INTERFACE' and isinstance(value, tuple):
            parsed.waiting_number = value[0]  # a type with no number yet
            parsed.values.pop()
        parsed.node = child
        index += used
    return parsed


def _step(node: Node, words, index: int, names: Interfaces | None):
    word, start = words[index]
    low = word.lower()
    keywords = [c for c in node.children if c.is_keyword and c.token.lower().startswith(low)]
    exact = [c for c in keywords if c.token.lower() == low]
    if exact or len(keywords) == 1:
        chosen = (exact or keywords)[0]
        return chosen, 1, chosen.token
    if len(keywords) > 1:
        raise CliError('ambiguous', start)
    for child in node.children:
        if child.token == 'INTERFACE' and names is not None:
            found = _interface(names, words, index)
            if found is not None:
                return child, found[0], found[1]
        elif not child.is_keyword and child.token != MORE and child.accepts(word):
            return child, 1, _value(child, word)
    more = node.child(MORE)  # last: what nothing else takes
    return (more, 1, word) if more is not None else (None, 0, None)


def _value(node: Node, word: str):
    if node.token == 'A.B.C.D' or (node.token == 'HOST' and is_ipv4(word)):
        return IPv4Address(word)
    if node.token.startswith('<'):
        return int(word)
    return word


def _interface(names: Interfaces, words, index: int):
    """(words used, full name), or (1, (type,)) for a type still waiting for its number."""
    word, start = words[index]
    match = _TYPE.fullmatch(word)
    if match is None:
        return None
    typed, number = match[1].lower(), match[2]
    kinds = [kind for kind, _ in names.types() if kind.lower().startswith(typed)]
    exact = [kind for kind in kinds if kind.lower() == typed]
    if len(kinds) > 1 and not exact:
        raise CliError('ambiguous', start)
    if not kinds:
        return None
    kind = (exact or kinds)[0]
    if number:
        full = names.resolve(kind, number)
        return None if full is None else (1, full)
    if index + 1 == len(words):
        return 1, (kind,)
    full = names.resolve(kind, words[index + 1][0])
    if full is None:
        raise CliError('invalid', words[index + 1][1])
    return 2, full
