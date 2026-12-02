"""The panel under the canvas that holds the device terminals and the packet simulation, one tab each, so nothing opens
in a separate window and the drawing stays in view (the simulation's envelopes move on it). A tab's × closes it, ▾ folds
the panel down to its tabs and ▴ gives it most of the height; the panel leaves the window with its last tab."""
import tkinter as tk

from .design import COLOURS

PANEL, SIDEBAR, LINE, TEXT, MUTED, BLUE = (COLOURS[key] for key in ('PANEL', 'SIDEBAR', 'LINE', 'TEXT', 'MUTED', 'BLUE'))
HEIGHT = 300  # the panel's usual height
STRIP = 34  # its tab strip
LOG = 210  # the lab's log, under it when shown


class Dock:
    def __init__(self, workbench):
        self.workbench, self.paned, font = workbench, workbench.content, workbench.font
        self.frame = tk.Frame(self.paned, bg=PANEL)
        strip = tk.Frame(self.frame, bg=SIDEBAR, height=STRIP)
        strip.pack(fill='x')
        strip.pack_propagate(False)
        tk.Frame(self.frame, bg=LINE, height=1).pack(fill='x')
        self.tabs = tk.Frame(strip, bg=SIDEBAR)
        self.tabs.pack(side='left', fill='y', padx=(8, 0))
        self.buttons = {}
        for key in ('close', 'tall', 'fold'):
            button = tk.Label(strip, text='✕', bg=SIDEBAR, fg=MUTED, font=(font, 11), padx=9, cursor='hand2')
            button.pack(side='right', fill='y')
            button.bind('<Button-1>', lambda event, key=key: self.pressed(key))
            button.bind('<Enter>', lambda event, key=key: self.hover(key, True))
            button.bind('<Leave>', lambda event, key=key: self.hover(key, False))
            self.buttons[key] = button
        self.body = tk.Frame(self.frame, bg=PANEL)
        self.body.pack(fill='both', expand=True)
        self.font = font
        self.pages = {}  # key: (page, tab, its title, its ×, its underline, close)
        self.current = None
        self.size = 'normal'  # normal, tall or folded
        self.paint_buttons()

    # ---- tabs ----
    def add(self, key, title, page, close, icon='⌨'):
        """A page built in self.body (a terminal, the simulation) becomes a tab; destroying the page closes the tab."""
        tab = tk.Frame(self.tabs, bg=SIDEBAR, cursor='hand2')
        tab.pack(side='left', fill='y', padx=(0, 2))
        label = tk.Label(tab, text=f'{icon}  {title}', bg=SIDEBAR, fg=MUTED, font=(self.font, 9, 'bold'), padx=10)
        label.pack(side='left', fill='y')
        cross = tk.Label(tab, text='×', bg=SIDEBAR, fg=MUTED, font=(self.font, 11), padx=6, cursor='hand2')
        cross.pack(side='left', fill='y')
        line = tk.Frame(tab, bg=SIDEBAR, height=2)
        line.place(relx=0, rely=1, relwidth=1, anchor='sw')
        for widget in (tab, label):
            widget.bind('<Button-1>', lambda event, key=key: self.select(key))
        cross.bind('<Button-1>', lambda event: close())
        page.bind('<Destroy>', lambda event, key=key, page=page: event.widget is page and self.forget(key), add='+')
        self.pages[key] = (page, tab, label, cross, line, close)
        self.show()
        self.select(key)

    def has(self, key):
        return key in self.pages and self.pages[key][0].winfo_exists()

    def title(self, key):
        return self.pages[key][2].cget('text').split('  ', 1)[-1]

    def select(self, key):
        if key not in self.pages:
            return
        if self.current in self.pages and self.current != key:
            self.pages[self.current][0].pack_forget()
        self.current = key
        self.pages[key][0].pack(in_=self.body, fill='both', expand=True)
        for name, (page, tab, label, cross, line, close) in self.pages.items():
            chosen = name == key
            for widget in (tab, label, cross):
                widget.configure(bg=PANEL if chosen else SIDEBAR)
            label.configure(fg=TEXT if chosen else MUTED)
            line.configure(bg=BLUE if chosen else SIDEBAR)
        if self.size == 'folded':
            self.resize('normal')
        self.show()
        self.page_changed()

    def forget(self, key):
        """A page went (its × or its own close): its tab goes; the panel leaves the window with its last tab."""
        found = self.pages.pop(key, None)
        if found is None:
            return
        try:
            found[1].destroy()
            if self.current == key:
                self.current = None
                if self.pages:
                    self.select(list(self.pages)[-1])
            if not self.pages:
                self.hide()
        except tk.TclError:  # the workbench is closing
            pass

    def close_all(self):
        for found in list(self.pages.values()):
            found[-1]()

    # ---- the panel ----
    def shown(self):
        try:
            return str(self.frame) in [str(pane) for pane in self.paned.panes()]
        except tk.TclError:
            return False

    def show(self):
        if self.shown():
            return
        if len(self.paned.panes()) > 1:
            self.paned.insert(1, self.frame, weight=0)  # under the canvas, above the log
        else:
            self.paned.add(self.frame, weight=0)
        self.size = 'normal'
        self.paint_buttons()
        self.paned.after_idle(self.fit)
        self.page_changed()

    def hide(self):
        if self.shown():
            self.paned.forget(self.frame)
            self.page_changed()

    def page_changed(self):
        """The panel came, went or changed size: the device dock makes room for it, the lab fits the canvas again."""
        for name in ('arrange_device_dock', 'sync_mode'):  # the device dock makes room, « Simuler » lights or not
            follow = getattr(self.workbench, name, None)
            if follow is not None:
                follow()
        guide = getattr(self.workbench, 'guide', None)
        if guide is not None:
            guide.refresh()  # put away while the panel is open
        self.refit_canvas()

    def refit_canvas(self):
        workbench = self.workbench
        if getattr(workbench, 'graph', None) and not getattr(workbench, 'view_moved', False):
            workbench.window.after(80, workbench.fit_view)  # the canvas changed height: the whole lab in view again

    def fit(self):
        """The sash above the panel (and the one above the log): set from the panel's size, each time the window
        changes size."""
        if not self.shown():
            return
        height = self.paned.winfo_height()
        log = len(self.paned.panes()) > 2
        room = height - (LOG if log else 0)
        wanted = {'folded': STRIP + 1, 'tall': room - 140, 'normal': min(HEIGHT, int(room * .5))}[self.size]
        if log:
            self.paned.sashpos(1, room)
        self.paned.sashpos(0, max(120, room - wanted))

    def resize(self, size):
        self.size = size
        self.paint_buttons()
        self.fit()
        self.page_changed()

    def pressed(self, key):
        if key == 'close':
            self.close_all()
        elif key == 'tall':
            self.resize('normal' if self.size == 'tall' else 'tall')
        else:
            self.resize('normal' if self.size == 'folded' else 'folded')

    def paint_buttons(self):
        """Open: – folds, ▴ enlarges (▾ gives the usual height back). Folded: ▴ opens it again."""
        self.buttons['fold'].configure(text='▴' if self.size == 'folded' else '–')
        self.buttons['tall'].configure(text='▾' if self.size == 'tall' else '▴')
        if self.size == 'folded':
            self.buttons['tall'].pack_forget()
        elif not self.buttons['tall'].winfo_ismapped():
            self.buttons['tall'].pack(side='right', fill='y', after=self.buttons['close'])

    def tip(self, key):
        if key == 'close':
            return 'Fermer tous les onglets'
        if key == 'tall':
            return 'Taille normale' if self.size == 'tall' else 'Agrandir le panneau'
        return 'Déplier le panneau' if self.size == 'folded' else 'Replier le panneau'

    def hover(self, key, inside):
        button = self.buttons[key]
        button.configure(fg=TEXT if inside else MUTED)
        tips = getattr(self.workbench, 'tips', None)
        if tips is None:
            return
        if inside:
            tips.later(button, self.tip(key), button.winfo_rootx() - 150, button.winfo_rooty() + STRIP)
        else:
            tips.cancel()
