"""One IOS terminal: modes and prompts, errors with the ^ marker, questions, `?` and Tab."""

from __future__ import annotations

from typing import Any, Callable

from ...cli.grammar import MORE
from ...cli.job import OutputJob
from ...cli.parser import CliError, complete, completions, help_rows, parse
from ...cli.reply import Question, Reply, fail
from ...net.dns import can_ask
from . import dns_lookup as dns
from .handlers import HANDLERS
from .text import lab_line
from .trees import trees

PROMPTS = {
    'user': '>', 'enable': '#', 'config': '(config)#', 'if-router': '(config-if)#',
    'if-switch': '(config-if)#', 'if-svi': '(config-if)#', 'subif': '(config-subif)#',
    'if-range': '(config-if-range)#', 'vlan': '(config-vlan)#', 'line': '(config-line)#',
    'dhcp': '(dhcp-config)#', 'if-loopback': '(config-if)#', 'if-nve': '(config-if)#',
    'srv': '(config-if-srv)#', 'nve-vni': '(config-if-nve-vni)#', 'bdomain': '(config-bdomain)#',
    'router-ospf': '(config-router)#',
}
INVALID = "% Invalid input detected at '^' marker."
UNKNOWN_COMPUTER = '% Unknown command or computer name, or unable to find computer address'
PRIVILEGED_ONLY = ('clear', 'clock', 'configure', 'copy', 'debug', 'erase', 'reload', 'undebug',
                   'write')
SCREEN_LENGTH = 24  # lines on a screen when `terminal length` is not set
UNCHANGED = ('do', 'end', 'exit_mode')  # configuration commands that change nothing
ONCE = ('do', 'exit_mode', 'not_simulated')  # in interface range mode: not once per port


class IosSession:
    """A console session on an IOS device."""

    console = 'ios'  # how the terminal shows it (ui/consoles.py)

    def __init__(self, system, quiet: bool = False) -> None:
        self.system = system
        self.device = system.device
        self.quiet = quiet
        self.mode = 'user'
        self.target: Any = None
        self.parent: tuple[str, Any] | None = None  # the mode a sub-mode is in: (mode, target)
        self.method = 'manual'  # how `ip address` shows in show ip interface brief
        self.history: list[str] = []
        self.pending_log: list[str] = []
        self.question: Question | None = None
        self.length: int | None = None  # `terminal length`, for this session only
        self.trees = trees(self.device.kind, system.xe)
        system.sessions.append(self)

    @property
    def settings(self):
        return self.system.settings

    def prompt(self) -> str:
        if self.question is not None:
            return self.question.prompt
        return self.device.hostname + PROMPTS[self.mode]

    @property
    def hidden(self) -> bool:
        """Whether the line being typed must not be shown (a password)."""
        return self.question is not None and self.question.hidden

    @property
    def page_length(self) -> int:
        """Lines on a screen: a longer output stops with --More-- (0: it never stops)."""
        return SCREEN_LENGTH if self.length is None else self.length

    def take_log(self) -> list[str]:
        lines, self.pending_log = self.pending_log, []
        return lines

    def close(self) -> None:
        if self in self.system.sessions:
            self.system.sessions.remove(self)

    def start(self) -> Reply:
        """The console after Return: user EXEC again, the banner, then the login if asked."""
        from .exec_commands import greeting
        self.mode, self.target, self.parent = 'user', None, None
        self.question, self.length = None, None
        return greeting(self)

    def ctrl_z(self) -> Reply:
        """Ctrl+Z in a configuration mode: back to privileged EXEC, as `end`."""
        if self.mode in ('user', 'enable') or self.question is not None:
            return Reply()
        return _reply(HANDLERS['end'](self))

    # ---- typed lines ----

    def execute(self, line: str) -> Reply:
        if self.question is not None:
            question, self.question = self.question, None
            return _reply(question.answer(line))
        if not line.strip():
            return Reply()
        if not self.quiet:
            self.history.append(line.strip())
        if self.mode in ('user', 'enable'):
            return self.run_exec(line)
        return self._run_config(line)

    def run_exec(self, line: str, offset: int = 0) -> Reply:
        """An EXEC command (OFFSET: where LINE starts on the screen, after `do `)."""
        tree = self.trees['user' if self.mode == 'user' else 'enable']
        try:
            parsed = parse(tree, line, self.system.names)
        except CliError as error:
            return self._exec_error(error, line, offset)
        return self._call(parsed, configuring=False)

    def _run_config(self, line: str) -> Reply:
        try:
            parsed = parse(self.trees[self.mode], line, self.system.names)
        except CliError as error:
            if self.mode == 'config':
                return Reply(self.error(error, line), failed=True)
            return self._run_above(line, error)
        return self._call(parsed, configuring=True)

    def _run_above(self, line: str, error: CliError) -> Reply:
        """A line the sub-mode does not know: the mode it is in reads it (config-if around
        config-if-srv), else the global one. A command it takes leaves the sub-mode; `do`
        does not."""
        above = ([self.parent] if self.parent is not None else []) + [('config', None)]
        for mode, target in above:
            try:
                parsed = parse(self.trees[mode], line, self.system.names)
            except CliError as other:
                error = _furthest(error, other)
                continue
            if parsed.node.action != 'do':
                self.enter(mode, target)
            return self._call(parsed, configuring=True)
        return Reply(self.error(error, line), failed=True)

    def _call(self, parsed, configuring: bool) -> Reply:
        action = parsed.node.action
        if self.mode == 'if-range' and action not in ONCE:
            reply = self._on_each_port(action, parsed)
        else:
            reply = _reply(HANDLERS[action](self, parsed))
        if configuring and not reply.failed and action not in UNCHANGED:
            self.system.changed()
        self.system.refresh()
        return reply

    def _on_each_port(self, action: str, parsed) -> Reply:
        """A command typed in interface range mode, run on each port as in its own interface
        mode. What the ports print is shown once."""
        ports, texts, failed = self.target, [], False
        try:
            for port in ports:
                self.target = port
                reply = _reply(HANDLERS[action](self, parsed))
                failed = failed or reply.failed
                if reply.text and reply.text not in texts:
                    texts.append(reply.text)
        finally:
            self.target = ports
        return Reply('\n'.join(texts), failed=failed)

    # ---- errors ----

    def error(self, error: CliError, line: str, offset: int = 0) -> str:
        if error.kind == 'incomplete':
            return '% Incomplete command.'
        if error.kind == 'ambiguous':
            return f'% Ambiguous command:  "{line.strip()}"'
        return self.marker(offset + error.position)

    def marker(self, position: int) -> str:
        """A ^ under the faulty word (the typed line is just above, after the prompt)."""
        return ' ' * (len(self.prompt()) + position) + '^\n' + INVALID

    def _exec_error(self, error: CliError, line: str, offset: int) -> Reply:
        """A first word that is no command: IOS takes it for a host to open a telnet session
        to, and looks its name up."""
        first = line.split()[0]
        if error.kind != 'invalid' or error.position != line.index(first):
            return fail(self.error(error, line, offset))
        if self.mode == 'user' and any(k.startswith(first.lower()) for k in PRIVILEGED_ONLY):
            return fail(self.marker(offset + error.position))
        if not self.settings.domain_lookup:
            return fail(UNKNOWN_COMPUTER)
        addresses = dns.known(self.system, first)
        if addresses is not None:
            return fail(_trying(first, addresses[0]))
        if not can_ask(dns.qualified(self.settings, first)):
            return fail(lab_line('dns_word', word=first))
        job = OutputJob()

        def done(address) -> None:
            if address is None:
                job.finish('\n' + UNKNOWN_COMPUTER)
            else:
                job.finish('\n' + _trying(dns.qualified(self.settings, first), address))
        dns.translate(self, first, job, done)
        return Reply('', job, failed=True)

    # ---- help and completion ----

    def help(self, line: str) -> str:
        """What `?` prints after LINE (the `?` itself left out)."""
        tree, line, offset = self._help_target(line)
        try:
            if line and not line[-1].isspace():
                return self._words(completions(tree, line, self.system.names))
            rows = help_rows(tree, line, self.system.names)
        except CliError as error:
            return self.error(error, line, offset)
        shown = [row for row in rows if row[0] != MORE]
        width = max((len(token) for token, _ in shown), default=0)
        lines = [f'  {token:<{width}}  {text}'.rstrip() for token, text in shown]
        return '\n'.join(lines + self._more(len(shown) < len(rows), bool(shown)))

    def _words(self, words: list[str]) -> str:
        """`?` right after a word: the keywords it starts."""
        known = [word for word in words if word != MORE]
        if not words:
            return '% Unrecognized command'
        lines = ['  '.join(known) + '  '] if known else []
        return '\n'.join(lines + self._more(len(known) < len(words), bool(known)))

    def _more(self, more: bool, listed: bool) -> list[str]:
        """The lab's line where the real device would list more than the lab knows."""
        if not more:
            return []
        if listed:
            return [lab_line('help_more', kind=self.device.kind)]
        return [lab_line('help_unknown')]

    def complete(self, line: str) -> str:
        tree, rest, offset = self._help_target(line)
        return line[:offset] + complete(tree, rest, self.system.names)

    def _help_target(self, line: str):
        """The tree `?` and Tab read: `do ...` in a config mode reads the EXEC tree."""
        if self.mode in ('user', 'enable'):
            return self.trees['user' if self.mode == 'user' else 'enable'], line, 0
        stripped = line.lstrip()
        if stripped[:3].lower() == 'do ':
            offset = len(line) - len(stripped) + 3
            return self.trees['enable'], line[offset:], offset
        return self.trees[self.mode], line, 0

    # ---- what handlers use ----

    def enter(self, mode: str, target: Any = None, parent: tuple[str, Any] | None = None) -> None:
        """Go to MODE, a sub-mode of PARENT (mode, target) when given. What the mode being
        left holds (config-vlan) is applied first."""
        commit = getattr(self.target, 'commit', None)
        if commit is not None and target is not self.target:
            self.target = None
            commit(self)
        self.mode = mode
        self.target = target
        self.parent = parent

    def ask(self, prompt: str, answer: Callable[[str], Any], hidden: bool = False) -> Reply:
        self.question = Question(prompt, answer, hidden)
        return Reply()


def _trying(name: str, address) -> str:
    """IOS opens a telnet session to a host it found; the lab does not."""
    return f'Trying {name} ({address})... \n' + lab_line('telnet', name=name)


def _reply(result) -> Reply:
    if isinstance(result, Reply):
        return result
    return Reply(result or '')


def _furthest(first: CliError, second: CliError) -> CliError:
    """Of two failed readings (the sub-mode's, then the global one), the one IOS reports."""
    if first.kind == 'invalid' and second.kind == 'invalid':
        return first if first.position >= second.position else second
    return second if second.kind != 'invalid' else first
