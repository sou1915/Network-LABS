"""One terminal on the server: bash 5.2 as Ubuntu sets it up, and sudo 1.9.15.

- The prompt is `user@host:~$ ` (root: `root@host:~# `), as /etc/skel/.bashrc writes it on a
  console (no colours); until a sudo first worked, /etc/bash.bashrc prints its hint first.
- A line is one command and its words (shell.py). Each shell keeps its history, up to 1000
  lines, without a line that starts with a space or repeats the one before
  (HISTCONTROL=ignoreboth, in /etc/skel/.bashrc and root's .bashrc alike): it starts with
  its user's ~/.bash_history and adds what it kept there when it ends (histappend, 2000
  lines at most).
- sudo asks the user's password (hidden), three tries, and then remembers it for 15 minutes,
  in this terminal only; `sudo -i` opens root's shell, `exit` comes back from it ("logout").
- A command a fresh Ubuntu Server does not have gets what command-not-found prints; one it
  has but the lab does not simulate, the lab's sentence.
"""

from __future__ import annotations

from dataclasses import dataclass

from ...cli.reply import Reply, fail
from ...engine.scheduler import SECOND
from . import programs, shell
from .text import (
    NOT_FOUND, NOT_INSTALLED, SUDO_AGAIN, SUDO_GAVE_UP, SUDO_HINT, SUDO_NO_PASSWORD,
    SUDO_PROMPT, lab_line,
)

HISTORY = 1000  # HISTSIZE in /etc/skel/.bashrc
HISTORY_FILE = 2000  # HISTFILESIZE
SUDO_TIMEOUT = 15 * 60 * SECOND  # sudo's timestamp_timeout
SUDO_TRIES = 3  # passwd_tries


@dataclass
class Shell:
    """One bash: whose it is, its history, and how much of that it read from the file."""
    user: str
    history: list[str]
    read: int


class LinuxSession:
    """A terminal on an Ubuntu server, logged in as its user."""

    console = 'bash'  # how the terminal shows it (ui/consoles.py)

    def __init__(self, system) -> None:
        self.system = system
        self.device = system.device
        self.shells = [self._open(system.user)]  # the user's login shell, then sudo -i's
        self.elevated = False  # running one command through sudo
        self.sudo_until: int | None = None  # this terminal's sudo timestamp (lab time)
        self.asking: list[str] | None = None  # the sudo waiting for the password: its words
        self.tries = 0
        system.sessions.append(self)

    @property
    def clock(self):
        return self.device.clock

    @property
    def shell(self) -> Shell:
        return self.shells[-1]

    @property
    def root(self) -> bool:
        return self.elevated or self.shell.user == 'root'

    @property
    def user(self) -> str:
        return 'root' if self.root else self.shell.user

    @property
    def history(self) -> list[str]:
        return self.shell.history

    @property
    def hidden(self) -> bool:
        return self.asking is not None

    # ---- what the terminal uses ----

    def prompt(self) -> str:
        if self.asking is not None:
            return SUDO_PROMPT.format(user=self.system.user)
        sign = '#' if self.root else '$'
        return f'{self.user}@{self.device.hostname}:~{sign} '

    def start(self) -> Reply:
        self._end_all()
        self.shells, self.elevated, self.asking = [self._open(self.system.user)], False, None
        return Reply('' if self.system.admin_successful else SUDO_HINT)

    def close(self) -> None:
        self._end_all()  # bash keeps its history when the terminal hangs up too
        if self in self.system.sessions:
            self.system.sessions.remove(self)

    def take_log(self) -> list[str]:
        return []  # the kernel's messages go to the console of a real server only at boot

    def interrupt(self) -> Reply | None:
        """Ctrl+C at a prompt: a sudo asking for its password gives up and says so (bash
        itself prints ^C: None)."""
        if self.asking is None:
            return None
        self.asking = None
        return fail(SUDO_NO_PASSWORD + '\n')

    # ---- typed lines ----

    def execute(self, line: str) -> Reply:
        if self.asking is not None:
            return self._password(line)
        self._remember(line)
        try:
            words = shell.split(line)
        except shell.Unsupported as unsupported:
            return fail(lab_line('shell', sign=unsupported.sign) + '\n')
        if not words:
            return Reply()
        return self.run(words)

    def _remember(self, line: str) -> None:
        if not line.strip() or line.startswith(' '):
            return
        shell = self.shell
        if shell.history and shell.history[-1] == line:
            return
        shell.history.append(line)
        if len(shell.history) > HISTORY:
            del shell.history[:-HISTORY]
            shell.read = max(0, shell.read - 1)

    def run(self, words: list[str]) -> Reply:
        """WORDS as the shell's user (root after sudo or in root's shell)."""
        name = words[0]
        if name == 'sudo':
            return self.sudo(words[1:])
        program = programs.PROGRAMS.get(name)
        if program is not None:
            return program(self, words[1:])
        if '/' in name:
            return fail(lab_line('path', word=name) + '\n')
        if name in programs.NOT_SIMULATED:
            return fail(lab_line('not_simulated', word=name) + '\n')
        text = NOT_INSTALLED.get(name)
        if text is None and programs.similar(name):
            near = ', '.join(f'« {each} »' for each in programs.similar(name))
            return fail(lab_line('similar', word=name, near=near) + '\n')
        if text is None:
            return fail(NOT_FOUND.format(word=name) + '\n')
        if self.root:  # command-not-found tells root `apt install`, without sudo
            text = text.replace('sudo apt install', 'apt install')
        return fail(text + '\n')

    # ---- sudo ----

    def sudo(self, words: list[str]) -> Reply:
        if not words:
            return fail(programs.SUDO_USAGE + '\n')
        if words == ['-k']:
            self.sudo_until = None
            return Reply()
        if words[0].startswith('-') and words != ['-i']:
            return fail(lab_line('sudo_option', word=words[0]) + '\n')
        if self.root:
            return self._as_root(words)
        if self.sudo_until is not None and self.clock.now < self.sudo_until:
            self.sudo_until = self.clock.now + SUDO_TIMEOUT
            return self._as_root(words)
        self.asking, self.tries = words, 0
        return Reply()

    def _password(self, line: str) -> Reply:
        words, self.asking = self.asking, None
        if not self.system.password_matches(line):
            self.tries += 1
            if self.tries == SUDO_TRIES:
                return fail(SUDO_GAVE_UP + '\n')
            self.asking = words
            return fail(SUDO_AGAIN + '\n')
        self.sudo_until = self.clock.now + SUDO_TIMEOUT
        self.system.admin_successful = True
        return self._as_root(words)

    def _as_root(self, words: list[str]) -> Reply:
        if words == ['-i']:
            self.shells.append(self._open('root'))
            return Reply()
        name = words[0]
        known = (name in programs.PROGRAMS or name in programs.NOT_SIMULATED or '/' in name
                 or name == 'sudo')
        if not known or name in programs.SHELL_ONLY:  # sudo runs programs, not bash's own
            return fail(f'sudo: {name}: command not found\n')
        was, self.elevated = self.elevated, True
        try:
            return self.run(words)
        finally:
            self.elevated = was

    # ---- leaving ----

    def leave(self) -> Reply:
        """exit or logout: root's shell ends back in the user's; the user's ends the
        session (the terminal closes)."""
        self._end()
        if self.shells:
            return Reply('logout\n')
        self.shells.append(self._open(self.system.user))  # what the next login gets
        return Reply('logout\n', closed=True)

    # ---- shells and their history files ----

    def _open(self, user: str) -> Shell:
        lines = self.system.history_files.get(user, [])[-HISTORY:]
        return Shell(user, list(lines), len(lines))

    def _end(self) -> None:
        shell = self.shells.pop()
        kept = self.system.history_files.setdefault(shell.user, [])
        kept.extend(shell.history[shell.read:])
        del kept[:-HISTORY_FILE]

    def _end_all(self) -> None:
        while self.shells:
            self._end()
