"""One Command Prompt (cmd.exe) window: the prompt, the banner, and which program a line runs.

cmd does not abbreviate commands and has no `?` help: a line is the name of a program and its
arguments, in any case (`IPCONFIG /ALL`, `ipconfig/all` and `ping.exe` work too).
"""

from __future__ import annotations

from ...cli.reply import Reply
from . import commands, ipconfig, nslookup, probes
from .commands import lab
from .text import TEXTS

PROGRAMS = {
    'arp': commands.arp,
    'cls': commands.cls,
    'exit': commands.exit_window,
    'help': commands.help_text,
    'hostname': commands.hostname,
    'ipconfig': ipconfig.ipconfig,
    'nslookup': nslookup.nslookup,
    'ping': probes.ping,
    'tracert': probes.tracert,
    'ver': commands.ver,
}

# Commands a real Windows has that the lab does not simulate: the lab says so, rather than
# printing that Windows does not know them.
NOT_SIMULATED = frozenset('''
    assoc attrib break call cd chdir chkdsk cipher clip color copy curl date del dir doskey
    echo endlocal erase find findstr for ftp ftype getmac goto if md mkdir mklink more move
    nbtstat net netsh netstat path pathping pause popd powershell prompt pushd rd reg
    ren rename rmdir robocopy route sc set setlocal shift shutdown sort ssh start systeminfo
    taskkill tasklist time timeout title tree type verify vol where whoami wmic xcopy
'''.split())


class WindowsSession:
    """A Command Prompt window on a Windows PC."""

    console = 'windows'  # how the terminal shows it (ui/consoles.py)

    hidden = False  # cmd never hides what is typed

    def __init__(self, system) -> None:
        self.system = system
        self.device = system.device
        self.history: list[str] = []
        system.sessions.append(self)

    @property
    def text(self) -> dict:
        return TEXTS[self.system.language]

    @property
    def language(self) -> str:
        return self.system.language

    def prompt(self) -> str:
        return f'C:\\Users\\{self.text["user"]}>'

    def start(self) -> Reply:
        """The window as it opens: the version and the copyright, then a blank line."""
        return Reply(self.text['banner'] + '\n')

    def close(self) -> None:
        if self in self.system.sessions:
            self.system.sessions.remove(self)

    def take_log(self) -> list[str]:
        return []  # Windows writes no messages into the window

    def execute(self, line: str) -> Reply:
        """Run LINE. Like cmd, a blank line follows what a command prints."""
        words = line.split()
        if not words:
            return Reply()
        self.history.append(line.strip())
        name, _, rest = words[0].partition('/')  # cmd reads `ipconfig/all` as `ipconfig /all`
        args = (['/' + rest] if rest else []) + words[1:]
        program = name.lower()
        if program.endswith('.exe'):
            program = program[:-4]
        run = PROGRAMS.get(program)
        if run is not None:
            return run(self, args)
        if program in NOT_SIMULATED:
            return lab('not_simulated', program=program)
        return Reply(self.text['unknown'].format(name=words[0]) + '\n', failed=True)
