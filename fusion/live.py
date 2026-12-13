"""A Studio-owned Linux lab. The idle relay and measurements share one wire lock."""

import secrets
import threading
import time
from contextlib import ExitStack, contextmanager
from uuid import UUID

from .pc_vm import field
from .wan import RouterPair


def identities(guest):
    result = {}
    wan = isinstance(guest, RouterPair)
    names = (
        [vm.ports[0].port.device.name for vm in guest.machines]
        if wan
        else ["R1", "SW1", *guest.pcs]
    )
    for name, vm in zip(names, guest.machines, strict=True):
        if not vm.live_capable or (wan and not vm.wan_live):
            raise RuntimeError("Image sans mode direct. Relancez bash fusion.sh setup")
        vm.write("identity")
        result[name] = str(
            UUID(
                field(
                    vm.read_until("IDENTIFIED", pump=guest.pump if wan else None),
                    "BOOT_ID ",
                )
            )
        )
    if len(set(result.values())) != len(names):
        raise RuntimeError("Les identifiants Linux doivent être distincts.")
    return result


def reset_capture(guest):
    # Previous reports retain their lists, including the original PCAP offsets.
    if isinstance(guest, RouterPair):
        guest.reset_capture()
        return
    for vm in guest.machines:
        vm.frames = []
        vm.ignored = 0
    guest.events = []
    guest.start = time.monotonic_ns()


def reconfigure(guest, requested):
    # Keep the original socket map. The first interface follows the ACL direction.
    guest.ports = requested.ports
    changes = []
    if guest.switch.vlans != requested.switch.vlans:
        guest.switch.vlans = requested.switch.vlans
        guest.switch.set_vlans("revlans")
        guest.write("retag")
        guest.configure()
        changes.extend(["SW1", "R1"])
    for name, pc in guest.pcs.items():
        host = requested.pcs[name].host
        if (host.address, host.gateway) != (pc.host.address, pc.host.gateway):
            pc.host = host
            pc.write("address")
            pc.configure()
            changes.append(name)
    return changes


class LiveLab:
    def __init__(self):
        self.lock = threading.RLock()
        self.resources = ExitStack()
        self.guest = None
        self.error = ""

    def close(self):
        with self.lock:
            self.guest = None
            self.resources.close()

    def relay(self, guest, done):
        while not done.wait(0.04):
            with self.lock:
                if guest is not self.guest:
                    return
                try:
                    if any(vm.proc.poll() is not None for vm in guest.machines):
                        raise RuntimeError("Une VM a quitté la session.")
                    guest.pump(0)
                    if any(vm.frames for vm in guest.machines):
                        reset_capture(guest)
                except (RuntimeError, OSError, ValueError) as exc:
                    self.error = str(exc)
                    self.close()
                    return

    def status(self):
        with self.lock:
            guest = self.guest
            if guest is None:
                return {"active": False, "reason": self.error}
            if isinstance(guest, RouterPair):
                details = {
                    "lab": "firewall" if guest.firewall else "wan",
                    "routing": guest.protocol,
                    "ingress": guest.ingress if guest.firewall else None,
                }
            else:
                details = {
                    "lab": "campus",
                    "vlans": guest.switch.vlans,
                    "hosts": {
                        k: str(pc.host.address.ip) for k, pc in guest.pcs.items()
                    },
                }
            return {
                **details,
                "active": True,
                "session": self.session,
                "runs": self.runs,
                "seconds": int(time.monotonic() - self.started),
                "boot_ids": self.ids,
                "changes": self.changes,
            }

    @contextmanager
    def reuse(self, requested):
        with self.lock:
            wan = isinstance(requested, RouterPair)
            if self.guest is not None and (
                wan != isinstance(self.guest, RouterPair)
                or (wan and requested.signature != self.guest.signature)
            ):
                raise ValueError(
                    "Le plan réseau a changé. Arrêtez la session puis redémarrez avec le nouveau plan."
                )
            if wan:
                requested.persistent = True
            cold = self.guest is None
            try:
                if cold:
                    self.error = ""
                    guest = self.resources.enter_context(requested)
                    self.ids = identities(guest)
                    self.guest = guest
                    self.session = secrets.token_hex(12)
                    self.started = time.monotonic()
                    self.runs = 0
                    self.changes = []
                    done = threading.Event()
                    self.resources.callback(done.set)
                    threading.Thread(
                        target=self.relay, args=(guest, done), daemon=True
                    ).start()
                else:
                    guest = self.guest
                    for vm in guest.machines:
                        vm.cancelled = requested.cancelled
                    if wan:
                        guest.reset_capture()
                        guest.reattach(requested)
                    else:
                        requested.notify(
                            "Vérification des cinq VM et application à chaud"
                        )
                        self.changes = reconfigure(guest, requested)
                    if identities(guest) != self.ids:
                        raise RuntimeError("Une VM a redémarré. Session interrompue.")
                if not wan:
                    reset_capture(guest)
                self.runs += 1
                yield guest
                reset_capture(guest)
            except BaseException:
                self.close()
                raise

    def control(self, params):
        with self.lock:
            guest = self.guest
            if guest is None or params.get("session") != self.session:
                raise ValueError("Session expirée. Actualisez le labo.")
            if params["action"] == "live-stop":
                self.close()
                return self.status()
            if params.get("runs", self.runs) != self.runs:
                raise ValueError("Le labo a changé. Actualisez la page.")
            if isinstance(guest, RouterPair):
                if params["action"] != "live-routes":
                    raise ValueError("Choisissez un labo Campus pour le ping direct.")
                try:
                    if identities(guest) != self.ids:
                        raise RuntimeError("Identifiants de démarrage modifiés.")
                    routes = guest.status()
                    rules = []
                    if guest.firewall:
                        guest.firewall.write("stats")
                        rules = guest.firewall.read_until("STATS", pump=guest.pump)
                    return {
                        **self.status(),
                        "routes": routes,
                        "rules": rules,
                        "readbacks": guest.readbacks,
                    }
                except (RuntimeError, OSError, ValueError) as exc:
                    self.close()
                    raise ValueError(f"Session interrompue · {exc}") from exc
                finally:
                    reset_capture(guest)
            if params["action"] != "live-ping":
                raise ValueError("Lecture réservée aux routeurs WAN.")
            src, dst = params.get("source"), params.get("target")
            if src not in guest.pcs or dst not in guest.pcs or src == dst:
                raise ValueError("Choisissez deux PC différents du Campus.")
            reset_capture(guest)
            try:
                result = guest.pcs[src].ping(guest.pcs[dst], guest.pump)
                return dict(source=src, target=dst, **result)
            except (RuntimeError, OSError, ValueError) as exc:
                self.close()
                raise ValueError(f"Session interrompue · {exc}") from exc
            finally:
                reset_capture(guest)
