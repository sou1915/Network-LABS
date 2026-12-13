"""Fusion workbench: the V2 editor and a read-only snapshot, with V1 rounded surfaces."""

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from netlabs.ui.app import App
from netlabs.ui.theme import make_dpi_aware

from network_labs.appliances.soft_widgets import rounded_box

from .runner import CAMPUS, SAMPLE, TRUNK, WAN, run

NAVY = "#112641"
BLUE = "#1859de"
MUTED = "#526988"
TEAL = "#03785e"
BG = "#eff4fb"
WHITE = "#ffffff"
LINE = "#dce6f3"
RED = "#bc4027"
LABELS = [
    "Simulation V2",
    "Linux  ·  Autoriser",
    "Linux  ·  Bloquer",
    "Linux  ·  Rétablir",
]


class Studio(App):
    routing = "ospf"

    def _toolbar(self):
        super()._toolbar()
        style = ttk.Style(self.root)
        style.configure(
            "Fusion.TButton",
            foreground=WHITE,
            background=BLUE,
            padding=(14, 6),
            borderwidth=0,
            font=self.look.bold,
        )
        style.map("Fusion.TButton", background=[("active", NAVY)])
        ttk.Button(
            self.toolbar,
            text="Fusion   /   Comparer",
            style="Fusion.TButton",
            command=self.compare,
        ).pack(side="left", padx=16)

    def compare(self):
        if self.project.refused:
            self.error("Certaines lignes IOS ont été refusées. Vérifiez le projet.")
            return
        self.dashboard = Dashboard(self)

    def update_title(self):
        super().update_title()
        self.root.title("Fusion   ·   " + self.root.title())


class Dashboard:
    def __init__(self, app):
        self.app = app
        self.top = w = tk.Toplevel(app.root)
        w.title("Network LABS Fusion")
        w.transient(app.root)
        w.geometry(
            f"{app.root.winfo_width()}x{app.root.winfo_height()}"
            f"+{app.root.winfo_rootx()}+{app.root.winfo_rooty()}"
        )
        w.minsize(860, 560)
        w.grab_set()
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Escape>", lambda event: self.back())
        w.bind("<Left>", lambda event: self.step(-1))
        w.bind("<Right>", lambda event: self.step(1))
        self.inspecting = False
        self.show_routes = False
        self.index = 0
        self.canvas = tk.Canvas(w, bg=BG, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda e: self.draw())
        self.cancelled = threading.Event()
        self.mail = queue.Queue()
        self.data = app.project.to_dict()
        self.report = None
        self.status = ""
        self.running = False
        self.selected = 0
        self.reverse = False
        self.hosts = [d.name for d in app.project.devices.values() if d.kind == "pc"]
        self.start(False)

    def close(self):
        self.cancelled.set()
        self.top.destroy()

    def back(self):
        if self.inspecting or self.show_routes:
            self.inspecting = self.show_routes = False
            self.draw()
        else:
            self.close()

    def sample(self, path):
        if self.running:
            return
        previous = self.app.project
        self.close()
        self.app.open_sample(path)
        if self.app.project is not previous:
            self.app.compare()

    def routes(self):
        self.show_routes = True
        self.draw()

    def switch_routing(self):
        if not self.running:
            self.app.routing = "ospf" if self.app.routing == "static" else "static"
            self.report = None
            self.start(False)

    def inspect(self, control=False):
        self.control = control
        self.inspecting = True
        self.index = 0
        self.draw()

    def step(self, delta):
        if self.inspecting:
            row = self.report.runs[self.selected]
            length = len((row["control"] if self.control else row)["trace"])
            self.index = (self.index + delta) % length
            self.draw()

    def start(self, hybrid):
        if self.running:
            return
        self.cancelled.clear()
        self.status = "Préparation du test"
        self.running = True
        routing = self.app.routing
        hosts = self.hosts[:2]
        if self.reverse:
            hosts.reverse()

        def worker():
            try:
                result = run(
                    self.data,
                    *hosts,
                    routing=routing,
                    hybrid=hybrid,
                    notify=self.mail.put,
                    cancelled=self.cancelled,
                )
                self.mail.put(result)
            except (ValueError, OSError, RuntimeError, LookupError) as e:
                self.mail.put(e)

        threading.Thread(target=worker, name="Fusion", daemon=False).start()
        self.draw()
        self.top.after(60, self.poll)

    def poll(self):
        while not self.mail.empty():
            update = self.mail.get_nowait()
            if isinstance(update, str):
                self.status = update + "…"
            elif isinstance(update, Exception):
                self.running = False
                self.status = str(update)
            else:
                self.report = update
                self.selected = (
                    2
                    if any("control" in r for r in update.runs)
                    else 1
                    if update.frames
                    else 0
                )
                self.status = (
                    ""
                    if update.ok
                    else "Résultat inattendu. Vérifiez le chemin et les règles."
                )
                self.running = False
            self.draw()
        if self.running:
            self.top.after(80, self.poll)

    def export(self):
        folder = filedialog.askdirectory(parent=self.top, title="Dossier du rapport")
        if not folder:
            return
        targets = (
            ["report.json", "router.pcap"] if self.report.frames else ["report.json"]
        )
        if any(
            (Path(folder) / name).exists() for name in targets
        ) and not messagebox.askyesno(
            "Fusion", "Remplacer les fichiers du rapport ?", parent=self.top
        ):
            return
        try:
            self.report.export(folder)
            self.status = "Export terminé   ·   " + "   +   ".join(targets)
        except OSError as e:
            self.status = str(e)
        self.draw()

    def flip(self):
        self.reverse = not self.reverse
        self.report = None
        self.start(False)

    def choose(self, i):
        self.selected = i
        self.draw()

    def draw(self):
        c = self.canvas
        if c.winfo_width() < 100:
            return
        c.delete("all")
        scale = min(c.winfo_width() / 1220, c.winfo_height() / 760)
        offset = (c.winfo_width() - 1220 * scale) / 2

        def box(x, y, w, h, color=WHITE, edge="", radius=17, tag=""):
            rounded_box(
                c,
                offset + x * scale,
                y * scale,
                offset + (x + w) * scale,
                (y + h) * scale,
                radius * scale,
                fill=color,
                outline=edge,
                tags=(tag,) if tag else (),
            )

        def text(
            x, y, value, size=15, color=NAVY, bold=False, anchor="w", tag="", width=0
        ):
            c.create_text(
                offset + x * scale,
                y * scale,
                text=value,
                fill=color,
                anchor=anchor,
                font=("Noto Sans", -round(size * scale), "bold" if bold else "normal"),
                tags=(tag,) if tag else (),
                width=round(width * scale),
            )

        def bind(tag, fn):
            c.tag_bind(tag, "<Button-1>", lambda e: fn())
            c.tag_bind(tag, "<Enter>", lambda e: c.configure(cursor="hand2"))
            c.tag_bind(tag, "<Leave>", lambda e: c.configure(cursor=""))

        def button(x, y, w, label, fn, primary=False):
            tag = f"action{x}_{y}"
            fill = (BLUE if primary else WHITE) if fn else LINE
            box(x, y, w, 42, fill, "", 12, tag)
            text(
                x + w / 2,
                y + 21,
                label,
                14,
                (WHITE if primary else BLUE) if fn else MUTED,
                True,
                "center",
                tag,
            )
            if fn:
                bind(tag, fn)

        report = self.report
        info = report.info if report else {}
        runs = report.runs if report else []
        row = runs[self.selected] if runs else None
        linux = bool(report and report.frames)
        box(30, 22, 43, 43, BLUE, radius=13)
        text(51, 43, "N", 25, WHITE, True, "center")
        text(86, 42, "Network LABS", 23, NAVY, True)
        text(263, 43, "FUSION", 15, BLUE, True)
        if self.inspecting or self.show_routes:
            button(853, 22, 145, "←   Résultats", self.back)
        else:
            for x, w, title, path in [
                (345, 132, "Deux réseaux", SAMPLE),
                (487, 132, "Trunk 802.1Q", TRUNK),
                (629, 100, "Campus", CAMPUS),
                (739, 104, "WAN", WAN),
            ]:
                button(
                    x,
                    22,
                    w,
                    title,
                    None if self.running else lambda path=path: self.sample(path),
                )
            button(853, 22, 145, "←   Atelier", self.close)
        button(
            1009,
            22,
            180,
            "Exporter le rapport",
            self.export if report and not self.running else None,
        )
        if self.show_routes:
            self.draw_routes(info, box, text)
            return
        if self.inspecting:
            self.draw_trace(row, box, text, button, bind)
            return
        box(30, 87, 1160, 265)
        text(57, 120, "Chemin du paquet", 22, NAVY, True)
        text(58, 151, self.app.name[:36] + "    /    IPv4    /    ICMP", 14, MUTED)
        if info.get("wan"):
            button(
                315,
                110,
                240,
                "Routage   ·   "
                + ("OSPF" if self.app.routing == "ospf" else "Statique")
                + "   ⇄",
                None if self.running else self.switch_routing,
            )
        if info.get("trunk"):
            box(300, 102, 161, 34, "#e2f7f1", radius=14)
            text(380, 119, "TRUNK   ·   802.1Q", 13, TEAL, True, "center")
        button(
            606,
            110,
            164,
            "Voir les trames",
            self.inspect if row and row["trace"] and not self.running else None,
        )
        button(
            776,
            110,
            157,
            "Inverser le sens",
            self.flip if report and not self.running else None,
        )
        button(
            943,
            110,
            218,
            "Arrêter" if self.running else "Comparer avec Linux",
            self.cancelled.set if self.running else lambda: self.start(True),
            True,
        )
        if not report:
            text(
                610,
                244,
                self.status or "En attente",
                18,
                MUTED,
                False,
                "center",
                width=990,
            )
        else:
            path = [info["source"]]
            for e in runs[0]["events"]:
                if e["echo"] == 8 and e["sender"] == path[-1]:
                    path.append(e["receiver"])
                    if path[-1] == info["target"]:
                        break
            if len(path) > 7:
                path = [info["source"], info["router"], info["target"]]
                text(610, 169, "Vue résumée", 12, MUTED, False, "center")
            blocked = row["mode"] == "block" and row["trace_ok"]
            stop = (
                path.index(info["router"])
                if blocked and info["router"] in path
                else len(path)
            )
            prev = 141
            for i, name in enumerate(path):
                x = 141 + i * 938 / max(1, len(path) - 1)
                if i:
                    c.create_line(
                        offset + (prev + 38) * scale,
                        228 * scale,
                        offset + (x - 38) * scale,
                        228 * scale,
                        fill=LINE if i > stop else BLUE,
                        width=3 * scale,
                        arrow="last",
                        dash=(6, 6) if i > stop else None,
                    )
                    if (
                        info["wan"]
                        and name in info["routers"]
                        and path[i - 1] in info["routers"]
                    ):
                        mid = (x + prev) / 2
                        box(
                            mid - 56,
                            186,
                            112,
                            26,
                            "#e0f6ee" if not blocked else BG,
                            radius=11,
                        )
                        text(
                            mid,
                            199,
                            "OSPF  ·  Full"
                            if linux and self.selected and info["routing"] == "ospf"
                            else "Statique",
                            13,
                            TEAL if not blocked else MUTED,
                            True,
                            "center",
                        )
                    if info["trunk"] and info["router"] in (path[i - 1], name):
                        incoming = name == info["router"]
                        vlan = info["ports"][0 if incoming else 1]["vlan"]
                        mid = (x + prev) / 2
                        muted = i > stop
                        color = MUTED if muted else BLUE if incoming else TEAL
                        box(
                            mid - 42,
                            185,
                            84,
                            26,
                            BG if muted else "#eaf2ff" if incoming else "#ddf8ee",
                            radius=11,
                        )
                        text(mid, 198, f"VLAN {vlan}", 13, color, True, "center")
                prev = x
                router = name in info["routers"]
                dropping = name == info["router"] and blocked
                box(
                    x - 36,
                    192,
                    72,
                    72,
                    "#fff1e9" if dropping else "#eaf2ff",
                    radius=22,
                )
                model = self.app.project.devices[name].model
                img = self.app.schema.picture(
                    model, max(20, int(43 * scale / self.app.look.scale))
                )
                c.create_image(offset + x * scale, 228 * scale, image=img)
                text(x, 284, name[:16], 16, NAVY, True, "center")
                sub = {
                    info["source"]: info["src"],
                    info["target"]: info["dst"],
                    info["router"]: (
                        ("Linux" if linux else "ACL V1") + "   ·   DROP"
                        if blocked
                        else ("Linux   ·   VM" if linux else "ACL V1")
                        if self.selected
                        else "IOS simulé"
                    ),
                }
                if info["wan"] and router and not dropping:
                    sub[name] = (
                        "Linux   ·   VM" if linux and self.selected else "IOS simulé"
                    )
                text(
                    x,
                    311,
                    sub.get(name, "Switch V2"),
                    14,
                    RED if dropping else MUTED,
                    router,
                    "center",
                )
            if info["wan"]:
                text(
                    610,
                    337,
                    "Transit   ·   "
                    + info["ports"][2]["address"].split("/")[0]
                    + "    ↔    "
                    + info["ports"][3]["address"].split("/")[0],
                    13,
                    MUTED,
                    False,
                    "center",
                )
            if info["trunk"] and len(path) > 3 and path[1] == path[-2]:
                text(
                    610,
                    337,
                    "Un seul câble trunk   ·   Le paquet traverse deux fois "
                    + path[1][:16],
                    12,
                    MUTED,
                    False,
                    "center",
                )
        box(30, 370, 679, 323)
        text(56, 406, "Résultats", 22, NAVY, True)
        text(56, 450, "SCÉNARIO", 12, MUTED, True)
        text(345, 450, "REÇUS À DEST.", 12, MUTED, True, "center")
        text(494, 450, "RÉPONSES", 12, MUTED, True, "center")
        text(630, 450, "VERDICT", 12, MUTED, True, "center")
        for i, label in enumerate(LABELS):
            if not linux:
                label = label.replace("Linux", "ACL V1")
            y = 487 + 53 * i
            r = runs[i] if i < len(runs) else None
            tag = "row" + str(i)
            box(
                44,
                y - 23,
                650,
                47,
                "#eaf2ff" if r and i == self.selected else WHITE,
                "",
                12,
                tag,
            )
            text(57, y, label, 15, NAVY if r else MUTED, True, tag=tag)
            for x, key in ((345, "delivered"), (494, "replies")):
                text(
                    x,
                    y,
                    f"{r[key]} / {r['sent']}" if r else "—",
                    16,
                    NAVY,
                    True,
                    "center",
                    tag,
                )
            if r:
                color = TEAL if r["ok"] else RED
                box(
                    578,
                    y - 15,
                    103,
                    30,
                    "#d9f7ec" if r["ok"] else "#ffe9df",
                    "",
                    14,
                    tag,
                )
                text(
                    630,
                    y,
                    "Conforme" if r["ok"] else "Écart",
                    13,
                    color,
                    True,
                    "center",
                    tag,
                )
                bind(tag, lambda index=i: self.choose(index))
            else:
                text(630, y, "En attente", 13, MUTED, False, "center")
        box(727, 370, 463, 323, NAVY)
        text(753, 406, "Détail de la mesure", 21, WHITE, True)
        if row:
            hybrid = "frame_range" in row
            lines = [
                ("Moteur", info["engine"] if hybrid else "Simulation V2"),
                ("Noyau", info["kernel"] if hybrid else "Python"),
                (
                    "Port d’entrée",
                    info["ports"][0]["linux"] if hybrid else info["ports"][0]["name"],
                ),
                ("Règle V1", row.get("decision", "aucune").upper()),
                (
                    "Compteur Linux" if hybrid else "Compteur simulé",
                    str(row["hits"]) + " paquets" if "hits" in row else "—",
                ),
            ]
            if info["wan"]:
                lines[1] = (
                    "Routeurs",
                    "2 VM   /   704 Mio" if hybrid else "2 routeurs simulés",
                )
                lines[2] = (
                    "Routage",
                    "OSPF   ·   aire 0"
                    if hybrid and info["routing"] == "ospf"
                    else "Routes statiques",
                )
            for i, (k, v) in enumerate(lines):
                text(753, 454 + i * 36, k, 15, "#b2c8e3")
                text(1163, 454 + i * 36, v, 15, WHITE, True, "e")
            if hybrid:
                a, b = row["frame_range"]
                detail = f"Modèle {row['reference']['replies']}/4    ·    Linux {row['replies']}/4    ·    {b - a} trames"
            elif self.selected:
                detail = "Mode local   /   ACL V1 sur le routeur V2"
            else:
                detail = (
                    f"Avant résolution ARP   /   {row['cold_replies']} réponses sur 4"
                )
            text(753, 652, detail, 15, "#73e7cf", True)
        else:
            text(753, 464, "Les mesures apparaîtront ici.", 15, "#b2c8e3")
        if info.get("wan") and not self.running and not self.status:
            box(30, 702, 1160, 50, "#d8f7ec" if linux else "#e1edff", radius=12)
            if linux:
                msg = "Deux routes vérifiées dans Linux"
                if "outage" in info:
                    msg += f"    ·    Coupure testée    ·    Retour OSPF en {info['outage']['recovery_ms'] / 1000:.2f} s"
                text(53, 727, msg, 15, TEAL, True)
                button(932, 706, 242, "Voir le routage", self.routes)
            else:
                text(
                    53,
                    727,
                    "Référence V2 en routage statique. Cliquez sur Routage pour choisir le mode des deux VM.",
                    15,
                    BLUE,
                    True,
                )
            return
        if row and "control" in row and not self.running and not self.status:
            control = row["control"]
            target = control["info"]["target"]
            vlan = control["info"]["ports"][1]["vlan"]
            color = TEAL if control["ok"] else RED
            box(30, 702, 1160, 50, "#d8f7ec" if control["ok"] else "#fff1e9", radius=12)
            text(
                53,
                727,
                f"Flux témoin  ·  {info['source'][:14]} → {target[:14]}  ·  VLAN {vlan}      "
                f"{control['replies']}/4 réponses pendant le blocage de {info['target'][:14]}",
                15,
                color,
                True,
            )
            if control["trace"]:
                button(
                    950,
                    706,
                    224,
                    "Inspecter le flux témoin",
                    lambda: self.inspect(True),
                )
            return
        text(
            34,
            724,
            (self.status if report or self.running else "")
            or "Sélectionnez un scénario pour examiner le trajet. La comparaison utilise une copie du labo.",
            14,
            BLUE if self.running else MUTED,
            width=1120,
        )

    def draw_trace(self, row, box, text, button, bind):
        if row.get("control", {}).get("trace") and row["trace"]:
            button(
                592,
                103,
                226,
                "Voir le flux bloqué" if self.control else "Voir le flux témoin",
                lambda: self.inspect(not self.control),
            )
        if self.control:
            row = row["control"]
        hops = row["trace"]
        hop = hops[self.index]
        real = hop["number"] is not None
        label = "Flux témoin" if self.control else LABELS[self.selected]
        if not real:
            label = label.replace("Linux", "ACL V1")
        info = self.report.info
        text(58, 116, "Inspection des trames", 25, NAVY, True)
        text(
            58,
            150,
            label
            + "    /    "
            + info["source"]
            + "  →  "
            + (row["info"]["target"] if self.control else info["target"])
            + "    /    "
            + ("Capture PCAP" if real else "Modèle simulé"),
            15,
            MUTED,
        )
        button(845, 103, 135, "←   Avant", lambda: self.step(-1))
        button(993, 103, 195, "Trame suivante   →", lambda: self.step(1), True)
        box(30, 182, 673, 508)
        text(
            54,
            219,
            "Passages sur " + " et ".join(name[:12] for name in info["routers"]),
            19,
            NAVY,
            True,
        )
        text(679, 219, f"{self.index + 1}  /  {len(hops)}", 15, MUTED, True, "e")
        groups = []
        for h in hops:
            if h["seq"] not in groups:
                groups.append(h["seq"])
        for i, seq in enumerate(groups):
            tag = f"seq{i}"
            selected = seq == hop["seq"]
            box(
                53 + i * 159, 252, 146, 40, BLUE if selected else BG, radius=13, tag=tag
            )
            text(
                126 + i * 159,
                272,
                f"Ping {seq + 1}",
                15,
                WHITE if selected else MUTED,
                True,
                "center",
                tag,
            )
            first = next(k for k, h in enumerate(hops) if h["seq"] == seq)
            bind(tag, lambda idx=first: self.step(idx - self.index))
        for x, t in [
            (62, "PCAP"),
            (149, "SENS"),
            (285, "ICMP"),
            (458, "LIEN" if info["wan"] else "VLAN"),
            (604, "TTL"),
        ]:
            text(x, 337, t, 12, MUTED, True)
        visible = [(i, h) for i, h in enumerate(hops) if h["seq"] == hop["seq"]]
        compact = len(visible) > 4
        for n, (idx, h) in enumerate(visible[:6]):
            y = 372 + n * 39 if compact else 383 + n * 55
            tag = f"hop{idx}"
            box(
                47,
                y - (18 if compact else 23),
                639,
                36 if compact else 47,
                "#eaf2ff" if self.index == idx else WHITE,
                radius=13,
                tag=tag,
            )
            text(
                62,
                y,
                "#" + str(h["number"]) if real else "—",
                15,
                MUTED,
                False,
                "w",
                tag,
            )
            entering = h["direction"] == "in"
            text(
                149,
                y,
                "⇄  Transit"
                if h["direction"] == "transit"
                else "→  Entrée"
                if entering
                else "←  Sortie",
                15,
                BLUE if entering else TEAL,
                True,
                "w",
                tag,
            )
            text(
                285,
                y,
                "Requête" if h["echo"] == 8 else "Réponse",
                15,
                NAVY,
                True,
                "w",
                tag,
            )
            link = str(h["vlan"] or "Sans tag")
            if info["wan"]:
                left, right = (
                    info["routers"] if h["echo"] == 8 else info["routers"][::-1]
                )
                link = {"in": left, "out": right, "transit": left + " → " + right}[
                    h["direction"]
                ]
            text(458, y, link[:13], 15, NAVY, True, "w", tag)
            text(604, y, h["ttl"], 15, NAVY, True, "w", tag)
            bind(tag, lambda idx=idx: self.step(idx - self.index))
        blocked = not self.control and row["mode"] == "block" and row["trace_ok"]
        msg = (
            "Requête bloquée en entrée. Aucune sortie sur le routeur."
            if blocked
            else "Chaque routage réduit le TTL de 1."
        )
        if info["wan"] and not blocked:
            msg = "Deux routeurs traversés. Le TTL diminue de deux à chaque trajet."
        if self.control and row["ok"]:
            msg = "Le routeur autorise toujours ce flux pendant le blocage."
        if not row["trace_ok"]:
            msg = "Tracé inattendu. Vérifiez les ports, les VLAN et le TTL."
        box(
            52,
            606,
            627,
            58,
            "#fff1e9" if blocked or not row["trace_ok"] else "#dff8f0",
            radius=13,
        )
        text(68, 635, msg, 14, RED if blocked or not row["trace_ok"] else TEAL, True)
        box(721, 182, 469, 508, NAVY)
        text(
            748,
            220,
            f"Trame #{hop['number']}" if real else "Trame simulée",
            21,
            WHITE,
            True,
        )
        tag = f"VLAN {hop['vlan']}" if hop["vlan"] else "Sans tag"
        text(1163, 220, tag, 16, "#82e9d3", True, "e")
        for j, (key, value) in enumerate(
            [
                ("MAC source", hop["mac_src"]),
                ("MAC destination", hop["mac_dst"]),
                ("IPv4 source", hop["source"]),
                ("IPv4 destination", hop["destination"]),
                ("TTL", str(hop["ttl"])),
                ("Séquence ICMP", str(hop["seq"])),
            ]
        ):
            text(748, 277 + 38 * j, key, 15, "#aec8e4")
            text(1163, 277 + 38 * j, value, 15, WHITE, True, "e")
        if real:
            raw = self.report.frames[hop["number"] - 1][1]
            text(
                748,
                526,
                f"En-tête Ethernet   /   {len(raw)} octets capturés",
                15,
                "#82e9d3",
                True,
            )
            text(748, 567, raw[:12].hex(" ").upper(), 15, WHITE, True)
            text(
                748,
                604,
                raw[12 : 18 if hop["vlan"] else 14].hex(" ").upper(),
                16,
                "#82e9d3",
                True,
            )
            text(
                748,
                647,
                "81 00   ·   802.1Q          08 00   ·   IPv4"
                if hop["vlan"]
                else "08 00   ·   IPv4",
                14,
                "#aec8e4",
            )
        else:
            text(
                748,
                558,
                "Lancez la comparaison Linux pour consulter les octets capturés sur le lien virtuel.",
                16,
                "#aec8e4",
                width=398,
            )
        text(
            34,
            724,
            "Sélectionnez une ligne ou utilisez les flèches du clavier pour parcourir les trames ICMP.",
            14,
            MUTED,
        )

    def draw_routes(self, info, box, text):
        ospf = info["routing"] == "ospf"
        text(50, 114, "Routage intersites", 26, NAVY, True)
        text(
            50,
            150,
            "FRRouting   /   OSPFv2   /   Aire 0"
            if ospf
            else "Linux   /   Routes statiques",
            15,
            MUTED,
        )
        text(
            1167, 130, "2 VM Linux    ·    2 vCPU    ·    704 Mio", 15, BLUE, True, "e"
        )
        for i, name in enumerate(info["routers"]):
            route = info["routes"][name]
            x = 30 + i * 590
            box(x, 182, 570, 216)
            text(x + 25, 217, name[:22], 21, NAVY, True)
            box(x + 383, 200, 164, 34, "#d8f7ec", radius=14)
            text(
                x + 465,
                217,
                "Voisin  ·  Full" if ospf else "Route installée",
                14,
                TEAL,
                True,
                "center",
            )
            for n, (key, value) in enumerate(
                [
                    ("Réseau distant", route["prefix"]),
                    ("Prochain saut", route["via"]),
                    ("Interface de sortie", "eth1"),
                    ("Protocole Linux", route["protocol"]),
                ]
            ):
                text(x + 25, 259 + n * 35, key, 15, MUTED)
                text(x + 541, 259 + n * 35, value, 16, NAVY, True, "e")
        box(30, 416, 570, 278)
        text(54, 451, "Test de coupure WAN" if ospf else "Vérification", 20, NAVY, True)
        checks = [("Installation initiale", info["convergence_ms"])]
        if ospf:
            checks.extend(
                [
                    ("Retrait des deux routes", info["outage"]["withdraw_ms"]),
                    ("Retour des deux routes", info["outage"]["recovery_ms"]),
                ]
            )
        for i, (label, ms) in enumerate(checks):
            text(55, 503 + i * 46, label, 16, NAVY)
            text(572, 503 + i * 46, f"{ms / 1000:.2f} s", 17, BLUE, True, "e")
        final = self.report.runs[-1]
        box(52, 628, 525, 45, "#d8f7ec" if final["ok"] else "#ffe9df", radius=14)
        text(
            68,
            651,
            f"Dernière série   ·   {final['replies']}/4 réponses reçues",
            15,
            TEAL if final["ok"] else RED,
            True,
        )
        box(620, 416, 570, 278, NAVY)
        text(
            645,
            451,
            "Messages OSPF capturés" if ospf else "Table de routage Linux",
            20,
            WHITE,
            True,
        )
        if ospf:
            for i, kind in enumerate(
                ["Hello", "DB Description", "LS Request", "LS Update", "LS Ack"]
            ):
                hits = [m for m in info["ospf_packets"] if m["type"] == kind]
                y = 498 + 38 * i
                text(645, y, kind, 15, WHITE, True)
                text(872, y, str(len(hits)) + " paquets", 15, "#82e9d3")
                text(
                    1161,
                    y,
                    "PCAP   #" + str(hits[0]["number"]) if hits else "—",
                    15,
                    "#c6d8f2",
                    False,
                    "e",
                )
        else:
            for i, name in enumerate(info["routers"]):
                text(
                    645,
                    526 + i * 87,
                    name + "   ·   " + info["routes"][name]["route"],
                    15,
                    "#c6d8f2",
                    width=500,
                )
        text(
            42,
            727,
            "Les délais sont mesurés par sondage des deux VM. Les numéros PCAP indiquent le premier paquet de chaque type."
            if ospf
            else "Les deux routes ont été relues dans les noyaux Linux. Le test de coupure est disponible en mode OSPF.",
            14,
            MUTED,
        )


def launch(path, routing="ospf"):
    make_dpi_aware()
    root = tk.Tk()
    app = Studio(root)
    app.routing = routing
    root.geometry(
        f"{min(1350, root.winfo_screenwidth() - 40)}x{min(810, root.winfo_screenheight() - 70)}+20+20"
    )
    if path in (SAMPLE, TRUNK, CAMPUS, WAN):
        app.open_sample(path)
        root.after(150, app.compare)
    else:
        app.open(str(path))
    root.mainloop()
