"""The simulation mode window, as Packet Tracer's: choose a source and a destination, then step (or play) through every
frame of the ping. Each step moves envelopes along the cables of the drawing (amber ARP, magenta ICMP, a red cross
where a packet is dropped); the event list shows each frame (step, last device, at device, type) and the selected
frame's headers and what the device does with it. Computed by the network model (packet_sim), on the project: the
same path as « ping », a lab running or not.
"""
import tkinter as tk
from tkinter import ttk

from ..layout import fluid
from . import packet_sim

COLOURS = {'ARP': '#e8a317', 'ICMP': '#c2187a', 'DROP': '#d64541'}
FRAMES = 18  # animation frames per step
FRAME_MS = 28


class SimulationWindow:
    def __init__(self, workbench, font=None, parent=None):
        """In its own window, or (parent given) as a tab of the workbench's panel under the canvas (ui_dock)."""
        from .reference_theme import BG, MUTED, PANEL, TEXT
        font = font or getattr(workbench, 'font', 'DejaVu Sans')
        self.workbench, self.font = workbench, font
        self.events, self.steps, self.position, self.playing = [], [], 0, False
        self.timers = set()  # pending frames and steps: cancelled when the panel goes away
        docked = parent is not None
        if docked:
            self.window = tk.Frame(parent, bg=BG)
        else:
            self.window = tk.Toplevel(workbench.window)
            self.window.title('Simulation')
            self.window.geometry('800x580')
            self.window.minsize(600, 400)
            self.window.configure(bg=BG)
            self.window.protocol('WM_DELETE_WINDOW', self.close)
            band = tk.Frame(self.window, bg='#223344', padx=12, pady=7)
            band.pack(fill='x')
            tk.Label(band, text='✉  Simulation', bg='#223344', fg='white', font=(font, 11, 'bold')).pack(side='left')
            tk.Label(band, text='chaque trame du ping, câble par câble · calculée par le modèle du projet', bg='#223344',
                     fg='#a9bccf', font=(font, 8)).pack(side='left', padx=12)
            self.legend(band, '#223344', '#d6e2ee')
        self.window.bind('<Destroy>', self.cancel_timers, add='+')  # closed with the workbench, or its tab
        card = tk.Frame(self.window, bg=PANEL, padx=12, pady=6 if docked else 8, highlightthickness=0 if docked else 1,
                        highlightbackground='#dfe7f0')
        card.pack(fill='x', padx=10, pady=(4, 2) if docked else (10, 6))
        nodes = [n for n in workbench.graph['nodes'] if n['role'] in ('host', 'router', 'firewall', 'switch')]
        names = [n['name'] for n in nodes]
        tk.Label(card, text='Source', bg=PANEL, fg=MUTED, font=(font, 8, 'bold')).grid(row=0, column=0, sticky='w')
        self.source = ttk.Combobox(card, values=names, width=12, state='readonly', style='Native.TCombobox', font=(font, 9),
                                   postcommand=lambda: self.source.configure(values=self.devices()))  # as the project is now
        self.source.grid(row=1, column=0, sticky='w', padx=(0, 12))
        if names:
            selected = workbench.nodes.selection() if hasattr(workbench, 'nodes') else ()
            hosts = [n['name'] for n in nodes if n['role'] == 'host']
            # The device chosen on the canvas if it is a host, else the first host (a ping starts from a PC), else the first.
            self.source.set(selected[0] if selected and selected[0] in hosts else hosts[0] if hosts else names[0])
        tk.Label(card, text='Destination · adresse IP ou équipement', bg=PANEL, fg=MUTED, font=(font, 8, 'bold')).grid(
            row=0, column=1, columnspan=2, sticky='w')  # over the button too: the box's column is no wider than the box
        self.destination = ttk.Combobox(card, values=self.targets(), width=30, style='Native.TCombobox', font=(font, 9),
                                        postcommand=lambda: self.destination.configure(values=self.targets()))
        self.destination.grid(row=1, column=1, sticky='w', padx=(0, 12))
        ttk.Button(card, text='✉  Ajouter le ping', command=self.load, style='Native.Primary.TButton').grid(row=1, column=2, sticky='w')
        self.legend_box = None
        if docked:  # the colours' legend beside the choices: the line below keeps its room for the step's status
            self.legend_box = legend = tk.Frame(card, bg=PANEL)
            legend.grid(row=1, column=3, sticky='e')
            card.columnconfigure(3, weight=1)
            self.legend(legend, PANEL, MUTED)
        self.full_row, self.narrow = None, False
        card.bind('<Configure>', self.fit, add='+')
        controls = tk.Frame(self.window, bg=BG, padx=10)
        controls.pack(fill='x')
        self.back = ttk.Button(controls, text='◀  Retour', command=self.step_back, style='Native.TButton')
        self.forward = ttk.Button(controls, text='Capture / Avancer  ▶', command=self.step_forward, style='Native.Primary.TButton')
        self.play = ttk.Button(controls, text='▶▶  Lecture', command=self.toggle_play, style='Native.TButton')
        self.reset = ttk.Button(controls, text='⟲  Réinitialiser', command=self.restart, style='Native.TButton')
        # In a narrow dock the buttons keep their symbol only (fit) and name themselves under the pointer.
        self.labels = {self.back: ('◀  Retour', '◀'), self.forward: ('Capture / Avancer  ▶', 'Avancer  ▶'),
                       self.play: ('▶▶  Lecture', '▶▶'), self.reset: ('⟲  Réinitialiser', '⟲')}
        for button in (self.back, self.forward, self.play, self.reset):
            button.pack(side='left', padx=(0, 6), pady=4)
            button.bind('<Enter>', lambda event, button=button: self.tip(button), add='+')
            button.bind('<Leave>', lambda event: self.untip(), add='+')
        self.status = tk.StringVar(value='Choisir la source et la destination, puis « Ajouter le ping ».')
        status = tk.Label(controls, textvariable=self.status, bg=BG, fg=MUTED, font=(font, 9), anchor='w', justify='left')
        status.pack(side='left', fill='x', expand=True, padx=6)
        fluid(status)  # wrapped beside the buttons when the dock is narrow
        body = ttk.PanedWindow(self.window, orient='horizontal' if docked else 'vertical')  # docked: little height, much width
        body.pack(fill='both', expand=True, padx=10, pady=(2, 8) if docked else (4, 10))
        table = tk.Frame(body, bg=PANEL, highlightthickness=1, highlightbackground='#dfe7f0')
        self.list = ttk.Treeview(table, columns=('step', 'last', 'at', 'type'), show='headings', height=9, selectmode='browse',
                                 style='Native.Treeview')
        widths = (40, 80, 80, 190) if docked else (50, 150, 150, 220)  # docked: the list beside the details
        for (column, title), width in zip((('step', 'Pas'), ('last', 'Depuis'), ('at', 'Vers'), ('type', 'Type')), widths):
            self.list.heading(column, text=title, anchor='w')
            self.list.column(column, width=width, anchor='w')
        for kind, colour in COLOURS.items():
            self.list.tag_configure(kind, foreground=colour)
        self.list.tag_configure('future', foreground='#9aa8b8')
        scroll = ttk.Scrollbar(table, command=self.list.yview, style='Native.Vertical.TScrollbar')
        self.list.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        self.list.pack(fill='both', expand=True)
        self.list.bind('<<TreeviewSelect>>', lambda _: self.show_details())
        body.add(table, weight=3)
        self.details = tk.Text(body, height=8, font=('DejaVu Sans Mono', 9), wrap='word', relief='flat', bg=PANEL, fg=TEXT,
                               padx=10, pady=8, highlightthickness=1, highlightbackground='#dfe7f0')
        if docked:
            self.details.configure(width=48)  # the list keeps the room its columns need
        self.details.tag_configure('title', font=(font, 10, 'bold'))
        self.details.insert('1.0', 'Les en-têtes de la trame choisie (Ethernet, ARP ou IP et ICMP) et ce que fait l’équipement '
                                   's’affichent ici.')
        body.add(self.details, weight=2)
        self.update_buttons()

    def fit(self, event):
        """A narrow dock (a 960-pixel window): a shorter destination box, no legend and the step buttons by their symbol,
        so « Ajouter le ping » and every step stay in sight."""
        if self.full_row is None:
            self.full_row = event.widget.winfo_reqwidth()  # the row as built: the legend and a 30-character destination
        narrow = event.width < self.full_row
        if narrow == self.narrow:
            return
        self.narrow = narrow
        self.destination.configure(width=16 if narrow else 30)
        for button, (full, short) in self.labels.items():  # the theme's 11-character minimum would keep them wide
            button.configure(text=short if narrow else full, width=-4 if narrow else '')
        if self.legend_box is not None and narrow:
            self.legend_box.grid_remove()
        elif self.legend_box is not None:
            self.legend_box.grid()

    def tip(self, button):
        tips = getattr(self.workbench, 'tips', None)
        full, short = self.labels[button]
        if tips is not None and str(button.cget('text')) == short:
            tips.later(button, full.strip('◀▶⟲ '), button.winfo_rootx(), button.winfo_rooty() - 30)

    def untip(self):
        tips = getattr(self.workbench, 'tips', None)
        if tips is not None:
            tips.cancel()

    def legend(self, parent, background, ink):
        legend = tk.Frame(parent, bg=background)
        legend.pack(side='right')
        for kind, label in (('ARP', 'ARP'), ('ICMP', 'ICMP'), ('DROP', 'abandon')):
            tk.Label(legend, text='■', bg=background, fg=COLOURS[kind], font=(self.font, 10)).pack(side='left')
            tk.Label(legend, text=label, bg=background, fg=ink, font=(self.font, 8)).pack(side='left', padx=(1, 8))

    def devices(self):
        """The sources to choose from: the devices of the project as drawn now (added or removed since the panel opened)."""
        return [n['name'] for n in self.workbench.graph['nodes'] if n['role'] in ('host', 'router', 'firewall', 'switch')]

    def targets(self):
        """The destination list: each device with its IPv4 addresses (« WEB · 198.51.100.10 »)."""
        found = []
        try:
            spec = self.workbench.editing_spec()
        except ValueError:
            return found
        for node in spec['nodes']:
            values = [*node['interfaces'].values(), *(s.get('address') for s in (node.get('subinterfaces') or {}).values()),
                      *(s.get('address') for s in (node.get('svis') or {}).values())]
            found += [f"{node['name']} · {v.split('/')[0]}" for v in values if v]
        return found

    def destination_address(self, spec):
        """The typed destination as an IPv4 address: an address, « NAME · ADDRESS » from the list, or a device's name."""
        import ipaddress
        text = self.destination.get().strip()
        if ' · ' in text:
            text = text.rsplit(' · ', 1)[1]
        try:
            return str(ipaddress.IPv4Address(text))
        except ValueError:
            pass
        node = next((n for n in spec['nodes'] if n['name'].lower() == text.lower()), None)
        if node is None:
            raise ValueError(f'« {text} » : une adresse IPv4 (ex. 192.168.1.10) ou le nom d’un équipement.' if text
                             else 'choisir une destination.')
        address = next((v for v in node['interfaces'].values() if v), None)
        if address is None:
            raise ValueError(f'{node["name"]} n’a pas d’adresse IPv4.')
        return address.split('/')[0]

    # ---- the ping ----

    def load(self, source=None, destination=None):
        if source:
            self.source.set(source)
        if destination:
            self.destination.delete(0, 'end')
            self.destination.insert(0, destination)
        try:
            spec = self.workbench.editing_spec()
            result = packet_sim.simulate(spec, self.source.get(), self.destination_address(spec))
        except ValueError as error:
            self.status.set('Impossible : ' + str(error))
            return
        self.events = result['events']
        self.steps = sorted({e['step'] for e in self.events})
        self.position = 0
        self.outcome = result
        self.list.delete(*self.list.get_children())
        for index, event in enumerate(self.events):
            kind = event['kind']
            text = 'ARP' if kind == 'ARP' else 'ICMP' if kind == 'ICMP' else '✗ abandonné'
            self.list.insert('', 'end', iid=str(index), values=(event['step'], event['from'], event['to'],
                                                                  f'{text} · {event["what"]}'), tags=('future',))
        self.status.set(f'{len(self.steps)} pas · Capture / Avancer pour suivre la première trame.')
        self.clear_envelopes()
        self.update_buttons()

    def restart(self):
        self.playing = False
        self.position = 0
        self.clear_envelopes()
        for item in self.list.get_children():
            self.list.item(item, tags=('future',))
        self.update_buttons()

    # ---- stepping ----

    def step_forward(self):
        if self.position >= len(self.steps):
            return self.finish()
        self.position += 1
        self.mark()
        self.animate(self.current(), 0)
        self.update_buttons()

    def step_back(self):
        if self.position == 0:
            return
        self.position -= 1
        self.mark()
        self.clear_envelopes()
        if self.position:
            self.draw_envelopes(self.current(), 1.0)
        self.update_buttons()

    def toggle_play(self):
        self.playing = not self.playing
        self.play.configure(text='⏸ Pause' if self.playing else '▶▶ Lecture')
        if self.playing:
            self.tick()

    def tick(self):
        if not self.playing or not self.window.winfo_exists():
            return
        if self.position >= len(self.steps):
            self.playing = False
            self.play.configure(text='▶▶ Lecture')
            return self.finish()
        self.step_forward()
        self.later(FRAMES * FRAME_MS + 450, self.tick)

    def later(self, delay, callback, *args):
        """CALLBACK after DELAY ms, unless the panel goes away first (a timer left behind would call a deleted command)."""
        def run():
            self.timers.discard(handle[0])
            callback(*args)
        handle = [self.window.after(delay, run)]
        self.timers.add(handle[0])

    def cancel_timers(self, event=None):
        if event is not None and event.widget is not self.window:
            return
        for timer in list(self.timers):
            try:
                self.window.after_cancel(timer)
            except tk.TclError:
                pass
        self.timers.clear()

    def current(self):
        step = self.steps[self.position - 1]
        return [e for e in self.events if e['step'] == step]

    def finish(self):
        result = getattr(self, 'outcome', None)
        if result is not None:
            self.status.set('Ping réussi : la réponse est revenue à ' + self.source.get() + '.' if result['ok']
                            else 'Échec : ' + str(result['why']))

    def mark(self):
        """Steps done in their colour, the current one selected, those to come grey."""
        shown = None
        for index, event in enumerate(self.events):
            done = self.steps.index(event['step']) < self.position
            self.list.item(str(index), tags=(event['kind'],) if done else ('future',))
            if done and event['step'] == self.steps[self.position - 1] and shown is None:
                shown = str(index)
        if shown:
            self.list.selection_set(shown)
            self.list.see(shown)
        current = self.current() if self.position else []
        if current:
            event = current[0]
            self.status.set(f'Pas {self.position}/{len(self.steps)} · {event["what"]} · '
                            + (f'{len(current)} trames en même temps' if len(current) > 1 else f'{event["from"]} → {event["to"]}'))

    def show_details(self):
        selected = self.list.selection()
        self.details.delete('1.0', 'end')
        if not selected:
            return
        event = self.events[int(selected[0])]
        what = event['what']
        self.details.insert('end', f'{what[:1].upper() + what[1:]} · {event["from"]} → {event["to"]}\n', 'title')
        for layer, text in event['layers'].items():
            self.details.insert('end', f'{layer:<9}', 'title')
            self.details.insert('end', f' {text}\n')
        self.details.insert('end', '\nÀ l’arrivée : ', 'title')
        self.details.insert('end', event['arrival'] + '\n')

    def update_buttons(self):
        loaded = bool(self.steps)
        self.back.state(['!disabled'] if loaded and self.position else ['disabled'])
        self.forward.state(['!disabled'] if loaded and self.position < len(self.steps) else ['disabled'])
        self.play.state(['!disabled'] if loaded else ['disabled'])
        self.reset.state(['!disabled'] if loaded and self.position else ['disabled'])

    # ---- envelopes on the drawing ----

    def route_points(self, event):
        """The cable's drawn points from the event's sender to its receiver (canvas coordinates)."""
        workbench = self.workbench
        for index, (a, b) in enumerate(workbench.graph['links']):
            ends = (tuple(a), tuple(b))
            wanted = ((event['from'], event['from_port']), (event['to'], event['to_port']))
            if ends == wanted or ends == wanted[::-1]:
                coords = workbench.canvas.coords(workbench.link_shapes[index])
                points = list(zip(coords[::2], coords[1::2]))
                return points if ends == wanted else points[::-1]
        if event['kind'] == 'DROP':
            x, y = workbench.drawn_positions[event['to']]
            zoom = getattr(workbench, 'zoom', 1.)
            return [(x * zoom, y * zoom)]
        return None

    @staticmethod
    def along(points, fraction):
        if len(points) == 1:
            return points[0]
        lengths = [((x2 - x1) ** 2 + (y2 - y1) ** 2) ** .5 for (x1, y1), (x2, y2) in zip(points, points[1:])]
        goal, walked = sum(lengths) * fraction, 0.
        for (x1, y1), (x2, y2), length in zip(points, points[1:], lengths):
            if walked + length >= goal and length:
                part = (goal - walked) / length
                return x1 + (x2 - x1) * part, y1 + (y2 - y1) * part
            walked += length
        return points[-1]

    def clear_envelopes(self):
        self.workbench.canvas.delete('sim-envelope')

    def draw_envelopes(self, events, fraction):
        canvas = self.workbench.canvas
        self.clear_envelopes()
        for event in events:
            points = self.route_points(event)
            if not points:
                continue
            x, y = self.along(points, fraction)
            colour = COLOURS[event['kind']]
            if event['kind'] == 'DROP':
                canvas.create_line(x - 9, y - 9, x + 9, y + 9, fill=colour, width=4, tags=('sim-envelope',))
                canvas.create_line(x - 9, y + 9, x + 9, y - 9, fill=colour, width=4, tags=('sim-envelope',))
                continue
            canvas.create_rectangle(x - 10, y - 7, x + 10, y + 7, fill=colour, outline='white', width=1.5, tags=('sim-envelope',))
            canvas.create_line(x - 10, y - 7, x, y + 1, x + 10, y - 7, fill='white', width=1.5, tags=('sim-envelope',))
        canvas.tag_raise('sim-envelope')

    def animate(self, events, frame):
        if not self.window.winfo_exists() or not self.position or events != self.current():
            return
        self.draw_envelopes(events, frame / FRAMES)
        if frame < FRAMES:
            self.later(FRAME_MS, self.animate, events, frame + 1)

    def close(self):
        self.playing = False
        self.cancel_timers()
        self.clear_envelopes()
        if self.window.winfo_exists():
            self.window.destroy()
