"""Local Studio. Vendor text is parsed into V1 drafts, never executed by the host."""

import base64
import json
import secrets
import signal
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from netlabs.project import load

from . import addressing, campus
from .campus import build, validate_access
from .live import LiveLab
from .runner import CAMPUS, SAMPLE, TRUNK, WAN, run
from .services import CHOICES, validate_policy
from .wan import EXTRA, PROTOCOLS, validate_ospf

ROOT = Path(__file__).resolve().parent
SAMPLES = {"wan": WAN, "firewall": WAN, "campus": CAMPUS, "trunk": TRUNK, "lan": SAMPLE}
STATIC = {
    "/": ("text/html; charset=utf-8", ROOT / "studio/index.html"),
    "/studio.css": ("text/css", ROOT / "studio/studio.css"),
    "/app.js": ("text/javascript", ROOT / "studio/app.js"),
    "/terminal.mjs": ("text/javascript", ROOT / "studio/terminal.mjs"),
    "/switch.mjs": ("text/javascript", ROOT / "studio/switch.mjs"),
    "/vendors.mjs": ("text/javascript", ROOT / "studio/vendors.mjs"),
    "/devices.js": ("text/javascript", ROOT / "studio/devices.js"),
}
FONTS = ROOT.parent / "network_labs/appliances/assets"
for weight in ("Regular", "Medium", "Bold"):
    STATIC[f"/{weight}.woff2"] = (
        "font/woff2",
        FONTS / f"pfsense/Roboto-{weight}.woff2",
    )
STATIC["/mono.woff2"] = ("font/woff2", FONTS / "CascadiaMono-Regular.woff2")


def measure(
    path,
    mode,
    routing,
    reverse,
    notify,
    cancelled,
    *,
    firewall=False,
    profile="all",
    service_policy=None,
    access=None,
    ospf_plan=None,
    ipv4=None,
    pc_addresses=None,
    live=None,
    keep=lambda console: None,
):
    if access is not None and (path != CAMPUS or mode not in ("linux", "simulation")):
        raise ValueError("Plan de ports réservé à Campus.")
    if ipv4 is not None:
        if mode not in ("simulation", "linux") or access is not None:
            raise ValueError("Plan IPv4 incompatible.")
        project = addressing.build(path, ipv4)
    else:
        project = build(access, pc_addresses) if access is not None else load(str(path))
    if project.refused:
        raise ValueError("Configuration IOS refusée.")
    data = project.to_dict()
    nodes = []
    hosts = []
    for device in project.devices.values():
        node = {"name": device.name, "kind": device.kind}
        if device.kind == "pc":
            hosts.append(device.name)
            node.update(
                address=str(device.address or ""), gateway=str(device.gateway or "")
            )
        if device.kind == "switch":
            node["vlans"] = sorted(device.vlans)
            node["switchports"] = {
                key: (
                    {
                        "mode": "trunk",
                        "native_vlan": port.native_vlan,
                        "allowed": sorted(set(device.vlans) & port.allowed),
                    }
                    if port.mode == "trunk"
                    else {"mode": "access", "vlan": port.access_vlan}
                )
                for key, port in device.switchports.items()
                if port.mode in ("access", "trunk")
            }
        nodes.append(node)
    if mode in ("archive", "example"):
        if (
            path != WAN
            or reverse
            or (routing != "ospf" and (routing not in EXTRA or firewall))
        ):
            raise ValueError("Capture indisponible pour ce scénario.")
        if mode == "example" and not firewall:
            raise ValueError("Exemple réservé à FW1.")
        folder = (
            ROOT.parent
            / "evidence"
            / (
                "rules"
                if mode == "example"
                else "firewall"
                if firewall
                else routing
                if routing in EXTRA
                else "wan"
            )
        )
        report = json.loads((folder / "report.json").read_text())
        capture = (folder / "router.pcap").read_bytes()
    else:
        pair = hosts[:2]
        if reverse:
            pair.reverse()
        result = run(
            data,
            *pair,
            hybrid=mode == "linux",
            campus=path == CAMPUS,
            live=live,
            firewall=firewall,
            profile=profile,
            service_policy=service_policy,
            ospf_plan=ospf_plan,
            routing=routing,
            notify=notify,
            cancelled=cancelled,
        )
        keep(result.console)
        if path == CAMPUS:
            switch = project.devices["SW1"]
            ports = [
                switch.switchports[f"FastEthernet0/{i}"].access_vlan for i in (1, 2, 3)
            ]
            result.info["access"] = [
                {"id": vlan, "name": switch.vlans[vlan]} for vlan in ports
            ]
        if ipv4 is not None:
            result.info["ipv4"] = ipv4
        report = result.data()
        capture = result.pcap() if result.frames else b""
    if firewall:
        fw = report["info"]["firewall"]
        nodes.append({"name": fw["name"], "kind": "firewall"})
        routers = set(report["info"]["routers"])
        data["links"] = [
            link for link in data["links"] if {link[0], link[2]} != routers
        ] + fw["links"]
    return {
        "nodes": nodes,
        "links": data["links"],
        "report": report,
        "pcap": base64.b64encode(capture).decode("ascii"),
        "archived": mode in ("example", "archive"),
    }


class Session:
    """Keep one measurement per local process, even across multiple browser tabs."""

    def __init__(self, initial, path, routing):
        self.paths = dict(SAMPLES)
        if path:
            self.paths["custom"] = path
            initial = "custom"
        self.config = {"lab": initial, "routing": routing}
        self.lock = threading.Lock()
        self.cancel = threading.Event()
        self.worker = None
        self.closed = False
        self.live = LiveLab()
        self.equipment = None
        self.desks = {}
        self.active_lab = None
        self.resume = None
        self.serial = 0
        self.state = {}
        self.v2 = None  # V2's routers of the last OSPF measurement, for show commands

    def start(self, params):
        lab, mode, routing, reverse = (
            params.get(k) for k in ("lab", "mode", "routing", "reverse")
        )
        persist = params.get("persist", False)
        if type(persist) is not bool or (
            persist
            and (
                lab not in ("campus", "wan", "firewall")
                or routing not in ("ospf", "static")
                or mode != "linux"
            )
        ):
            raise ValueError(
                "Le mode direct exige Campus ou WAN sous Linux en OSPF ou statique."
            )
        profile = params.get("profile", "all")
        ospf_plan = None
        if "ospf_plan" in params:
            if lab != "wan" or mode != "linux" or routing != "ospf":
                raise ValueError("Choisissez WAN et OSPF sous Linux.")
            ospf_plan = validate_ospf(params["ospf_plan"])
        access = None
        if "access" in params:
            if lab != "campus" or mode not in ("linux", "simulation"):
                raise ValueError("Plan de ports réservé à Campus.")
            access = validate_access(params["access"])
        document = None
        if "policy" in params:
            if lab != "firewall" or mode != "linux" or profile != "all":
                raise ValueError("Règles réservées à FW1 sous Linux.")
            document = validate_policy(params["policy"])
        if (
            profile not in CHOICES
            or (profile != "all" and (mode != "linux" or lab != "firewall"))
            or not isinstance(lab, str)
            or lab not in self.paths
            or mode not in ("simulation", "linux", "archive", "example")
            or (mode == "example" and lab != "firewall")
            or not isinstance(routing, str)
            or routing not in PROTOCOLS
            or (routing in EXTRA and (lab != "wan" or mode == "example"))
            or type(reverse) is not bool
        ):
            raise ValueError("Paramètres invalides.")
        with self.lock:
            if self.closed:
                raise ValueError("Studio fermé.")
            if self.worker and self.worker.is_alive():
                raise ValueError("Une mesure est déjà en cours.")
            desk = self.desks.get(lab)
            ipv4 = None
            pc_addresses = None
            if lab == "campus" and desk and mode in ("simulation", "linux"):
                if "draft_revision" in params:
                    access = campus.apply(desk, params["draft_revision"], access)
                elif access is None:
                    access = desk.plan
                elif access != campus.preview(desk)["before"]:
                    raise ValueError("Validez d’abord le plan VLAN.")
                if desk.plan is not None:
                    pc_addresses = campus.pc_addresses(desk.applied)
            elif "draft_revision" in params:
                if (
                    not desk
                    or lab not in addressing.LABS
                    or mode not in ("simulation", "linux")
                ):
                    raise ValueError("Sélectionnez un brouillon IPv4 actif.")
                ipv4 = addressing.apply(desk, params["draft_revision"], self.paths[lab])
            elif desk and mode in ("simulation", "linux"):
                ipv4 = desk.plan
            self.cancel = threading.Event()
            self.serial += 1
            self.v2 = None
            self.active_lab = lab
            self.resume = None
            current = self.live.status()
            if current["active"] and (
                lab != current["lab"]
                or mode in ("example", "archive")
                or (lab != "campus" and routing != current["routing"])
            ):
                self.live.close()
            if persist or self.live.status()["active"]:
                self.resume = {
                    "lab": lab,
                    "routing": routing,
                    "reverse": reverse,
                    "resume": self.serial,
                    "mode": mode,
                }
            self.state = {"id": self.serial, "progress": "Préparation du labo"}
            self.worker = threading.Thread(
                target=self.work,
                args=(
                    lab,
                    profile,
                    document,
                    access,
                    ospf_plan,
                    ipv4,
                    pc_addresses,
                    persist,
                    mode,
                    routing,
                    reverse,
                ),
                daemon=False,
            )
            self.worker.start()
            return {"id": self.serial}

    def keep(self, console):
        with self.lock:
            self.v2 = console

    def update(self, **values):
        with self.lock:
            self.state = dict(id=self.serial, **values)

    def work(
        self,
        lab,
        profile,
        document,
        access,
        ospf_plan,
        ipv4,
        pc_addresses,
        persist,
        mode,
        *args,
    ):
        try:
            live = (
                self.live
                if mode == "linux" and (persist or self.live.status()["active"])
                else None
            )
            result = measure(
                self.paths[lab],
                mode,
                *args,
                lambda msg: self.update(progress=msg),
                self.cancel,
                firewall=lab == "firewall",
                profile=profile,
                service_policy=document,
                access=access,
                ospf_plan=ospf_plan,
                ipv4=ipv4,
                pc_addresses=pc_addresses,
                live=live,
                keep=self.keep,
            )
            self.update(result=result)
        except Exception as exc:  # noqa: BLE001 - always finish the browser job on worker failure
            self.update(error=str(exc) or "Mesure interrompue.")

    def query(self, params):
        if params.get("action") in (
            "live-status",
            "live-stop",
            "live-ping",
            "live-routes",
        ):
            with self.lock:
                if self.closed or (self.worker and self.worker.is_alive()):
                    raise ValueError("Mesure en cours ou Studio fermé.")
                if params["action"] == "live-status":
                    return self.live.status()
                return self.live.control(params)
        if params.get("action") == "vlan-preview":
            with self.lock:
                desk = self.desks.get("campus")
                if not desk or params.get("lab") != "campus":
                    raise ValueError("Sélectionnez le labo Campus.")
                return campus.preview(desk, params.get("access"))
        if params.get("action") == "ipv4-preview":
            lab = params.get("lab")
            with self.lock:
                if lab not in addressing.LABS or lab not in self.desks:
                    raise ValueError("Plan IPv4 indisponible dans ce scénario.")
                return addressing.preview(self.desks[lab])
        if params.get("action") == "console":
            with self.lock:
                desk = self.desks.get(params.get("lab"))
            if not desk:
                raise ValueError("Ouvrez la topologie.")
            return desk.console(params)
        if params.get("action") == "equipment":
            from .equipment import Equipment

            with self.lock:
                if self.equipment is None:
                    self.equipment = Equipment()
                return self.equipment.query(params)
        if params.get("action") == "campus-project":
            return build(params.get("access")).to_dict()
        if params.get("action") == "config":
            with self.lock:
                # A browser refresh should attach to the existing job, including
                # during boot, without replacing the report or starting new VMs.
                if (
                    self.resume
                    and "error" not in self.state
                    and ("progress" in self.state or self.live.status()["active"])
                ):
                    return self.resume
                return self.config
        if params.get("action") == "start":
            return self.start(params)
        with self.lock:
            if params.get("id") != self.serial:
                raise ValueError(
                    "Un autre onglet a changé le labo. Relancez la mesure."
                )
            if params.get("action") == "node-links":
                from .node_access import NodeAccess

                lab = self.active_lab
                if "result" not in self.state:
                    raise ValueError("Topologie indisponible.")
                if lab not in self.desks:
                    self.desks[lab] = NodeAccess(lab, self.state["result"])
                if lab == "campus":
                    self.desks[lab].observe_switch(
                        self.state["result"]["report"]["info"]
                    )
                return self.desks[lab].links
            if params.get("action") == "v2-show":
                if self.v2 is None or "result" not in self.state:
                    raise ValueError("Aucune simulation OSPF de V2 dans cette mesure.")
                console = self.v2
        if params.get("action") == "v2-show":
            # Outside the session lock: V2 may have a long idle time to catch up on.
            name = params.get("node")
            return {"node": name, "output": console.show(name, params.get("line"))}
        with self.lock:
            if params.get("action") == "stop":
                if (
                    self.worker
                    and self.worker.is_alive()
                    and "result" not in self.state
                ):
                    self.cancel.set()
            elif params.get("action") != "poll":
                raise ValueError("Action inconnue.")
            return self.state


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, data, mime="application/json", code=200):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
            "frame-ancestors 'none'; base-uri 'none'; object-src 'none'",
        )
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get("Host") != self.server.host or self.path not in STATIC:
            return self.reply(b"{}", code=404)
        mime, path = STATIC[self.path]
        data = path.read_bytes()
        if self.path == "/":
            data = data.replace(b"__TOKEN__", self.server.token.encode())
        self.reply(data, mime)

    def do_POST(self):
        if (
            self.path != "/api"
            or self.headers.get("Host") != self.server.host
            or self.headers.get("Origin") != "http://" + self.server.host
            or self.headers.get("X-Studio") != self.server.token
        ):
            return self.reply(b"{}", code=403)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 16384:
                raise ValueError("Requête invalide.")
            params = json.loads(self.rfile.read(length))
            if not isinstance(params, dict):
                raise TypeError("Objet attendu.")
            response = self.server.session.query(params)
        except (TypeError, ValueError) as exc:
            return self.reply(json.dumps({"error": str(exc)}).encode(), code=400)
        self.reply(json.dumps(response).encode())


class StudioServer(ThreadingHTTPServer):
    def server_close(self):
        super().server_close()
        with self.session.lock:
            self.session.closed = True
            self.session.cancel.set()
            worker = self.session.worker
        if worker:
            worker.join()
        self.session.live.close()
        for desk in self.session.desks.values():
            desk.close()
        if self.session.equipment:
            self.session.equipment.close()


def server(session):
    http = StudioServer(("127.0.0.1", 0), Handler)
    http.session = session
    http.host = "127.0.0.1:" + str(http.server_port)
    http.token = secrets.token_hex(32)
    return http


def serve(initial, path, routing):
    session = Session(initial, path, routing)
    with server(session) as http:
        url = f"http://{http.host}/"
        print(f"Network LABS Studio  {url}   (Ctrl+C pour quitter)", flush=True)
        webbrowser.open(url)

        def interrupt(*_):
            raise KeyboardInterrupt

        previous = signal.signal(signal.SIGTERM, interrupt)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            session.cancel.set()
        finally:
            signal.signal(signal.SIGTERM, previous)
