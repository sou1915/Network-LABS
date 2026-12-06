"""« What to do next », in a small card at the canvas's bottom right (devices are laid out from the top left): the four
steps of a first lab (add devices, cable them, start the lab, test it), the step the project is at, one sentence on how
to do it and, where it helps, a link that does it (the cable tool, the start button, the ping simulation). It follows the
project as it changes; × puts it away and the gear menu brings it back."""
import tkinter as tk
from tkinter import font as tkfont

from .design import CANVAS, COLOURS
from .soft_widgets import rounded_box

STEPS = ('Ajouter', 'Câbler', 'Démarrer', 'Tester')
WIDTH = 470  # at most: on a narrow canvas the card takes the canvas's width less its margins


def next_step(graph, states, model=False, tested=False, dhcp=()):
    """The step a project is at (0-3, 4 once tested), what to do, and the action that does it (or None). DHCP: the
    devices that take their address from a DHCP server."""
    nodes, links = graph['nodes'], graph['links']
    if len(nodes) < 2:
        first = 'Ajoutez un premier équipement' if not nodes else 'Ajoutez un deuxième équipement'
        return 0, first + ' : un clic sur une carte du catalogue, sous le dessin (un PC et un switch, par exemple).', None
    cabled = {end[0] for link in links for end in link}
    loose = [n['name'] for n in nodes if n['name'] not in cabled]
    if loose:
        return 1, f'Reliez {loose[0]} : l’outil câble, puis un clic sur chacun des deux équipements.', ('cable', 'Câbler')
    running = any(state.get('status') == 'running' for state in states.values())
    if not running and not model:
        return 2, 'Démarrez le lab : chaque équipement se met en marche pour de vrai (micro-VM ou conteneur).', ('start', 'Démarrer')
    hosts = [n for n in nodes if n['role'] == 'host']
    host = hosts[0]['name'] if hosts else nodes[0]['name']
    bare = [(index, n['name']) for index, n in enumerate(hosts) if not any((n.get('interfaces') or {}).values())
            and n['name'] not in dhcp]
    if bare and not tested:  # a ping needs an address at each end
        index, name = bare[0]
        return 3, f'Donnez une adresse IP à {name} : dans son terminal, par exemple « ip addr add 192.168.1.{10 + index}/24 ' \
                  'dev eth0 ».', ('terminal', 'Terminal de ' + name, name)
    if not tested:
        return 3, f'Testez : suivez un ping pas à pas, ou double-clic sur {host} et tapez « ping » suivi d’une adresse.', \
            ('simulate', 'Simuler un ping')
    return 4, 'Le lab répond. Pour aller plus loin : un scénario guidé, avec ses vérifications.', ('missions', 'Scénarios')


class Guide:
    def __init__(self, workbench, parent):
        self.workbench, self.font = workbench, workbench.font
        self.card = tk.Canvas(parent, width=WIDTH, height=80, bg=CANVAS['background'], highlightthickness=0, bd=0)
        self.width = WIDTH
        parent.bind('<Configure>', self.resized, add='+')
        self.shown = tk.BooleanVar(value=True)
        self.tested, self.project, self.step, self.action = False, None, None, None
        self.bold = tkfont.Font(root=parent, family=self.font, size=9, weight='bold')
        self.card.tag_bind('action', '<Button-1>', lambda event: self.act())
        self.card.tag_bind('close', '<Button-1>', lambda event: self.put_away())
        for tag in ('action', 'close'):
            self.card.tag_bind(tag, '<Enter>', lambda event: self.card.configure(cursor='hand2'))
            self.card.tag_bind(tag, '<Leave>', lambda event: self.card.configure(cursor=''))

    def where(self):
        from .platform_support import model_mode
        workbench = self.workbench
        graph = getattr(workbench, 'graph', None) or {'nodes': [], 'links': [], 'name': ''}
        if graph['name'] != self.project:  # another project: its own progress
            self.project, self.tested = graph['name'], False
        try:
            dhcp = {n['name'] for n in workbench.manifest()['nodes'] if n.get('dhcp_clients')}
        except (ValueError, TypeError, KeyError):
            dhcp = set()
        return next_step(graph, getattr(workbench, 'states', {}) or {}, model_mode(), self.tested, dhcp)

    def resized(self, event):
        if event.widget is self.card.master and self.card.winfo_ismapped() and self.fitted_width() != self.width:
            self.refresh()

    def fitted_width(self):
        """The card's width: WIDTH, or what a narrow canvas (a 960-pixel window) leaves between the drawing tools, which
        share its bottom edge, and the scroll bar's 30 pixels."""
        parent = self.card.master
        tools = getattr(self.workbench, 'tool_bar', None)
        placed = tools.place_info() if tools is not None and tools.master is parent else {}
        left = int(placed['x']) + tools.winfo_reqwidth() + 12 if placed else 30
        room = parent.winfo_width() - left - 30
        return WIDTH if parent.winfo_width() <= 1 else max(240, min(WIDTH, room))

    def refresh(self):
        dock = getattr(self.workbench, 'console_dock', None)
        busy = dock is not None and dock.shown() and dock.size != 'folded'  # a terminal or the simulation is open
        if not self.shown.get() or busy:
            self.card.place_forget()
            return
        step, sentence, action = self.where()
        self.step, self.action, self.width = step, action, self.fitted_width()
        self.paint(step, sentence, action)
        if not self.card.winfo_ismapped():
            self.card.place(relx=1., rely=1., x=-30, y=-26, anchor='se')  # beside the scroll bar, level with the tools

    def paint(self, step, sentence, action):
        card, bold, size = self.card, self.bold, self.width
        card.delete('all')
        if step >= len(STEPS):
            return self.paint_done(action)
        card.configure(width=size)
        labels = [('✓  ' if index < step else f'{index + 1}  ') + name for index, name in enumerate(STEPS)]
        if 44 + sum(bold.measure(label) + 28 for label in labels) > size:  # narrow: the other steps by their number only
            labels = [label if index == step else label.split()[0] for index, label in enumerate(labels)]
        x = 14
        for index, label in enumerate(labels):
            done, current = index < step, index == step
            width = bold.measure(label) + 22
            fill = COLOURS['BLUE'] if current else COLOURS['SELECTED'] if done else COLOURS['PANEL']
            if index:
                card.create_line(x - 6, 26, x, 26, fill=COLOURS['LINE'], width=2)
            rounded_box(card, x, 14, x + width, 38, r=12, fill=fill, outline='' if current or done else COLOURS['CARD_LINE'])
            card.create_text(x + width / 2, 26, text=label, font=bold,
                             fill='#ffffff' if current else COLOURS['BLUE'] if done else COLOURS['MUTED'])
            x += width + 6
        card.create_text(size - 18, 26, text='×', fill=COLOURS['MUTED'], font=(self.font, 13), tags=('close',))
        text = card.create_text(16, 50, text=sentence, anchor='nw', width=size - 32, fill=COLOURS['TEXT'], font=(self.font, 9))
        bottom = card.bbox(text)[3]
        if action is not None:
            link = card.create_text(16, bottom + 6, text=action[1] + '  →', anchor='nw', fill=COLOURS['BLUE'], font=bold,
                                    tags=('action',))
            bottom = card.bbox(link)[3]
        height = bottom + 12
        card.configure(height=height)
        shape = rounded_box(card, 1, 1, size - 1, height - 1, r=14, fill=COLOURS['PANEL'], outline=COLOURS['CARD_LINE'])
        card.tag_lower(shape)

    def paint_done(self, action):
        """The four steps done: one line, out of the drawing's way, with the way further (the missions)."""
        card, bold = self.card, self.bold
        done = card.create_text(16, 21, text='✓  Les quatre étapes sont faites', anchor='w', fill=COLOURS['BLUE'], font=bold)
        x = card.bbox(done)[2] + 18
        link = card.create_text(x, 21, text=action[1] + '  →', anchor='w', fill=COLOURS['BLUE'], font=bold, tags=('action',))
        width = card.bbox(link)[2] + 44
        card.create_text(width - 18, 21, text='×', fill=COLOURS['MUTED'], font=(self.font, 13), tags=('close',))
        card.configure(width=width, height=42)
        shape = rounded_box(card, 1, 1, width - 1, 41, r=14, fill=COLOURS['PANEL'], outline=COLOURS['CARD_LINE'])
        card.tag_lower(shape)

    def act(self):
        workbench, key = self.workbench, self.action and self.action[0]
        if key == 'cable':
            workbench.set_edit_mode('cable')
        elif key == 'start':
            workbench.launch('start')
        elif key == 'terminal':
            workbench.open_cli(self.action[2])
        elif key == 'simulate':
            host = next((n['name'] for n in workbench.graph['nodes'] if n['role'] == 'host'), None)
            workbench.open_simulation(source=host)
        elif key == 'missions':
            workbench.tabs.select(workbench.missions_tab)

    def tested_now(self):
        """A ping simulated, or a terminal opened, once the lab can answer: the last step is done."""
        if self.step == 3 and self.action and self.action[0] == 'simulate':
            self.tested = True
            self.refresh()

    def corner(self, canvas):
        """Where the card starts (its top left corner) in CANVAS's window coordinates, for the view to leave it free; None
        when it is put away. Computed from its placement, so it holds before the card is drawn."""
        if self.card.winfo_manager() != 'place':
            return None
        parent = self.card.master
        return (parent.winfo_width() - 30 - self.card.winfo_reqwidth() - canvas.winfo_x(),
                parent.winfo_height() - 26 - self.card.winfo_reqheight() - canvas.winfo_y())

    def put_away(self):
        self.shown.set(False)
        self.refresh()
        self.workbench.run_refit()  # the room it took goes back to the lab (unless the user moved the view)
