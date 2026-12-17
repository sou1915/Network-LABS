"""`?` and Tab on a FortiOS console: the words that may come next, and the word completed.

The descriptions are the ones the FortiOS Administration Guide gives the commands (CLI
basics, Subcommands)."""

from __future__ import annotations

from .schema import SCHEDULES, TABLES
from .session import IN_ENTRY, IN_TABLE, TOP
from .words import expand, split

DESCRIPTIONS = {
    'config': 'Configure object.', 'get': 'Get dynamic and system information.',
    'show': 'Show configuration.', 'diagnose': 'Diagnose facility.',
    'execute': 'Execute static commands.', 'exit': 'Exit the CLI.',
    'edit': 'Create or edit a table value.', 'delete': 'Delete a table value.',
    'purge': 'Clear all table values.', 'move': 'Move an ordered table value.',
    'rename': 'Rename a table entry.', 'clone': 'Make a clone of a table entry.',
    'end': 'Save the configuration and exit the current config command.',
    'abort': 'Exit the command without saving.', 'set': 'Modify the value of a field.',
    'unset': 'Set the field to its default value.',
    'select': 'Clear all of the options except for those specified.',
    'unselect': 'Remove an option from an existing list.',
    'append': 'Add an option to an existing multi-option table value.',
    'clear': 'Clear all the options from a multi-option table value.',
    'next': 'Save changes to the table entry and exit the edit command.',
}
FOLLOWING = {
    'get': ('system', 'router'), 'execute': ('ping', 'ping-options', 'traceroute'),
    'diagnose': ('sniffer', 'debug', 'sys'),
}


def _choices(session, words: list[str]) -> list[str]:
    """The words that may come after WORDS (all of them typed whole)."""
    if session.editing is not None:
        return _in_entry(session, words)
    if session.table is not None:
        if not words:
            return list(IN_TABLE)
        if expand(words[0], IN_TABLE) in ('edit', 'delete') and len(words) == 1:
            return [str(key) for key in session.cmdb.tables[session.table.path]]
        return []
    if not words:
        return list(TOP)
    command = expand(words[0], TOP)
    if command in ('config', 'show'):
        return _paths(words[1:])
    if command in FOLLOWING and len(words) == 1:
        return list(FOLLOWING[command])
    return []


def _paths(words: list[str]) -> list[str]:
    index = len(words)
    found = set()
    for path in TABLES:
        parts = path.split()
        if len(parts) > index and all(expand(w, (p,)) for w, p in zip(words, parts)):
            found.add(parts[index])
    return sorted(found)


def _in_entry(session, words: list[str]) -> list[str]:
    table = session.editing.table
    if not words:
        return list(IN_ENTRY)
    command = expand(words[0], IN_ENTRY)
    if command not in ('set', 'unset', 'append', 'select', 'unselect', 'clear'):
        return []
    names = [spec.name for spec in table.fields if not spec.hidden]
    if len(words) == 1:
        return names
    spec = table.field(expand(words[1], names) or '')
    if spec is None or command in ('unset', 'clear'):
        return []
    if spec.kind in ('option', 'options'):
        return list(spec.choices)
    if spec.kind == 'names':
        return _objects(session, spec.refers, table.path)
    return []


def _objects(session, kind: str, path: str) -> list[str]:
    cmdb = session.cmdb
    if kind == 'interface':
        names = list(cmdb.tables['system interface'])
        return names + (['any'] if path == 'firewall policy' else [])
    if kind == 'address':
        return list(cmdb.tables['firewall address']) + list(cmdb.tables['firewall addrgrp'])
    if kind == 'service':
        return list(cmdb.tables['firewall service custom']) + \
            list(cmdb.tables['firewall service group'])
    if kind == 'schedule':
        return list(SCHEDULES)
    return []


def _split(line: str) -> tuple[list[str], str]:
    """The whole words of LINE, and the word being typed ('' after a space)."""
    words = split(line)
    if not line or line[-1].isspace():
        return words, ''
    return words[:-1], words[-1] if words else ''


def help_text(session, line: str) -> str:
    if session.stage != 'cli':
        return ''
    words, partial = _split(line)
    choices = [c for c in _choices(session, words) if c.startswith(partial)]
    if not choices:
        if session.editing is not None and len(words) >= 2:
            return _value_hint(session, words)
        return 'command parse error before \'?\''
    width = max(len(choice) for choice in choices) + 4
    return '\n'.join(f'{choice:<{width}}{DESCRIPTIONS.get(choice, "")}'.rstrip()
                     for choice in choices)


def _value_hint(session, words: list[str]) -> str:
    table = session.editing.table
    spec = table.field(expand(words[1], [f.name for f in table.fields]) or '')
    if spec is None:
        return 'command parse error before \'?\''
    hints = {'string': '<string>', 'integer': f'<{spec.low}-{spec.high}>',
             'ip': '<class_ip>', 'ipmask': '<class_ip&net_netmask>',
             'classnet': '<class_ip&net_netmask>', 'ports': '<port-range>'}
    return hints.get(spec.kind, '<value>')


def complete(session, line: str) -> str:
    """LINE with its last word completed, when only one word fits."""
    if session.stage != 'cli':
        return line
    words, partial = _split(line)
    if not partial:
        return line
    choices = [c for c in _choices(session, words) if c.startswith(partial)]
    if len(choices) != 1:
        return line
    return line[:len(line) - len(partial)] + choices[0] + ' '

