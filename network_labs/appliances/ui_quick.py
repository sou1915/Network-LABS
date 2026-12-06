"""Quick editing, Packet Tracer style: a click (or a drag) on the library adds a device, two clicks lay a cable.

A new device is a micro-VM with the kernel and disk that « setup » prepared, its model's ports and no address yet:
the student configures it in its terminal once the lab runs (addresses, routes, protocols apply live). The full
form stays one right-click away (« options avancées »), and Ctrl-click on the second device picks the cable's ports.
"""
from pathlib import Path

from . import topology_edit
from .spec import validate
from .native_models import default_ports, port_names

PREFIXES = {'host': 'PC', 'server': 'SRV', 'switch': 'SW', 'router': 'R', 'firewall': 'FW'}
GENERIC_PORTS = {'host': 1, 'server': 1, 'switch': 4, 'router': 2, 'firewall': 2}


def projects_dir():
    from .setup import data_dir
    return data_dir() / 'projects'


def blank_project(name='mon-lab'):
    """An empty project: a blank canvas, as at the start of Packet Tracer."""
    return {'version': 2, 'name': name, 'nodes': [], 'links': []}


def unused_name(spec, kind):
    used = {n['name'] for n in spec['nodes']}
    prefix = PREFIXES[kind]
    return next(prefix + str(i) for i in range(1, 258) if prefix + str(i) not in used)


class QuickEditing:
    def microvm_paths(self):
        """The kernel and disk « setup » prepared, or None (then the student is offered to prepare the computer)."""
        from . import progress
        saved = progress.load()['paths']
        if saved.get('kernel') and saved.get('disk'):
            return saved['kernel'], saved['disk']
        current = next((n for n in self.manifest()['nodes'] if n['runtime'] == 'firecracker'), None)
        return (current['kernel'], current['disk']) if current else None

    def quick_add(self, kind, model=None, at=None):
        """Add a device with sensible defaults, without a form; AT is a canvas point (x, y) or None."""
        if self.pending:
            return None
        try:
            spec = self.editing_spec()
            paths = self.microvm_paths()
            if paths is None:
                from tkinter import messagebox
                if messagebox.askyesno('Préparer cet ordinateur', 'Les micro-VM ne sont pas encore prêtes sur cet ordinateur '
                                       '(Firecracker, noyau, disque). Préparer maintenant ?', parent=self.window):
                    self.prepare_computer()
                return None
            role = 'host' if kind == 'server' else kind
            ports = default_ports(model, 'firecracker') if model else GENERIC_PORTS[kind]
            name = unused_name(spec, kind)
            result = topology_edit.add_microvm_node(spec, name=name, role=role, kernel=paths[0], disk=paths[1], ports=ports,
                                                    addresses='', model=model)
            if role == 'router':
                # As a new router in Packet Tracer: every port administratively down until « no shutdown ».
                node = next(n for n in result['nodes'] if n['name'] == name)
                node['shutdown'] = sorted(node['interfaces'])
                result = validate(result)
            if at is not None:
                self.positions[name] = (at[0] / self.zoom, at[1] / self.zoom)
            self.commit_edit(result)
            self.choose_node(name)
            self.note.set(f'{name} ajouté.')  # what to do next: the guide card on the canvas
            return name
        except (ValueError, TypeError, KeyError) as error:
            self.error(error)
            return None

    def add_menu(self):
        """The toolbar's « Ajouter » : a short menu of device kinds, added at once (the full form last)."""
        import tkinter as tk
        menu = tk.Menu(self.window, tearoff=False)
        for label, kind in (('Routeur', 'router'), ('Switch', 'switch'), ('Pare-feu', 'firewall'), ('PC', 'host'),
                            ('Serveur', 'server')):
            menu.add_command(label=label, command=lambda k=kind: self.quick_add(k))
        menu.add_separator()
        menu.add_command(label='Options avancées…', command=self.add_device_dialog)
        menu.add_command(label='Modèles constructeur : cliquer ou glisser dans la bibliothèque', state='disabled')
        try:
            menu.tk_popup(self.window.winfo_pointerx(), self.window.winfo_pointery())
        finally:
            menu.grab_release()
        return menu

    def tile_released(self, event, kind, model):
        """A library tile released: on the canvas, the device goes where it was dropped; elsewhere, in view."""
        target = self.window.winfo_containing(event.x_root, event.y_root)
        at = None
        if target is self.canvas:
            at = (self.canvas.canvasx(event.x_root - self.canvas.winfo_rootx()),
                  self.canvas.canvasy(event.y_root - self.canvas.winfo_rooty()))
        return self.quick_add(kind, model, at)

    def auto_connect(self, first, second):
        """A cable between the first free port of each device (a new port when one has none left and can take one)."""
        try:
            spec = self.editing_spec()
            ends = []
            for name in (first, second):
                free = topology_edit.free_ports(spec, name)
                if not free:
                    port = topology_edit.next_port(spec, name)
                    spec = topology_edit.add_port(spec, name, port)
                    free = [port]
                ends.append((name, free[0]))
            result = topology_edit.connect(spec, *ends)
            self.commit_edit(result)
            shown = {name: port_names(next(n for n in result['nodes'] if n['name'] == name)) for name in (first, second)}
            self.note.set('Câble ' + ' ↔ '.join(f'{name} {shown[name].get(port, port)}' for name, port in ends) +
                          '. Un autre câble : choisir deux équipements · Échap pour sélectionner.')
            return ends
        except (ValueError, TypeError, KeyError) as error:
            self.error(error)
            return None

    def project_file(self, spec):
        """Where a project that was never saved goes: the projects folder, by its name (no file dialog)."""
        folder = projects_dir()
        folder.mkdir(parents=True, exist_ok=True)
        return Path(folder) / (spec['name'] + '.json')

    def device_double_click(self, name):
        """As in Packet Tracer: a double-click opens the device's CLI, to type at once (running or not)."""
        self.dragging = None
        self.choose_node(name)
        node = next((n for n in self.graph['nodes'] if n['name'] == name), None)
        if node is not None and node['runtime'] != 'firecracker' and self.states.get(name, {}).get('status') != 'running':
            self.device_tabs.select(self.config_panel)  # a Linux container: its form (its shell once it runs)
        else:
            self.open_cli(name)
        return 'break'

    def open_cli(self, name):
        """The device's CLI window inside the workbench. A running micro-VM: its live terminal. A stopped lab: the same
        CLI on the project (configuration saved in it, applied at ▶ Démarrer; show and ping from the network model).
        An OCI node keeps its Linux shell in a terminal emulator."""
        from . import console_server
        node = next((n for n in self.graph['nodes'] if n['name'] == name), None)
        if node is None:
            return None
        if node['runtime'] != 'firecracker':
            return self.open_console()
        windows = self.__dict__.setdefault('cli_windows', {})
        running = self.states.get(name, {}).get('status') == 'running'
        if name in windows and getattr(windows[name], 'live', False) != running:
            self.follow_terminals()  # a terminal from before the lab started or stopped
        if name in windows and windows[name].window.winfo_exists():
            self.console_dock.select('cli:' + name)
            windows[name].text.focus_set()
            return windows[name]
        if running and not console_server.available(self.view_lab):
            from tkinter import messagebox
            if messagebox.askyesno('Terminaux intégrés', 'Les terminaux de ce lab ne sont pas encore actifs (lab démarré avant '
                                   'cette version, ou ordinateur redémarré). Les activer ? Le mot de passe est demandé une fois.',
                                   parent=self.window):
                self.launch('consoles')
                self.note.set('Activation des terminaux : saisir le mot de passe, puis double-clic à nouveau sur ' + name + '.')
            return None
        cli = self.make_cli(name, running)
        if cli is None:
            return None
        windows[name] = cli
        self.console_dock.add('cli:' + name, name, cli.window, cli.close)  # a tab under the canvas, not another window
        cli.text.focus_set()
        self.record_event('console', 'Terminal : ' + name + ('' if running else ' (projet)'))
        if getattr(self, 'guide', None) is not None:
            self.guide.tested_now()
        return windows[name]

    def make_cli(self, name, running):
        """NAME's terminal, for a tab of the dock: the micro-VM's own when it runs, else the same CLI on the project (None,
        said why, when the JSON draft no longer matches the drawing)."""
        from .ui_cli import ConsoleWindow
        windows = self.__dict__.setdefault('cli_windows', {})
        close = lambda node: windows.pop(node, None)
        if running:
            cli = ConsoleWindow(self.console_dock.body, self.view_lab, name, on_close=close, docked=True,
                                status='micro-VM en marche : chaque commande s’applique à l’équipement réel')
        else:
            try:
                answer = self.draft_cli().answer
            except (ValueError, TypeError, KeyError) as error:
                self.error(error)
                return None
            cli = ConsoleWindow(self.console_dock.body, self.view_lab, name, on_close=close, request=answer,
                                synchronous=True, docked=True,
                                status='lab arrêté : la configuration va dans le projet (appliquée au ▶ Démarrer) · '
                                       'show et ping calculés par le modèle')
        cli.live = running
        return cli

    def follow_terminals(self):
        """An open terminal follows its device, in the same tab: the lab started, the project's CLI gives way to the
        micro-VM's own; stopped, the live one (its console server left with the lab) gives way to the project's. Without
        a console server to talk to, the project's terminal closes rather than edit the project of a running lab (the
        note that says so is returned)."""
        from . import console_server
        windows = getattr(self, 'cli_windows', {})
        served = told = None
        for name, old in list(windows.items()):
            running = self.states.get(name, {}).get('status') == 'running'
            if not old.window.winfo_exists() or getattr(old, 'live', False) == running:
                continue
            if running and served is None:
                served = console_server.available(self.view_lab)
            new = None if running and not served else self.make_cli(name, running)
            if new is None:
                old.close()
                if running:
                    told = (f'Terminal de {name} fermé : le lab tourne, ses terminaux ne sont pas actifs. Double-clic sur '
                            f'{name} pour les activer.')
                    self.note.set(told)
                continue
            self.console_dock.replace('cli:' + name, new.window, new.close)
            old.on_close = None  # the name is the new terminal's now
            old.close()
            windows[name] = new
        return told

    def open_simulation(self, source=None, destination=None):
        """Packet Tracer's simulation mode: the ping's frames step by step on the drawing (one window per workbench)."""
        from .ui_simulation import SimulationWindow
        current = getattr(self, 'simulation', None)
        dock = self.console_dock  # a tab under the canvas: the envelopes move on the drawing above it
        if current is None or not current.window.winfo_exists():
            self.simulation = current = SimulationWindow(self, parent=dock.body)
            dock.add('simulation', 'Simulation', current.window, current.close, icon='✉')
        dock.select('simulation')
        if source and destination:
            current.load(source, destination)
        self.record_event('simulation', 'Mode simulation')
        if getattr(self, 'guide', None) is not None:
            self.guide.tested_now()
        return current

    def draft_cli(self):
        """The console server's request handling, in this process, on the project instead of a running lab."""
        from . import console_server, guest_console
        from .draft_lab import DraftLab
        lab = DraftLab(self.editing_spec, self.draft_commit, learned=self.__dict__.setdefault('draft_arp', {}))  # one per window
        spec = self.editing_spec()
        return console_server.Server(spec['name'], 0, console=lambda node: guest_console.Console(spec['name'], node, lambda _: lab))

    def draft_commit(self, spec):
        """A change typed in a stopped device's CLI: into the project's draft, the drawing follows (no tab switch)."""
        import json
        spec = validate(spec)
        self.editor.delete('1.0', 'end')
        self.editor.insert('1.0', json.dumps(spec, indent=2))
        from .ui_bridge import public_topology
        self.draw(public_topology(spec), self.states)
        self.observation.set('Projet modifié depuis la CLI · ▶ Démarrer pour l’appliquer aux micro-VM.')
