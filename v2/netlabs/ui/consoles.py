"""How each system's console behaves in the terminal, where systems differ.

A session names its console (`session.console`); the terminal reads the rest here, so a new
system adds one entry rather than branches in the terminal:

- how many lines Up recalls (IOS: `terminal history size` 10; cmd: doskey's 50; FortiOS:
  see docs/FIDELITY.md), and whether IOS's two lists (EXEC, configuration) apply; bash's
  Up reads the shell's own history (each shell has its own, sudo -i's too);
- the Ctrl key that stops a running command (IOS: Ctrl+Shift+6, then an X may follow);
- whether `?` and Tab ask the session (a network system's CLI) and how --More-- reads keys;
- whether a reply is lines the terminal ends (and pages) or, on bash, the tty's own text;
- which Ctrl keys edit the line (line_keys.py), and what Ctrl+C and Escape do at a prompt;
- what follows the end of a session: IOS and FortiOS wait for Return ("Press RETURN to get
  started"); a Windows window, and a terminal on Ubuntu after its last `exit`, close.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Console:
    name: str
    history: int  # lines Up recalls
    abort: tuple[str, ...]  # Ctrl+KEY (Tk keysyms, lower case) stops a running command
    cli: bool  # `?` and Tab ask the session
    line_keys: bool = False  # Ctrl keys edit the line (line_keys.py)
    shell_history: bool = False  # Up reads the session's own history (bash)
    stream: bool = False  # bash: a reply is what the tty shows, its newlines included
    pager: str = ''  # how --More-- reads keys: 'ios' or 'fortios' ('': never stops)
    two_histories: bool = False  # IOS: one list for EXEC, one for configuration
    escape_after_abort: bool = False  # IOS: Ctrl+^ may be followed by an X, which is eaten
    escape_clears: bool = False  # cmd: Escape erases the line being typed
    ctrl_c_new_line: bool = False  # cmd, bash: Ctrl+C at the prompt: ^C and a new prompt
    waits_after_close: bool = False  # the end of a session waits for Return


CONSOLES = {
    'ios': Console('ios', history=10, abort=('6', 'asciicircum'), cli=True, line_keys=True,
                   pager='ios', two_histories=True, escape_after_abort=True,
                   waits_after_close=True),
    'fortios': Console('fortios', history=100, abort=('c',), cli=True, line_keys=True,
                       pager='fortios', waits_after_close=True),
    'windows': Console('windows', history=50, abort=('c',), cli=False, escape_clears=True,
                       ctrl_c_new_line=True),
    'bash': Console('bash', history=1000, abort=('c',), cli=False, line_keys=True,
                    shell_history=True, stream=True, ctrl_c_new_line=True),
}
