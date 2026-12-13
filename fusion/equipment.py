"""Run the V1 product pages against session-only drafts, without Tk or a host executor."""

import threading
from copy import deepcopy

from network_labs.appliances.native_models import MODELS, short_name
from network_labs.appliances.ospf import enabled_interfaces
from network_labs.appliances.spec import validate
from network_labs.appliances.topology_edit import add_microvm_node
from network_labs.appliances.ui_quick import blank_project
from network_labs.appliances.vendor_config import HINTS, dialect
from network_labs.appliances.web_management import NativeDeviceAPI
from network_labs.web_api import Conflict
from network_labs.web_portal import WebPortal

ROLES = {"router": "R", "firewall": "FW", "switch": "SW"}


CATALOG = {
    m: {"brand": i["brand"], "model": short_name(i), "role": i["role"]}
    for m, i in MODELS.items()
    if i["role"] in ROLES
}
DEVICE_NAMES = {
    key: ROLES[m["role"]] + str(index)
    for index, (key, m) in enumerate(CATALOG.items(), 1)
}


class Project:
    pending = None
    config_key = None

    def __init__(self, spec):
        self.spec = spec
        self.view_lab = spec["name"]
        self.states, self.positions = {}, {}

    def manifest(self):
        return deepcopy(self.spec)

    editing_spec = manifest

    def commit_edit(self, spec):
        if [n["name"] for n in spec["nodes"]] != [
            n["name"] for n in self.spec["nodes"]
        ]:
            raise ValueError("Nom réservé à ce modèle dans Studio.")
        self.spec = validate(spec)

    # Desktop notifications have no Tk target in Studio.
    def choose_node(self, name):
        pass

    def load_config(self, force=False):
        pass

    def record_event(self, *args):
        pass


class Draft(Project):
    def __init__(self, model):
        role = MODELS[model]["role"]
        super().__init__(
            add_microvm_node(
                blank_project("studio-" + model),
                name=DEVICE_NAMES[model],
                role=role,
                model=model,
                # V1 validates absolute paths. This draft has no launch action.
                kernel="/draft/kernel",
                disk="/draft/disk",
                ports={"router": 2, "firewall": 3, "switch": 8}[role],
                addresses={
                    "router": "192.168.10.1/24,10.0.0.1/30",
                    "firewall": "203.0.113.2/30,192.168.10.1/24,10.0.50.1/24",
                    "switch": "",
                }[role],
            )
        )


class Equipment:
    """Use a single loopback portal and unique device names for the whole catalog."""

    def __init__(self):
        self.lock = threading.RLock()
        self.drafts = {}
        self.portal = WebPortal(self, native=True, dispatch=self.submit)

    def close(self):
        self.portal.close()

    def submit(self, action, payload):
        with self.lock:
            if action not in {"state", "apply", "cli", "route"}:
                return 403, {"error": "Action indisponible dans le brouillon Studio."}
            try:
                draft = next(
                    d
                    for d in self.drafts.values()
                    if d.spec["nodes"][0]["name"] == payload.get("node")
                )
                return 200, NativeDeviceAPI(draft).dispatch(action, payload)
            except Conflict as exc:
                return 409, {"error": str(exc)}
            except (ValueError, TypeError, KeyError, StopIteration) as exc:
                return 400, {"error": str(exc) or "Équipement inconnu."}

    def query(self, params):
        with self.lock:
            model = params.get("model")
            if model is None:
                return CATALOG
            if not isinstance(model, str) or model not in CATALOG:
                raise ValueError("Équipement inconnu.")
            if model not in self.drafts:
                self.drafts[model] = Draft(model)
            name = DEVICE_NAMES[model]
            action = "cli" if "text" in params else "state"
            payload = {"node": name}
            if action == "cli":
                payload.update(text=params["text"], revision=params.get("revision"))
            status, data = self.submit(action, payload)
            if status != 200:
                raise ValueError(data["error"])
            node = self.drafts[model].spec["nodes"][0]
            # Only export a typed OSPF identity when the transit can form an adjacency.
            profile = None
            if node["role"] == "router" and node.get("ospf"):
                transit = enabled_interfaces(node).get("eth1")
                if (
                    transit
                    and not transit["passive"]
                    and "eth1" not in node.get("shutdown", [])
                ):
                    profile = {"router_id": node["ospf"]["router_id"], "area": 0}
            return {
                "ospf": profile,
                "hint": HINTS.get(dialect(node)),
                "name": name,
                "url": self.portal.url(name),
                "config": data["config_text"],
                "revision": data["revision"],
            }
