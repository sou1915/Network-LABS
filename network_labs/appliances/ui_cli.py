"""A device's CLI inside the workbench, as in Packet Tracer: one console per device, typed straight after the prompt.

« Press RETURN to get started! », then the device's prompt. « ? » answers at once and gives the typed line back,
Tab completes the word, ↑/↓ (or Ctrl+P/Ctrl+N) recall earlier lines, Ctrl+Z ends configuration, and long output
stops at « --More-- » (space: a page, Return: a line, any other key: stop). A pasted block (Ctrl+V, or the middle
button) is typed line after line, each sent once the previous one is answered, as a configuration pasted into a real
console; past output and the prompt are never edited. « cls » / « clear » empty the screen. Lines go to the lab's console server
(console_server.py, started with the lab); requests run in a thread and Tk is only touched here.
"""
import queue
import re
import threading
import tkinter as tk
import uuid

from . import console_server

BACKGROUND, FOREGROUND, ERROR = '#ffffff', '#000000', '#b00020'  # black on white, as Packet Tracer's CLI tab
PAGE = 24


class ConsoleWindow:
    def __init__(self, parent, lab, node, font='DejaVu Sans Mono', request=None, on_close=None, status='', synchronous=False,
                 docked=False):
        self.lab, self.node = lab, node
        self.request = request or (lambda payload: console_server.request(lab, payload))
        self.session = uuid.uuid4().hex
        self.history, self.position = [], 0
        self.results = queue.Queue()
        self.busy = False
        self.started = False  # « Press RETURN to get started! » until the first Return
        self.prompt = ''
        self.paging = None  # lines still to show after « --More-- »
        self.more = ' --More-- '  # the pager's marker, as the vendor prints it (Junos: ---(more)---)
        self.hidden = ''  # what is typed at « Password: », never shown
        self.opened_once = False
        self.pasted = []  # the lines of a paste still to send, one after the previous one's answer (as typed)
        self.paste_id = None  # the timer that types the paste's next line
        self.on_close = on_close
        self.synchronous = synchronous  # the project's CLI answers at once, in Tk's thread (it may redraw the plan)
        if docked:  # a tab of the workbench's panel under the canvas (ui_dock)
            self.window = tk.Frame(parent, bg=BACKGROUND)
        else:
            self.window = tk.Toplevel(parent)
            self.window.title(f'{node}')
            self.window.geometry('820x540')
            self.window.minsize(480, 280)
            self.window.configure(bg=BACKGROUND)
            self.window.protocol('WM_DELETE_WINDOW', self.close)
        frame = tk.Frame(self.window, bg=BACKGROUND)
        frame.pack(fill='both', expand=True)
        # A header band: the device and its terminal, then whether lines go to the running device or to the project.
        # Docked: a quiet line under the panel's tab, which already names the device.
        live = status.startswith('micro-VM en marche')
        shade, ink = ('#ffffff', '#56728a') if docked else ('#223344', '#a9bccf')
        band = tk.Frame(frame, bg=shade, padx=10, pady=4 if docked else 5)
        band.pack(fill='x')
        if not docked:
            tk.Label(band, text=f'⌨  {node}', bg=shade, fg='white', font=('DejaVu Sans', 10, 'bold')).pack(side='left')
        if live:
            chip = ('#1f7bbf' if docked else '#2e9d5b', '#ffffff')
        else:
            chip = ('#eef6fd', '#2f5f86') if docked else ('#3a4d61', '#ffffff')
        tk.Label(band, text='● équipement en marche' if live else '○ lab arrêté · projet', bg=chip[0], fg=chip[1],
                 font=('DejaVu Sans', 8, 'bold'), padx=8, pady=1).pack(side='left', padx=(0 if docked else 10, 10))
        detail = status.split(' : ', 1)[1] if ' : ' in status else status
        tk.Label(band, text=detail, bg=shade, fg=ink, font=('DejaVu Sans', 8), anchor='w').pack(side='left', fill='x')
        if docked:
            tk.Frame(frame, bg='#dcebf7', height=1).pack(fill='x')
        self.text = tk.Text(frame, bg=BACKGROUND, fg=FOREGROUND, insertbackground=FOREGROUND, font=(font, 10), relief='flat',
                            wrap='char', padx=6, pady=4, undo=False)
        scroll = tk.Scrollbar(frame, command=self.text.yview)
        self.text.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        self.text.pack(side='left', fill='both', expand=True)
        self.text.tag_configure('error', foreground=ERROR)
        self.entry = self.text  # where the keyboard goes (kept for callers that focus it)
        self.text.mark_set('input', 'end-1c')
        self.text.mark_gravity('input', 'left')
        for sequence, handler in (('<Return>', self.submit), ('<KP_Enter>', self.submit), ('<Tab>', self.complete),
                                  ('<question>', self.help), ('<Up>', lambda e: self.recall(-1)),
                                  ('<Down>', lambda e: self.recall(1)), ('<Control-p>', lambda e: self.recall(-1)),
                                  ('<Control-n>', lambda e: self.recall(1)), ('<Control-z>', self.control_z),
                                  ('<Control-a>', lambda e: self.home()), ('<Control-e>', lambda e: self.end()),
                                  ('<Home>', lambda e: self.home()), ('<BackSpace>', self.backspace), ('<Key>', self.key),
                                  ('<<Paste>>', self.paste), ('<<PasteSelection>>', lambda e: self.paste(e, selection=True)),
                                  ('<<Cut>>', self.cut)):
            self.text.bind(sequence, handler)
        self.write('\n\n\nPress RETURN to get started!\n\n\n')
        self.poll_id = self.window.after(50, self.poll)
        self.window.bind('<Destroy>', self.stop_polling, add='+')  # closed with the workbench: no timer left behind
        self.text.focus_set()

    def stop_polling(self, event=None):
        if event is not None and event.widget is not self.window:
            return
        for ident in (self.poll_id, self.paste_id):  # no timer outlives the window
            if ident is None:
                continue
            try:
                self.window.after_cancel(ident)
            except tk.TclError:
                pass
        self.paste_id = None

    # ---- the editable line ----

    def typed(self):
        return self.text.get('input', 'end-1c')

    def set_typed(self, value):
        self.text.delete('input', 'end')
        self.text.insert('end', value)
        self.text.mark_set('insert', 'end-1c')
        self.text.see('end')

    def secret(self):
        """At « Password: » nothing typed is shown, as on IOS."""
        return self.prompt.startswith('Password')

    def protect(self):
        """A selection that reaches into past output or the prompt is let go: Backspace, Delete, typing or Cut would
        otherwise delete it with the selection (only the line being typed can be edited)."""
        if self.text.tag_ranges('sel') and self.text.compare('sel.first', '<', 'input'):
            self.text.tag_remove('sel', '1.0', 'end')

    def key(self, event):
        if self.paging is not None:
            return self.page(event.keysym)
        if self.busy:
            return 'break'
        if (event.char and event.char.isprintable()) or event.keysym in ('Delete', 'BackSpace'):
            self.protect()  # not for Ctrl+C: copying past output keeps its selection
        if self.secret() and event.char and event.char.isprintable():
            self.hidden += event.char
            return 'break'
        if event.char and event.char.isprintable() and self.text.compare('insert', '<', 'input'):
            self.text.mark_set('insert', 'end-1c')  # typing always goes to the line being edited
        if event.keysym in ('Delete',) and self.text.compare('insert', '<', 'input'):
            return 'break'
        return None

    def backspace(self, event=None):
        self.protect()
        if self.secret():
            self.hidden = self.hidden[:-1]
            return 'break'
        if self.busy or self.paging is not None or self.text.compare('insert', '<=', 'input'):
            return 'break'
        return None

    def home(self):
        self.text.mark_set('insert', 'input')
        return 'break'

    def end(self):
        self.text.mark_set('insert', 'end-1c')
        return 'break'

    def write(self, text, tag=None):
        self.text.insert('end', text, tag or ())
        self.text.mark_set('input', 'end-1c')
        self.text.mark_set('insert', 'end-1c')
        self.text.see('end')

    def cut(self, event=None):
        """Cut: the selection is copied; it is removed only from the line being typed."""
        if self.text.tag_ranges('sel') and self.text.compare('sel.first', '<', 'input'):
            self.text.event_generate('<<Copy>>')
            return 'break'
        return None

    def paste(self, event=None, selection=False):
        """Pasted text (Ctrl+V, or the middle button: the selection) goes to the line being typed, never under the
        pointer; each line it holds is sent in turn, after the previous one's answer, as if typed. What follows the last
        line break stays on the line, unsent."""
        try:
            text = self.text.selection_get(selection='PRIMARY') if selection else self.text.clipboard_get()
        except tk.TclError:
            return 'break'
        if self.busy or self.paging is not None or self.pasted:
            return 'break'
        lines = text.replace('\r\n', '\n').replace('\r', '\n').replace('\t', ' ').split('\n')
        self.protect()
        if not self.started:  # « Press RETURN to get started! »: the console opens, then the lines follow
            self.pasted = lines  # the last part, without a line break, is only typed
            self.submit()
            return 'break'
        if self.secret():
            self.hidden += lines[0]
        else:
            self.text.mark_set('insert', 'end-1c')
            self.text.insert('end', lines[0])
            self.text.see('end')
        if len(lines) > 1:
            self.pasted = lines[1:]
            self.submit()
        return 'break'

    def paste_soon(self):
        """The paste's next line, once Tk is idle again: one timer at a time, cancelled with the window."""
        if self.paste_id is None:
            self.paste_id = self.window.after(1, self.next_pasted)

    def next_pasted(self):
        """The next line of a paste, once the previous one is answered (the last part, without a line break, is only typed)."""
        self.paste_id = None
        if not self.pasted or self.busy or self.paging is not None or not self.started or not self.window.winfo_exists():
            return
        line = self.pasted.pop(0)
        if not self.pasted:
            if self.secret():
                self.hidden += line
            elif line:
                self.set_typed(self.typed() + line)
            return
        if self.secret():
            self.hidden = line
        else:
            self.set_typed(line)
        self.submit()

    # ---- requests (thread) and replies (Tk) ----

    def send(self, payload, then):
        self.busy = True
        if self.synchronous:
            try:
                reply = self.request(payload)
            except (OSError, ValueError) as error:
                reply = {'ok': False, 'error': f'% {error}'}
            self.busy = False
            return then(reply)

        def work():
            try:
                reply = self.request(payload)
            except (OSError, ValueError) as error:
                reply = {'ok': False, 'error': f'% Consoles du lab injoignables ({error}). Démarrer le lab ou « État ».'}
            self.results.put((then, reply))
        threading.Thread(target=work, daemon=True).start()

    def poll(self):
        try:
            while True:
                then, reply = self.results.get_nowait()
                self.busy = False
                if self.window.winfo_exists():
                    then(reply)
        except queue.Empty:
            pass
        if self.window.winfo_exists():
            self.poll_id = self.window.after(50, self.poll)

    def opened(self, reply):
        if not reply['ok']:
            self.write(reply['error'] + '\n', 'error')
            self.started = False
            return
        self.prompt = reply['prompt']  # as the device prints it: R1# (IOS), admin@R1> with its space (Junos), root@PC1:~#
        self.more = reply.get('more') or ' --More-- '
        if reply.get('greeting'):
            self.write(reply['greeting'] + '\n')  # the banner motd, « User Access Verification », Windows' first lines
        self.write(self.prompt)
        if self.pasted:
            self.paste_soon()

    def answered(self, reply, keep=''):
        if not reply['ok']:
            self.write(reply['error'] + '\n', 'error')
            return self.prompt_line(keep)
        if reply.get('closed'):
            name = re.match(r'[^\s(>#:]+', self.prompt)  # the hostname the prompt showed (hostname may have changed it)
            name = name[0] if name and not self.prompt.startswith('Password') else self.node
            self.started, self.prompt, self.pasted = False, '', []
            return self.write(f'\n{name} con0 is now available\n\n\n\n\n\nPress RETURN to get started.\n\n\n')
        self.prompt = reply['prompt']
        if reply.get('reply') == '\f':  # cls / clear: an empty screen, then the prompt
            self.text.delete('1.0', 'end')
            self.text.mark_set('input', 'end-1c')
            return self.prompt_line(keep)
        lines = reply['reply'].split('\n') if reply.get('reply') else []
        self.show(lines, keep)

    def show(self, lines, keep=''):
        """Output, a page at a time, then the prompt (and the line kept after « ? »)."""
        if len(lines) > PAGE and not self.pasted:  # a paste runs on without « --More -- »
            for line in lines[:PAGE]:
                self.write(line + '\n', 'error' if line.startswith('%') else None)
            self.paging = (lines[PAGE:], keep)
            return self.write(self.more)
        for line in lines:
            self.write(line + '\n', 'error' if line.startswith('%') else None)
        self.prompt_line(keep)

    def prompt_line(self, keep=''):
        """The prompt, then the editable line (holding KEEP, the line typed before « ? »)."""
        self.write(self.prompt)
        self.set_typed(keep)
        if self.pasted and not keep:
            self.paste_soon()

    def page(self, key):
        """At « --More-- »: space shows a page, Return one line, any other key stops (as on IOS)."""
        rest, keep = self.paging
        self.paging = None
        self.text.delete(f'input-{len(self.more)}c', 'input')  # the « --More-- » marker
        self.text.mark_set('input', 'end-1c')
        if key == 'space':
            self.show(rest, keep)
        elif key in ('Return', 'KP_Enter'):
            self.write(rest[0] + '\n', 'error' if rest[0].startswith('%') else None)
            if rest[1:]:
                self.paging = (rest[1:], keep)
                self.write(self.more)
            else:
                self.prompt_line(keep)
        else:
            self.write('\n')
            self.prompt_line(keep)
        return 'break'

    # ---- keys ----

    def submit(self, event=None):
        if self.paging is not None:
            return self.page('Return')
        if self.busy:
            return 'break'
        if not self.started:
            if not self.opened_once:  # the first time only: « Press RETURN to get started! » gives way to the console
                self.text.delete('1.0', 'end')
            self.started = self.opened_once = True
            self.send({'op': 'open', 'session': self.session, 'node': self.node}, self.opened)
            return 'break'
        text = self.hidden if self.secret() else self.typed()
        self.hidden = ''
        self.write('\n')
        if text.strip() and not self.secret():
            self.history.append(text)
        self.position = len(self.history)
        self.send({'op': 'line', 'session': self.session, 'node': self.node, 'text': text}, self.answered)
        return 'break'

    def help(self, event=None):
        """« ? » as on IOS: printed after the line, the answer below, then the prompt and the same line again."""
        if self.busy or not self.started or self.paging is not None:
            return 'break'
        if self.secret():  # at « Password: » a ? is part of the password, not a question
            self.hidden += '?'
            return 'break'
        text = self.typed()
        self.write('?\n')
        self.send({'op': 'line', 'session': self.session, 'node': self.node, 'text': text + '?'},
                  lambda reply: self.answered(reply, keep=text))
        return 'break'

    def complete(self, event=None):
        if self.busy or not self.started or self.paging is not None:
            return 'break'
        text = self.typed()

        def done(reply):
            words = reply.get('words', []) if reply['ok'] else []
            if len(words) == 1:
                partial = '' if text.endswith(' ') else text.split(' ')[-1]
                self.set_typed(text[:len(text) - len(partial)] + words[0] + ' ')
            else:
                self.window.bell()  # IOS completes only a unique word
        self.send({'op': 'complete', 'session': self.session, 'node': self.node, 'text': text}, done)
        return 'break'

    def control_z(self, event=None):
        if self.paging is not None:
            return self.page('Control-z')  # ends the listing, as any key but space and Return (it left the pager open)
        if self.busy or not self.started or self.secret():
            return 'break'
        self.write('^Z\n')
        self.send({'op': 'line', 'session': self.session, 'node': self.node, 'text': 'end'}, self.answered)
        return 'break'

    def recall(self, step):
        if self.paging is not None:
            return self.page('Up' if step < 0 else 'Down')  # ends the listing, as any key but space and Return
        if not self.history or not self.started or self.busy or self.secret():  # (a past command shown at « Password: »)
            return 'break'
        self.position = max(0, min(len(self.history), self.position + step))
        self.set_typed(self.history[self.position] if self.position < len(self.history) else '')
        return 'break'

    def close(self):
        try:
            self.request({'op': 'close', 'session': self.session, 'node': self.node})
        except (OSError, ValueError):
            pass
        if self.window.winfo_exists():
            self.window.after_cancel(self.poll_id)  # its answers' timer goes with it
            self.window.destroy()
        if self.on_close:
            self.on_close(self.node)
