"""Command trees, written the way a device's `?` help shows them.

A tree is text, one token per line, indented by two spaces per level:

    show                Show running system information
      ip                IP information
        route           IP routing table              -> show_ip_route

A line is: the token, two or more spaces, the help text, and `-> handler` when
the command can end there. Tokens are keywords (lower case) or values:
A.B.C.D, WORD, LINE (the rest of the line), <lo-hi> (a number), INTERFACE,
HOST (a host name or an address: `?` shows it as "Hostname or A.B.C.D") and
MASK (a dotted mask or /nn: "/nn or A.B.C.D").
A value can be named for its handler: A.B.C.D=mask; so can a keyword, whose name then
gives the keyword (tcp=protocol). A long line may put its `-> handler` alone on the next
line. A tree built in code may share a node's children between several nodes, where every
path goes on the same way (what follows a source address, whichever way it was typed).

`...` stands for the words a real device takes there and the lab does not
simulate: it takes the rest of the line, like LINE, and `?` says that the
real device offers more choices than the ones listed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from ipaddress import IPv4Address

_LINE = re.compile(r'''
    (?P<indent>\ *)
    (?P<token>\S+)
    (?:\s{2,}(?P<help>.*?))?
    (?:\s*->\s*(?P<action>\w+))?
    \s*$''', re.VERBOSE)
_RANGE = re.compile(r'<(\d+)-(\d+)>')


@dataclass
class Node:
    """One token of a command tree."""

    token: str
    help: str = ''
    name: str | None = None
    action: str | None = None
    children: list[Node] = field(default_factory=list)

    @property
    def is_keyword(self) -> bool:
        return self.token not in VALUES and not _RANGE.fullmatch(self.token)

    def child(self, token: str) -> Node | None:
        for node in self.children:
            if node.token == token:
                return node
        return None

    @property
    def shown(self) -> str:
        """The token as `?` lists it."""
        return SHOWN.get(self.token, self.token)

    def accepts(self, word: str) -> bool:
        """Whether WORD is a value this (non-keyword) node takes."""
        if self.token == 'A.B.C.D':
            return is_ipv4(word)
        if self.token == 'MASK':
            return is_ipv4(word) or (word[:1] == '/' and is_number(word[1:])
                                     and int(word[1:]) <= 32)
        if self.token in ('WORD', 'LINE', 'HOST', MORE):
            return True
        bounds = _RANGE.fullmatch(self.token)
        if bounds:
            return is_number(word) and int(bounds[1]) <= int(word) <= int(bounds[2])
        return False


MORE = '...'  # what a real device takes there, not simulated (see the module's text)
VALUES = ('A.B.C.D', 'WORD', 'LINE', 'INTERFACE', 'HOST', 'MASK', MORE)
SHOWN = {'HOST': 'Hostname or A.B.C.D', 'MASK': '/nn or A.B.C.D'}


def is_number(word: str) -> bool:
    """Whether WORD is digits 0 to 9 only (str.isdigit() also takes ² and ٣)."""
    return word.isascii() and word.isdigit()


def is_ipv4(word: str) -> bool:
    parts = word.split('.')
    if len(parts) != 4 or not all(is_number(part) and len(part) <= 3 for part in parts):
        return False
    try:
        IPv4Address(word)
    except ValueError:
        return False
    return True


def build(*texts: str) -> Node:
    """One tree from several texts (merged where their tokens meet)."""
    root = Node('')
    for text in texts:
        _merge(root, text)
    return root


def _merge(root: Node, text: str) -> None:
    path = [root]
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        if line.strip().startswith('->'):
            path[-1].action = line.strip()[2:].strip()
            continue
        found = _LINE.match(line)
        depth, extra = divmod(len(found['indent']), 2)
        if extra or depth >= len(path):
            raise ValueError(f'command tree line {number}: bad indentation: {line!r}')
        del path[depth + 1:]
        token, _, name = found['token'].partition('=')
        parent = path[depth]
        node = parent.child(token)
        if node is None:
            node = Node(token, found['help'] or '', name or None)
            parent.children.append(node)
        elif found['help']:
            node.help = found['help']
        if found['action']:
            node.action = found['action']
        path.append(node)
