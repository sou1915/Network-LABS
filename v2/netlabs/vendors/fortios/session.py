"""One FortiOS console: the login, the prompt, and config/edit/set/next/end.

    FortiGate-VM64-KVM login: admin
    Password:
    FortiGate-VM64-KVM # config firewall policy
    FortiGate-VM64-KVM (policy) # edit 1
    new entry '1' added
    FortiGate-VM64-KVM (1) # set srcintf port2
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass

from ...cli.grammar import is_number
from ...cli.reply import Reply, fail
from . import commands
from .cmdb import Refused
from .schema import INTERFACE, BadValue, Entry, Table, parse
from .show import block, table_lines
from .text import LAB, TEXTS
from .words import expand, grep, parse_error, pipe, split, value_error

SCREEN_LENGTH = 24
TOP = ('config', 'get', 'show', 'diagnose', 'execute', 'exit')
IN_TABLE = ('edit', 'delete', 'purge', 'move', 'rename', 'clone', 'get', 'show', 'end',
            'abort')
IN_ENTRY = ('set', 'unset', 'select', 'unselect', 'append', 'clear', 'get', 'show', 'next',
            'end', 'abort')
FORCED = 'You are forced to change your password, please input a new password.'


@dataclass
class Editing:
    """An entry being edited: a copy, saved by next or end."""

    table: Table
    entry: Entry
    original: object  # its key before the edit (None: a new entry)


class FortiosSession:
    """A console session on a FortiGate."""

    console = 'fortios'  # how the terminal shows it (ui/consoles.py)

    def __init__(self, system, quiet: bool = False) -> None:
        self.system = system
        self.device = system.device
        self.quiet = quiet
        self.stage = 'cli' if quiet else 'login'  # login, password, new, confirm, cli
        self.user = ''
        self.typed = ''  # the new password, until it is confirmed
        self.table: Table | None = None
        self.editing: Editing | None = None
        self.pending_log: list[str] = []
        self.length: int | None = None
        system.sessions.append(self)

    @property
    def cmdb(self):
        return self.system.cmdb

    # ---- what the terminal uses ----

    def prompt(self) -> str:
        hostname = self.device.hostname
        if self.stage == 'login':
            return f'{hostname} login: '
        if self.stage == 'password':
            return 'Password: '
        if self.stage in ('new', 'confirm'):
            return 'New Password:' if self.stage == 'new' else 'Confirm Password:'
        if self.editing is not None and not self.editing.table.single:
            return f'{hostname} ({self.editing.entry.key}) # '
        if self.table is not None:
            return f'{hostname} ({self.table.scope}) # '
        return f'{hostname} # '

    @property
    def hidden(self) -> bool:
        return self.stage in ('password', 'new', 'confirm')

    @property
    def page_length(self) -> int:
        return SCREEN_LENGTH if self.length is None else self.length

    def take_log(self) -> list[str]:
        lines, self.pending_log = self.pending_log, []
        return lines

    def close(self) -> None:
        if self in self.system.sessions:
            self.system.sessions.remove(self)
        self.system.session_closed(self)

    def start(self) -> Reply:
        self.stage = 'cli' if self.quiet else 'login'
        self.table = self.editing = None
        return Reply()

    def ctrl_c(self) -> Reply:
        """Ctrl+C: in config or edit, the typed line is dropped; elsewhere the CLI
        connection closes (Administration Guide: CLI basics), and the console asks for a
        login again."""
        if self.stage == 'cli' and self.table is None:
            self.stage, self.user = 'login', ''
        return Reply()

    def help(self, line: str) -> str:
        from .help import help_text
        return help_text(self, line)

    def complete(self, line: str) -> str:
        from .help import complete
        return complete(self, line)

    # ---- typed lines ----

    def execute(self, line: str) -> Reply:
        if self.stage != 'cli':
            return self._login(line)
        text, grep_words = pipe(line)
        words = split(text)
        if not words:
            return Reply()
        reply = self._run(words)
        if grep_words is not None and not reply.failed and reply.job is None:
            filtered = grep(reply.text, grep_words)
            return parse_error('|') if filtered is None else Reply(filtered)
        return reply

    def _run(self, words: list[str]) -> Reply:
        if self.editing is not None:
            return self._in_entry(words)
        if self.table is not None:
            return self._in_table(words)
        command = expand(words[0], TOP)
        if command is None:
            return parse_error(words[0])
        if command == 'config':
            return self._config(words[1:])
        if command == 'exit':
            self.stage, self.user = 'login', ''
            return Reply()
        return commands.run(self, command, words[1:])

    # ---- login ----

    def _login(self, line: str) -> Reply:
        system = self.system
        if self.stage == 'login':
            self.user = line.strip()
            if self.user:
                self.stage = 'password'
            return Reply()
        if self.stage == 'password':
            if self.user != 'admin' or not system.password_matches(line):
                self.stage = 'login'
                return Reply('Login incorrect')
            if system.password is None:
                self.stage = 'new'
                return Reply(FORCED)
            self.stage = 'cli'
            return Reply()
        if self.stage == 'new':
            self.typed, self.stage = line, 'confirm'
            return Reply()
        if line != self.typed or not line:
            self.stage = 'new'
            return Reply()
        system.set_password(line)
        self.stage, self.typed = 'cli', ''
        return Reply('Welcome !')

    # ---- config ----

    def _config(self, words: list[str]) -> Reply:
        table = commands.named(words) if words else None
        if table is None:
            missing = commands.unsimulated('config', words)
            if missing is not None:
                return missing
            return parse_error(words[-1] if words else 'config')
        self.table = table
        if table.single:
            self.editing = Editing(table, deepcopy(self.cmdb.singles[table.path]), None)
        return Reply()

    def _in_table(self, words: list[str]) -> Reply:
        command = expand(words[0], IN_TABLE)
        if command is None:
            return parse_error(words[0])
        rows = self.cmdb.tables[self.table.path]
        if command in ('end', 'abort'):
            self.table = None
            return Reply()
        if command == 'show':
            return self._show(words[1:])
        if command == 'get':
            return Reply('\n'.join(f'== [ {key} ]' for key in rows))
        if command == 'edit':
            return self._edit(words[1:], rows)
        if command == 'delete':
            return self._delete(words[1:], rows)
        if command == 'purge':
            if self.table is INTERFACE:
                return _lab(TEXTS['delete-port'])
            for key in list(rows):
                self.cmdb.delete(self.table, key)
            return Reply()
        return _lab(TEXTS['in-table'].format(command=command))

    def _key(self, word: str):
        if not self.table.numbered:
            return word
        return int(word) if is_number(word) else None

    def _edit(self, words: list[str], rows: dict) -> Reply:
        if len(words) != 1:
            return parse_error(words[1] if words else 'edit')
        key = self._key(words[0])
        if key is None:
            return value_error(words[0])
        if key in rows:
            self.editing = Editing(self.table, deepcopy(rows[key]), key)
            return Reply()
        if not self.table.creatable:
            return _lab(TEXTS['new-interface'])
        self.editing = Editing(self.table, Entry(key), None)
        return Reply(f"new entry '{key}' added")

    def _delete(self, words: list[str], rows: dict) -> Reply:
        if len(words) != 1:
            return parse_error(words[1] if words else 'delete')
        key = self._key(words[0])
        if key not in rows:
            return value_error(words[0], missing=True)
        if self.table is INTERFACE:
            return _lab(TEXTS['delete-port'])
        refers = {'firewall address': 'address', 'firewall addrgrp': 'address',
                  'firewall service custom': 'service',
                  'firewall service group': 'service'}.get(self.table.path)
        if refers is not None and self.cmdb.used(refers, key):
            return _lab(TEXTS['in-use'].format(key=key))
        self.cmdb.delete(self.table, key)
        return Reply()

    def _show(self, words: list[str]) -> Reply:
        full = bool(words) and expand(words[0], ('full-configuration',)) is not None
        if self.editing is not None:
            lines = block(self.table, [self.editing.entry], full)
        else:
            lines = table_lines(self.cmdb, self.table, full=full)
        return Reply('\n'.join(lines))

    # ---- inside an entry ----

    def _in_entry(self, words: list[str]) -> Reply:
        command = expand(words[0], IN_ENTRY)
        if command is None:
            return parse_error(words[0])
        editing = self.editing
        if command == 'abort':
            self.table = self.editing = None
            return Reply()
        if command in ('next', 'end'):
            if editing.table.single and command == 'next':
                return parse_error(words[0])
            try:
                if editing.table.single:
                    self.cmdb.save(editing.table, editing.entry)
                else:
                    self.cmdb.save(editing.table, editing.entry, editing.original)
            except Refused as refused:
                return fail('\n'.join(refused.lines))
            self.editing = None
            if command == 'end' or editing.table.single:
                self.table = None
            self.system.changed()
            return Reply()
        if command == 'show':
            return self._show(words[1:])
        if command == 'get':
            return _lab(TEXTS['get-in-entry'])
        if len(words) < 2:
            return parse_error(words[0])
        spec = editing.table.field(expand(words[1], [f.name for f in editing.table.fields])
                                   or words[1])
        if spec is None:
            return parse_error(words[1])
        return self._change(command, spec, words[2:])

    def _change(self, command: str, spec, values: list[str]) -> Reply:
        entry = self.editing.entry
        if command == 'unset':
            entry.values.pop(spec.name, None)
            return Reply()
        if command == 'clear':
            entry.values[spec.name] = ()
            return Reply()
        if command in ('append', 'select', 'unselect') and spec.kind not in ('names', 'options'):
            return parse_error(command)
        path = self.editing.table.path
        try:
            value = parse(spec, values, lambda kind, name: self.cmdb.known(kind, name, path))
        except BadValue as error:
            return value_error(error.word or spec.name, error.missing)
        if command in ('append', 'unselect'):
            current = tuple(entry.get(self.editing.table, spec.name) or ())
            if command == 'append':
                value = tuple(dict.fromkeys(current + value))
            else:
                value = tuple(name for name in current if name not in value)
        entry.values[spec.name] = value
        return Reply()


def _lab(text: str) -> Reply:
    return fail(LAB + text)
