"""The Junos side of the in-app terminal, as a Juniper router behaves: configuration shown in braces, edit levels
(« edit », « up », « top », « exit »), commit, commit check, rollback 0, run, « | display set », « | compare », the
operational pipes (match, except, find, last, count, no-more) and errors under a caret."""
import copy
import re

from . import vendor_config
from .vendor_junos import Junos, braces, compare, set_lines, statement_path

TOP = ('system', 'interfaces', 'routing-options', 'protocols', 'policy-options', 'security')
CONFIGURATION = ('set', 'delete', 'show', 'edit', 'up', 'top', 'exit', 'quit', 'commit', 'rollback', 'run', 'status')


def pipe(output, pipes):
    """Junos' output filters, in order (regular expressions, any case); ValueError(the filter) for an unknown one."""
    lines = output.splitlines()
    for spec in pipes:
        verb, _, argument = spec.partition(' ')
        argument = argument.strip().strip('"')
        try:
            if verb == 'match' and argument:
                lines = [line for line in lines if re.search(argument, line, re.IGNORECASE)]
            elif verb == 'except' and argument:
                lines = [line for line in lines if not re.search(argument, line, re.IGNORECASE)]
            elif verb == 'find' and argument:
                first = next((i for i, line in enumerate(lines) if re.search(argument, line, re.IGNORECASE)), len(lines))
                lines = lines[first:]
            elif verb == 'last' and argument.isdigit():
                lines = lines[-int(argument):] if int(argument) else []
            elif verb == 'count' and not argument:
                lines = [f'Count: {len(lines)} lines']
            elif verb != 'no-more' or argument:
                raise ValueError(spec)
        except re.error:
            raise ValueError(spec) from None
    return '\n'.join(lines)


class JunosConsole:
    """Mixed into guest_console.Console for the nodes whose CLI is Junos."""

    junos_path, junos_stack = (), ()
    junos_entered = junos_private = False  # « configure » just typed; « configure private » (its changes are its own)
    junos_question = None  # « Exit with uncommitted changes? »: waiting for yes or no

    # ---- errors and levels ----

    def junos_caret(self, command, index, message):
        """A caret under word INDEX of COMMAND (as typed after the prompt), then MESSAGE: how Junos refuses a line."""
        words = command.split()
        offset = len(self.prompt()) + sum(len(word) + 1 for word in words[:index])
        return ' ' * offset + '^\n' + message

    def junos_level(self):
        """The « [edit …] » line Junos prints before each configuration prompt."""
        return '[edit' + ''.join(' ' + key for key in statement_path(list(self.junos_path))[0]) + ']'

    @staticmethod
    def junos_errors(reply):
        """Our « % » messages as Junos prints a refused commit."""
        lines = [line[2:] if line.startswith('% ') else line for line in reply.splitlines()]
        return '\n'.join(['error: ' + line for line in lines if line] + ['error: configuration check-out failed'])

    # ---- the configuration: committed, and the candidate being edited ----

    def junos_texts(self):
        """(committed « set » lines, candidate « set » lines, why the candidate does not read yet or None)."""
        with self.manager().locked() as manager:
            spec = manager.read()['spec']
        active = vendor_config.render(spec, self.name)
        if not self.pending:
            return active, active, None
        try:
            return active, vendor_config.render(vendor_config.apply(spec, self.name, '\n'.join(self.pending)), self.name), None
        except ValueError as error:
            return active, active, str(error)

    def junos_display(self, text, at, pipes, active=None, problem=None):
        """TEXT (set lines) shown from hierarchy AT: braces, or as the pipes ask (display set, compare, match…)."""
        header = []
        if problem:
            header = ['## Network LABS : la configuration candidate ne se lit pas encore (commit la refuserait) :']
            header += ['## ' + line for line in problem.splitlines()] + ['## Ci-dessous : la dernière configuration validée.']
        rest = [spec for spec in pipes if spec not in ('display set', 'compare')]
        if 'compare' in pipes:
            body = compare(active, text, at)
        elif 'display set' in pipes:
            body = set_lines(text, at)
        else:  # the whole configuration starts with its notes and version, as Junos prints it
            header += [] if at else ['#' + line for line in text.splitlines() if line.startswith('# ')] + ['version 22.4R1.10;']
            body = braces(text, at)
        return pipe('\n'.join(header + ([body] if body else [])), rest)

    # ---- operational mode ----

    def junos_operational(self, command):
        """One operational-mode line: show configuration and show version here, the rest through the shared commands."""
        base, *pipes = [part.strip() for part in command.split('|')]
        words = base.split()
        if not words:
            return self.junos_caret(command, 0, 'syntax error.')
        try:
            if words[:2] == ['show', 'configuration']:
                text = self.junos_texts()[0]
                return self.junos_display(text, words[2:], pipes, text)
            if words == ['show', 'version']:
                model = (self.node().get('model') or 'juniper-mx204').split('-', 1)[-1]
                output = (f'Hostname: {self.name}\nModel: {model}\nJunos: 22.4R1.10\n'
                          'Network LABS : micro-VM Linux, CLI Junos (sous-ensemble).')
            else:
                output = self.run_command(base)
            return pipe(output, pipes)
        except ValueError as error:
            if str(error) in pipes:  # an unknown filter after « | »: the caret goes under it
                where = len(words) + 1 + sum(len(spec.split()) + 1 for spec in pipes[:pipes.index(str(error))])
                return self.junos_caret(command, where, 'syntax error, expecting <command>.')
            if not str(error).startswith('Commandes disponibles'):
                raise
            if words[0] == 'show' and len(words) > 1:
                return self.junos_caret(base, 1, 'syntax error, expecting <command>.')
            return self.junos_caret(base, 0, 'unknown command.')

    # ---- configuration mode ----

    def junos_enter(self, low):
        """« configure » (or « edit », « configure private », « configure exclusive ») from operational mode. The shared
        candidate keeps what was typed and not committed; « configure private » starts from the committed configuration."""
        self.mode, self.junos_path, self.junos_stack, self.junos_entered = 'config', [], [], True
        self.junos_private = low == 'configure private'
        if self.junos_private:
            self.pending = []
        return True

    def junos_answer(self, text):
        """The answer to « Exit with uncommitted changes? [yes,no] (yes) »: yes (or Enter) leaves, no stays."""
        answer = text.strip().lower()
        if answer in ('', 'y', 'yes'):
            self.junos_question, self.mode, self.junos_path, self.junos_stack = None, 'exec', [], []
            if self.junos_private:  # a private candidate goes with its session
                self.pending = []
            return 'Exiting configuration mode'
        if answer in ('n', 'no'):
            self.junos_question = None
            return 'Exit aborted\n\n' + self.junos_level()
        return ''  # anything else: the same question again

    def junos_configure(self, command, low):
        """One line in configuration mode; while it lasts, each reply ends with the « [edit …] » line, as Junos prints it."""
        words = command.split()
        if self.junos_entered:
            self.junos_entered = False
            changed = '\nThe configuration has been changed but not committed' if self.pending else ''
            private = 'warning: uncommitted changes will be discarded on exit\n' if self.junos_private else ''
            return private + 'Entering configuration mode' + changed + '\n\n[edit]'
        if low == 'exit configuration-mode' or (low in ('exit', 'quit') and not self.junos_path):
            if self.pending:  # Junos asks first (yes keeps the shared candidate for the next « configure »)
                self.junos_question = 'exit'
                return 'The configuration has been changed but not committed'
            self.mode = 'exec'
            return 'Exiting configuration mode'
        try:
            reply = self.junos_statement(command, words)
        except ValueError as error:
            reply = 'error: ' + str(error).replace('\n', '\nerror: ')
        if self.mode != 'config':
            return reply
        return (reply + '\n' if reply else '') + '\n' + self.junos_level()

    def junos_statement(self, command, words):
        verb = words[0]
        if verb not in CONFIGURATION:
            return self.junos_caret(command, 0, 'unknown command.')
        if verb == 'commit':
            return self.junos_commit(' '.join(words[1:]))
        if verb == 'rollback':
            if words[1:] not in ([], ['0']):
                raise ValueError('Network LABS garde la dernière configuration validée : « rollback 0 » (ou « rollback »).')
            self.pending = []
            return 'load complete'
        if verb == 'run':
            return self.junos_operational(' '.join(words[1:])) if len(words) > 1 else self.junos_caret(command, 1, 'syntax error.')
        if verb == 'show':
            base, *pipes = [part.strip() for part in ' '.join(words[1:]).split('|')]
            active, candidate, problem = self.junos_texts()
            return self.junos_display(candidate, [*self.junos_path, *base.split()], pipes, active, problem)
        if verb == 'status':
            return 'Users currently editing the configuration:\n  admin terminal (pid 1) on since …\n      ' + self.junos_level()
        if verb in ('top', 'up', 'edit', 'exit', 'quit'):
            return self.junos_move(command, words)
        # set / delete: the line, from the current level, is checked now (its syntax), the whole at commit.
        line = ' '.join([verb, *self.junos_path, *words[1:]])
        if len(line.split()) < 2:
            return self.junos_caret(command, 1, 'syntax error.')
        if line.split()[1] not in TOP:
            return self.junos_caret(command, len(words) - len(line.split()) + 1 if self.junos_path else 1, 'syntax error.')
        parser = Junos(copy.deepcopy(self.node()))
        try:
            for typed in [*self.pending, line]:
                parser.line(typed)
        except (ValueError, KeyError, IndexError) as error:
            raise ValueError(str(error)) from None
        self.pending.append(line)
        return ''

    def junos_move(self, command, words):
        """edit HIERARCHY, up [N], top, exit (back to the level before the last edit)."""
        levels = statement_path(list(self.junos_path))[0]
        if words[0] == 'top':
            self.junos_path, self.junos_stack = [], []
        elif words[0] == 'up':
            count = int(words[1]) if len(words) == 2 and words[1].isdigit() else 1
            self.junos_stack.append(list(self.junos_path))
            self.junos_path = ' '.join(levels[:max(0, len(levels) - count)]).split()
        elif words[0] == 'edit':
            target = [*self.junos_path, *words[1:]]
            if len(words) < 2 or target[0] not in TOP:
                return self.junos_caret(command, 1, 'syntax error.')
            self.junos_stack.append(list(self.junos_path))
            self.junos_path = target
        else:  # exit / quit inside a hierarchy
            self.junos_path = self.junos_stack.pop() if self.junos_stack else []
        return ''

    def junos_commit(self, option):
        if option == 'check':
            with self.manager().locked() as manager:
                spec = manager.read()['spec']
            try:
                vendor_config.apply(spec, self.name, '\n'.join(self.pending))
            except ValueError as error:
                return self.junos_errors('% ' + str(error))
            return 'configuration check succeeds'
        if option not in ('', 'and-quit'):
            raise ValueError('commit, commit check, commit and-quit.')
        typed = list(self.pending)
        reply = self.apply()
        if reply.startswith('%'):
            self.pending = typed  # a refused commit keeps the candidate, to fix it
            return self.junos_errors(reply)
        note = '' if reply in ('', 'Aucun changement.') else '\n' + reply
        self.junos_path, self.junos_stack = [], []
        if option == 'and-quit':
            self.mode = 'exec'
            return 'commit complete' + note + '\nExiting configuration mode'
        return 'commit complete' + note
