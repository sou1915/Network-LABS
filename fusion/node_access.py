"""A topology's local consoles and product pages share one V1 project in memory."""

import secrets
import threading
from ipaddress import IPv4Interface

from network_labs.appliances.draft_lab import DraftLab
from network_labs.appliances.guest_console import Console
from network_labs.appliances.ios_store import vlan_name
from network_labs.appliances.spec import validate
from network_labs.appliances.topology_edit import add_microvm_node
from network_labs.appliances.ui_quick import blank_project
from network_labs.appliances.web_management import NativeDeviceAPI
from network_labs.appliances.web_observations import revision
from network_labs.web_api import Conflict
from network_labs.web_portal import WebPortal

from .campus import label
from .equipment import Project

# Each entry names the V1 training profile, not the firmware of a running VM.
PROFILES = {
    "router": ("cisco-ios-router", "Cisco IOS", "WebUI"),
    "switch": ("cisco-2960", "Catalyst 2960", "Device Manager"),
    "pc": ("windows-11", "Windows 11", "Bureau"),
    "firewall": ("fortigate", "FortiGate", "FortiOS"),
}


def project_for(lab, result):
    """Use server-derived addresses, cables and access VLANs, independent of ping direction."""
    info = result["report"]["info"]
    spec = blank_project("studio-" + lab)
    plugs = {d["name"]: [] for d in result["nodes"]}
    for a, x, b, y in result["links"]:
        plugs[a].append(x)
        plugs[b].append(y)
    mapping = {}
    for device in result["nodes"]:
        name, kind = device["name"], device["kind"]
        ports = plugs[name]
        # Keep FastEthernet access ports first, followed by the uplink.
        ports.sort(
            key=lambda p: (
                p.rstrip("0123456789"),
                int(p[len(p.rstrip("0123456789")) :] or 0),
            )
        )
        mapping[name] = {p: f"eth{i}" for i, p in enumerate(ports)}
        count = max(
            len(ports), {"pc": 1, "router": 2, "switch": 8, "firewall": 2}[kind]
        )
        campus_switch = lab == "campus" and kind == "switch"
        spec = add_microvm_node(
            spec,
            name=name,
            role="host" if kind == "pc" else kind,
            model="cisco-2960-campus" if campus_switch else PROFILES[kind][0],
            ports=4 if campus_switch else count,
            kernel="/draft/kernel",
            disk="/draft/disk",
        )
        node = spec["nodes"][-1]
        if kind == "pc":
            node["interfaces"]["eth0"] = device["address"]
            if device["gateway"]:
                node["gateway"] = device["gateway"]
        if kind == "switch":
            node["vlans"] = device["vlans"]
            if lab == "campus":
                label(node, info["access"])
            for key, mode in device["switchports"].items():
                if key in mapping[name]:
                    node["switchports"][mapping[name][key]] = mode
        if kind == "router":
            for p in info["ports"]:
                if p["router"] != name:
                    continue
                parent = mapping[name][p["carrier"]]
                if p["vlan"] is not None:
                    node["subinterfaces"][f"{parent}.{p['vlan']}"] = {
                        "parent": parent,
                        "vlan": p["vlan"],
                        "address": p["address"],
                    }
                else:
                    node["interfaces"][parent] = p["address"]
            if info["wan"]:
                other = [p for p in info["ports"] if p["router"] != name]
                peer = {p["linux"]: IPv4Interface(p["address"]) for p in other}
                node["guest_network"] = {
                    "addresses": [],
                    "routes": [
                        {
                            "network": str(peer["eth0"].network),
                            "gateway": str(peer["eth1"].ip),
                        }
                    ],
                }
    spec["links"] = [
        [[a, mapping[a][x]], [b, mapping[b][y]]] for a, x, b, y in result["links"]
    ]
    return validate(spec)


class TopologyDraft(DraftLab):
    """Serve the last measured MAC table only while the draft still matches."""

    snapshot = None

    def query_node(self, name, operation):
        if name == "SW1" and operation == "bridge-fdb" and self.snapshot:
            token, rows = self.snapshot
            if revision(self.get_spec()) == token:
                return "\n".join(f"{r['ifname']} {r['mac']} {r['vlan']}" for r in rows)
        return super().query_node(name, operation)


class NodeAccess(Project):
    def __init__(self, lab, result):
        super().__init__(project_for(lab, result))
        self.lock = threading.RLock()
        self.lab = lab
        self.applied = self.spec
        self.plan = None
        self.manager = TopologyDraft(self.manifest, self.commit_edit)
        self.consoles = {}
        self.api = NativeDeviceAPI(self)
        self.portal = WebPortal(self, native=True, dispatch=self.submit)
        self.links = {}
        for device in result["nodes"]:
            name = device["name"]
            _, profile, gui = PROFILES[device["kind"]]
            self.links[name] = {
                "profile": profile,
                "gui": gui,
                "url": self.portal.url(name) if gui else None,
            }

    def observe_switch(self, info):
        with self.lock:
            self.manager.snapshot = None
            if info.get("switch") and (
                self.plan is None or info["access"] == self.plan
            ):
                self.manager.snapshot = (
                    revision(self.applied),
                    info["switch"]["learned"],
                )

    def close(self):
        self.portal.close()

    def submit(self, action, payload):
        # No runtime, external programs or desktop actions in the web portal.
        if action not in {"state", "apply", "cli", "route", "host_ip", "host_command"}:
            return 403, {"error": "Action indisponible dans le brouillon."}
        with self.lock:
            try:
                response = self.api.dispatch(action, payload)
                if (
                    self.lab == "campus"
                    and payload.get("node") == "SW1"
                    and "device" in response
                ):
                    device = response["device"]
                    sw = next(n for n in self.spec["nodes"] if n["name"] == "SW1")
                    device["vlan_names"] = {
                        vid: vlan_name(sw, vid) for vid in sw["vlans"]
                    }
                    snapshot = self.manager.snapshot
                    device["linux_fdb"] = (
                        snapshot[1]
                        if snapshot and snapshot[0] == response["revision"]
                        else None
                    )
                return 200, response
            except Conflict as exc:
                return 409, {"error": str(exc)}
            except (ValueError, KeyError, TypeError) as exc:
                return 400, {"error": str(exc)}

    def console(self, params):
        name = params.get("node")
        if not isinstance(name, str) or name not in self.links:
            raise ValueError("Équipement absent de cette topologie.")
        with self.lock:
            token = params.get("console")
            if token is None:
                if "line" in params or "close" in params:
                    raise ValueError("Ouvrez la console.")
                # Keep each browser's command modes private. Bound abandoned sessions.
                if len(self.consoles) >= 64:
                    self.consoles.pop(next(iter(self.consoles)))
                token = secrets.token_urlsafe(24)
                shell = Console(self.view_lab, name, lambda _: self.manager)
                reply = shell.greeting()
            else:
                shell, previous = self.consoles.get(token, (None, None))
                if shell is None or shell.name != name:
                    raise ValueError("Session expirée. Rouvrez la console du nœud.")
                if params.get("close") is True:
                    del self.consoles[token]
                    return {"closed": True}
                line = params.get("line")
                if (
                    not isinstance(line, str)
                    or len(line) > 512
                    or not line.isprintable()
                ):
                    raise ValueError(
                        "Une ligne de 512 caractères maximum est attendue."
                    )
                # IOS applies each command against its configuration-mode snapshot.
                # A concurrent web edit must not be overwritten by an older block.
                if shell.mode == "config" and previous != revision(self.spec):
                    shell = Console(self.view_lab, name, lambda _: self.manager)
                    reply = "Le brouillon a changé dans une autre fenêtre. Mode configuration fermé. Commande ignorée."
                else:
                    reply = self.execute(shell, line)
                if reply is None:
                    del self.consoles[token]
                    return {"closed": True}
            self.consoles[token] = (shell, revision(self.spec))
            prompt = shell.prompt()
            return {
                "console": token,
                "prompt": prompt,
                "reply": reply,
                "secret": prompt.strip() == "Password:",
            }

    @staticmethod
    def execute(shell, line):
        try:
            reply = shell.line(line) or ""
        except EOFError:
            return None
        except (KeyError, TypeError, ValueError, IndexError) as exc:
            return "% " + str(exc)
        return reply
