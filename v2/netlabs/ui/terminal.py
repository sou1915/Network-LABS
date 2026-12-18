"""A console: what a device prints, and the line being typed.

The screen is a Tk Text. Keys are read one by one and edit the line after the prompt, as on
a real terminal; what was printed before cannot be edited. The session (IOS, FortiOS,
Windows or Ubuntu's bash) decides what a line does; this widget only shows it:

- after Enter, the reply's text, then the prompt;
- a command that prints over time (ping) has a job: its text is added as the lab runs, and
  the prompt comes back when it is done;
- IOS console messages cut in where they come; with `logging synchronous` they wait for the
  command's output to end, and the prompt and the typed text are printed again after them;
- on IOS and FortiOS, an output longer than the screen stops at --More-- (see pager.py);
  console messages wait for its end.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import theme
from .consoles import CONSOLES
from .line_keys import control
from .pager import MORE, Pager
from .recall import Recall

CONTROL = 0x0004
EDIT_KEYS = ('Return', 'KP_Enter', 'BackSpace', 'Delete', 'Left', 'Right', 'Home', 'End',
             'Up', 'Down', 'Tab', 'Escape')


class Terminal(ttk.Frame):
    """A console on SESSION. ON_CLOSED: called when a Windows window or a terminal on Ubuntu
    is closed (`exit`)."""

    def __init__(self, parent, session, look: theme.Theme, on_closed=None) -> None:
        super().__init__(parent)
        self.profile = CONSOLES[session.console]  # how this system's console behaves
        self.kind = self.profile.name
        self.cli = self.profile.cli  # a network system's CLI: ?, Tab, Ctrl keys
        background, foreground = theme.CONSOLE[self.kind]
        self.text = tk.Text(self, width=80, height=24, wrap='char', font=look.mono,
                            background=background, foreground=foreground,
                            insertbackground=foreground, selectbackground='#3d5a80',
                            borderwidth=0, padx=6, pady=4, undo=False)
        bar = ttk.Scrollbar(self, orient='vertical', command=self.text.yview)
        self.text.configure(yscrollcommand=bar.set)
        self.text.grid(row=0, column=0, sticky='nsew')
        bar.grid(row=0, column=1, sticky='ns')
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.on_closed = on_closed
        self.command_mask = 0x0008 if self.tk.call('tk', 'windowingsystem') == 'aqua' else 0
        self.text.bind('<Key>', self._key)
        self.text.bind('<<PasteSelection>>', lambda event: 'break')
        self.text.bind('<<Paste>>', lambda event: self._paste_clipboard())
        self.text.mark_set('input', '1.0')
        self.text.mark_gravity('input', 'left')
        self.start(session)

    # ---- what the window uses ----

    def start(self, session) -> None:
        """Show SESSION on a clear screen."""
        self.session = session
        self.line = ''  # typed after the prompt
        self.cursor = 0  # where in LINE the next character goes
        self.carried = ''  # typed before a console message cut the line
        self.job = None  # a command still printing (ping)
        self.waiting = False  # IOS: the session ended, Return starts a new one
        self.escape = False  # IOS: Ctrl+Shift+6 stopped a command; an X may follow
        self.pager: Pager | None = None  # an output stopped at --More--
        self.typeahead: list[str] = []  # pasted text waiting for a command to finish
        self.recall = Recall(self.profile.history)
        self.text.delete('1.0', 'end')
        self.text.mark_set('input', '1.0')
        self._show(session.start())

    def poll(self) -> None:
        """Show what the running command and the device printed since the last call."""
        if self.job is not None:
            text = self.job.take()
            if text:
                self._append(text)
            if self.job.done:
                self.job = None
                self._append('\n')
                self._prompt()
                self._continue()
        if self.pager is None and (self.job is None or not self._synchronous()):
            lines = self.session.take_log()
            if lines:
                self._log(lines)

    def type(self, text: str) -> None:
        """Type TEXT as if it were pasted: each line ending with a newline is entered."""
        parts = text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
        self.typeahead += [part + '\n' for part in parts[:-1]]
        if parts[-1]:
            self.typeahead.append(parts[-1])
        self._continue()

    def contents(self) -> str:
        return self.text.get('1.0', 'end-1c')

    def close(self) -> None:
        self.session.close()

    # ---- the screen ----

    def _append(self, text: str) -> None:
        """Print TEXT at the end; the line being typed starts after it."""
        self.text.insert('end-1c', text)
        self.text.mark_set('input', 'end-1c')
        self.text.mark_set('insert', 'end-1c')
        self.text.see('end')

    def _render(self) -> None:
        """Show the line being typed (nothing for a password) and put the cursor in it."""
        self.text.delete('input', 'end-1c')
        hidden = self.session.hidden
        self.text.insert('input', '' if hidden else self.line)
        self.text.mark_set('insert', f'input + {0 if hidden else self.cursor} chars')
        self.text.see('insert')

    def _prompt(self) -> None:
        self._append(self.session.prompt())
        self._render()

    def _at_line_start(self) -> bool:
        return self.text.compare('end-1c', '==', 'end-1c linestart')

    def _show(self, reply) -> None:
        """What Enter printed, then the prompt (or wait for the running command)."""
        if reply.clear:
            self.text.delete('1.0', 'end')
        if not reply.closed and reply.job is None and not self.profile.stream:
            self._page(reply.text, self._prompt)
            return
        if reply.text:  # bash's text is the tty's, newlines included
            self._append(reply.text if self.profile.stream else reply.text + '\n')
        if reply.closed:
            if self.profile.waits_after_close:
                self.waiting = True  # "Press RETURN to get started."
            elif self.on_closed is not None:
                self.on_closed()
            return
        if reply.job is None:
            return self._prompt()  # bash: no pager
        self.job = reply.job
        self.poll()

    def _page(self, text: str, then) -> None:
        """TEXT, a screen at a time on IOS and FortiOS, then THEN (the prompt)."""
        self.pager = Pager(text, getattr(self.session, 'page_length', 0), then,
                           self.profile.pager == 'fortios')
        self._append(self.pager.first())
        self._paging()

    def _paging(self) -> bool:
        """--More--, or the end of the output and what comes after it: whether it ended."""
        if not self.pager.done:
            self._append(MORE)
            return False
        then, self.pager = self.pager.then, None
        then()
        return True

    def _more_key(self, keysym: str, control: bool, typed: bool) -> None:
        """A key at --More--. Ctrl+C on a selection still copies; Ctrl+V pastes after the
        output; Shift alone does nothing."""
        key = keysym.lower()
        if control and (key == 'v' or key == 'c' and self.text.tag_ranges('sel')):
            self._control(key)
            return
        if typed or control:
            self.text.delete(f'end-1c - {len(MORE)} chars', 'end-1c')  # IOS erases it
            self._append(self.pager.key('' if control else keysym))
            if self._paging():
                self._continue()  # what was pasted meanwhile

    def _log(self, lines: list[str]) -> None:
        """Console messages. They go on their own lines; with `logging synchronous` IOS
        prints the prompt and the typed text again after them, else typing goes on below."""
        if not self._at_line_start():
            self.text.insert('end-1c', '\n')
        self._append('\n'.join(lines) + '\n')
        if self.job is not None or self.waiting:
            return
        if self._synchronous():
            self.line, self.carried = self.carried + self.line, ''
            self.cursor = len(self.line)
            self._prompt()
        else:
            self.carried += self.line
            self.line, self.cursor = '', 0
            self._render()

    def _synchronous(self) -> bool:
        settings = getattr(self.session, 'settings', None)
        console = getattr(settings, 'lines', {}).get(('con', 0))
        return console is not None and console.logging_synchronous

    # ---- keys ----

    def _key(self, event) -> str:
        control = event.state & CONTROL or event.state & self.command_mask
        keysym = event.keysym
        escape, self.escape = self.escape, False
        if escape and not control and keysym in ('x', 'X'):
            return 'break'  # the end of the escape sequence Ctrl+^ X
        if self.pager is not None:
            self._more_key(keysym, control, bool(event.char) or keysym in EDIT_KEYS)
        elif control:
            self._control(keysym.lower())
        elif self.job is not None or self.waiting:
            if keysym in ('Return', 'KP_Enter') and self.waiting:
                self._enter()
        elif keysym in EDIT_KEYS:
            self._edit(keysym)
        elif event.char == '?' and self._helps():
            self._help()
        elif event.char and event.char.isprintable():
            self._insert(event.char)
        return 'break'

    def _control(self, key: str) -> None:
        if key == 'c' and self.text.tag_ranges('sel'):
            self.clipboard_clear()
            self.clipboard_append(self.text.get('sel.first', 'sel.last'))
        elif key == 'v':
            self._paste_clipboard()
        elif self.job is not None:
            if key in self.profile.abort:
                self.job.abort()  # IOS: Ctrl+Shift+6; FortiOS and Windows: Ctrl+C
                self.escape = self.profile.escape_after_abort
                self.poll()
        elif self.waiting:
            return
        elif key == 'c' and self.profile.ctrl_c_new_line:
            self._interrupt()
        elif self.profile.line_keys:
            self._line_control(key)

    def _interrupt(self) -> None:
        """Ctrl+C at a prompt: cmd and bash drop the line (^C) and start a new one; a sudo
        asking its password gives up instead (the session's interrupt())."""
        reply = getattr(self.session, 'interrupt', lambda: None)()
        self._clear_line()
        if reply is None:
            self.text.insert('end-1c', '^C\n')
            self._prompt()
        else:
            self._append('\n')
            self._show(reply)

    def _line_control(self, key: str) -> None:
        """A Ctrl key that edits the line (see line_keys.py)."""
        done = control(self.kind, key, self.line, self.cursor)
        if isinstance(done, tuple):
            self.line, self.cursor = done
            self._render()
        elif done == 'older':
            self._older()
        elif done == 'newer':
            self._newer()
        elif done == 'ctrl_z':
            self._ctrl_z()
        elif done == 'ctrl_c':  # FortiOS: the line is dropped; out of config, a logout
            self._clear_line()
            self._append('\n')
            self._show(self.session.ctrl_c())
        elif done == 'ctrl_d' and not self.session.hidden:  # bash: the end of input
            self._show(self.session.leave())
        elif done == 'ctrl_l':  # bash: a clear screen, the prompt and the line at its top
            self.text.delete('1.0', 'end')
            self._prompt()

    def _edit(self, keysym: str) -> None:
        if keysym in ('Return', 'KP_Enter'):
            self._enter()
        elif keysym == 'BackSpace':
            if self.cursor > 0:
                self.line = self.line[:self.cursor - 1] + self.line[self.cursor:]
                self.cursor -= 1
            elif not self.line:
                self.carried = self.carried[:-1]  # it stays on the line above, as on a VT100
            self._render()
        elif keysym == 'Delete':
            self.line = self.line[:self.cursor] + self.line[self.cursor + 1:]
            self._render()
        elif keysym in ('Left', 'Right', 'Home', 'End'):
            places = {'Left': self.cursor - 1, 'Right': self.cursor + 1, 'Home': 0,
                      'End': len(self.line)}
            self.cursor = min(max(places[keysym], 0), len(self.line))
            self._render()
        elif keysym == 'Up':
            self._older()
        elif keysym == 'Down':
            self._newer()
        elif keysym == 'Tab' and self._helps():
            self._complete()
        elif keysym == 'Escape' and self.profile.escape_clears:
            self._clear_line()  # cmd erases the line
            self._render()

    def _insert(self, text: str) -> None:
        self.line = self.line[:self.cursor] + text + self.line[self.cursor:]
        self.cursor += len(text)
        self._render()

    def _clear_line(self) -> None:
        self.line, self.cursor, self.carried = '', 0, ''
        self.recall.forget()

    def _enter(self) -> None:
        line = self.carried + self.line
        self._clear_line()
        self._append('\n')
        if self.waiting:
            self.waiting = False
            self._show(self.session.start())
            return
        if line.strip() and not self.session.hidden and not self._asking():
            self._remember(line.strip())
        self._show(self.session.execute(line))

    def _continue(self) -> None:
        """Type what was pasted, one line at a time, while no command is printing."""
        while self.typeahead and self.job is None and self.pager is None:
            piece = self.typeahead.pop(0)
            if piece.endswith('\n'):
                self._insert(piece[:-1])
                self._enter()
            else:
                self._insert(piece)

    def _paste_clipboard(self) -> str:
        try:
            self.type(self.clipboard_get())
        except tk.TclError:
            pass  # nothing to paste
        return 'break'

    # ---- IOS and FortiOS: ? and Tab; IOS: Ctrl+Z ----

    def _asking(self) -> bool:
        return getattr(self.session, 'question', None) is not None

    def _helps(self) -> bool:
        return self.cli and not self.session.hidden and not self._asking()

    def _help(self) -> None:
        """`?` prints the help at once, then the prompt and the line again."""
        self.line, self.carried = self.carried + self.line, ''
        self.cursor = len(self.line)
        self.text.insert('end-1c', '?\n')
        self._page(self.session.help(self.line), self._prompt)

    def _complete(self) -> None:
        line = self.carried + self.line
        completed = self.session.complete(line)
        if completed != line:
            self.line, self.carried, self.cursor = completed, '', len(completed)
            self._render()

    def _ctrl_z(self) -> None:
        if self.session.mode in ('user', 'enable') or self._asking():
            return
        self._clear_line()
        self.text.insert('end-1c', '^Z\n')
        self._show(self.session.ctrl_z())

    # ---- history ----

    def _history(self) -> str:
        """The list Up recalls: IOS keeps one for EXEC and one for configuration; bash, the
        shell's own (the session keeps it); the others, one."""
        if self.profile.shell_history:
            self.recall.lists['shell'] = self.session.history
            return 'shell'
        if not self.profile.two_histories:
            return 'cmd'
        return 'exec' if self.session.mode in ('user', 'enable') else 'config'

    def _remember(self, line: str) -> None:
        if not self.profile.shell_history:
            self.recall.remember(self._history(), line)

    def _older(self) -> None:
        self._recall(self.recall.older(self._history()))

    def _newer(self) -> None:
        self._recall(self.recall.newer(self._history()))

    def _recall(self, line: str | None) -> None:
        if line is None:
            return
        self.line, self.carried, self.cursor = line, '', len(line)
        self._render()
