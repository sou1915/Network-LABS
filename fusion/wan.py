"""A pair of isolated Linux routers with a single, transparent Ethernet transit."""

import time
from contextlib import ExitStack
from ipaddress import IPv4Address

from .guest import Guest

PROTOCOLS = {
    "ospf": "OSPF",
    "static": "Statique",
    "bgp": "eBGP",
    "rip": "RIPv2",
    "isis": "IS-IS",
    "eigrp": "EIGRP",
}
EXTRA = set(PROTOCOLS) - {"static", "ospf"}


def validate_ospf(plan):
    if not isinstance(plan, dict) or set(plan) != {"R1", "R2"}:
        raise ValueError("Deux routeurs attendus, R1 et R2.")
    for name, config in plan.items():
        if (
            not isinstance(config, dict)
            or set(config) != {"area", "router_id"}
            or type(config["area"]) is not int
            or not 0 <= config["area"] <= 255
            or not isinstance(config["router_id"], str)
        ):
            raise ValueError(f"{name} · Identifiant IPv4 et zone de 0 à 255 requis.")
        rid = IPv4Address(config["router_id"])
        if rid.is_unspecified or rid.is_multicast or rid.is_reserved:
            raise ValueError(f"{name} · Identifiant OSPF invalide.")
    if plan["R1"]["area"] != plan["R2"]["area"]:
        raise ValueError("Le transit exige une zone commune.")
    if plan["R1"]["router_id"] == plan["R2"]["router_id"]:
        raise ValueError("Les identifiants OSPF doivent être distincts.")
    return plan


def learned(lines, subnet, peer, protocol, neighbor_id=None):
    """Match a Linux route (with optional nexthop id) and FRR's own adjacency."""
    route = next(
        (
            line
            for line in lines
            if line.startswith(f"{subnet} ")
            and f" via {peer} dev eth1 proto {protocol} " in f" {line} "
        ),
        None,
    )
    neighbor = None
    for line in lines:
        fields = line.split()
        if (
            protocol == "ospf"
            and fields[:1] == [str(neighbor_id or peer)]
            and "Full/" in line
        ):
            neighbor = "Full"
        elif (
            protocol == "bgp"
            and len(fields) >= 10
            and fields[0] == str(peer)
            and fields[9].isdigit()
            and int(fields[9]) > 0
        ):
            neighbor = "Established"
        elif (
            protocol == "isis"
            and fields[1:4] == ["eth1", "2", "Up"]
            or protocol == "eigrp"
            and fields[1:3] == [str(peer), "eth1"]
        ):
            neighbor = "Up"
    if route and (protocol in ("static", "rip") or neighbor):
        return {
            "prefix": str(subnet),
            "via": str(peer),
            "protocol": protocol,
            "neighbor": neighbor,
            "route": route,
        }
    return None


def ospf_packets(frames):
    """Index raw OSPFv2 messages on the transit. PCAP numbers start at one."""
    names = {
        1: "Hello",
        2: "DB Description",
        3: "LS Request",
        4: "LS Update",
        5: "LS Ack",
    }
    messages = []
    for number, (_, raw) in enumerate(frames, 1):
        if len(raw) < 58 or raw[12:14] != b"\x08\x00" or raw[23] != 89:
            continue
        offset = 14 + (raw[14] & 15) * 4
        if len(raw) < offset + 24 or raw[offset] != 2:
            continue
        messages.append(
            {
                "number": number,
                "type": names.get(raw[offset + 1], "Other"),
                "source": ".".join(map(str, raw[26:30])),
                "area": int.from_bytes(raw[offset + 8 : offset + 12], "big"),
                "router_id": ".".join(map(str, raw[offset + 4 : offset + 8])),
            }
        )
    return messages


def verify_hellos(messages, ports, plan):
    expected = {
        str(wan.address.ip): (
            plan[wan.port.device.name]["router_id"],
            plan[wan.port.device.name]["area"],
        )
        for wan in ports[2:]
    }
    seen = set()
    for msg in messages:
        if msg["type"] == "Hello":
            if expected.get(msg["source"]) != (msg["router_id"], msg["area"]):
                raise RuntimeError("Zone ou identifiant inattendu dans un Hello OSPF.")
            seen.add(msg["source"])
    if seen != set(expected):
        raise RuntimeError("Hello OSPF absent de la capture.")


class RouterPair:
    """Run both VMs with independent processes and share one chronological capture."""

    def __init__(
        self, ports, cancelled, protocol, notify, bridge_ports=None, ospf_plan=None
    ):
        self.plan = ospf_plan
        self.bridge_ports = bridge_ports
        self.firewall = None
        self.ports = ports
        self.protocol = protocol
        self.notify = notify
        self.cancelled = cancelled
        self.resources = ExitStack()
        self.frames = []
        self.routers = []
        self.persistent = False
        self.endpoints_ready = False
        self.ingress = "eth0"

    @property
    def machines(self):
        return [*self.routers, self.firewall] if self.firewall else self.routers

    @property
    def signature(self):
        # Direction is a property of the test, not the physical topology.
        ports = sorted(
            (i.port.device.name, i.name, str(i.address), str(i.port.mac))
            for i in self.ports
        )
        return (ports, self.protocol, self.plan, bool(self.bridge_ports))

    def reattach(self, requested):
        """Bind fresh V2 LANs to the same guest NICs and keep the transit sockets."""
        self.notify = requested.notify
        self.cancelled = requested.cancelled
        self.notify("Vérification des routes sur les VM actives")
        by_name = {vm.ports[0].port.device.name: vm for vm in self.routers}
        self.ports = requested.ports
        self.routers = [by_name[i.port.device.name] for i in self.ports[:2]]
        self.edge, self.remote = self.routers
        self.links = {}
        for vm, lan in zip(self.routers, self.ports[:2], strict=True):
            vm.links[lan.port] = vm.links.pop(vm.ports[0].port)
            vm.ports[0] = lan
            self.links[lan.port] = vm
        if self.firewall:
            self.bridge_ports = [
                self.bridge_by_name[i.port.device.name] for i in self.ports[:2]
            ]
            self.ingress = self.bridge_ports[0].linux
        self.routes, self.convergence_ms = self.wait_routes()

    def reset_capture(self):
        # All nodes write to one PCAP. Do not mutate exported reports.
        self.frames = []
        for vm in self.machines:
            vm.frames = self.frames
            vm.forwarded = {}
            vm.ignored = 0

    def __enter__(self):
        try:
            for lan, wan in zip(self.ports[:2], self.ports[2:]):
                self.notify(f"Démarrage de {lan.port.device.name} sous Linux")
                vm = self.resources.enter_context(Guest([lan, wan], self.cancelled))
                vm.frames = self.frames
                self.routers.append(vm)
            self.edge, self.remote = self.routers
            self.engine = self.edge.engine
            self.kernel = self.edge.kernel
            self.links = {vm.ports[0].port: vm for vm in self.routers}
            if self.bridge_ports:
                self.notify("Démarrage du pare-feu transparent FW1")
                self.firewall = self.resources.enter_context(
                    Guest(self.bridge_ports, self.cancelled, bridge=True)
                )
                self.firewall.frames = self.frames
                self.bridge_by_name = {
                    i.port.device.name: side
                    for i, side in zip(self.ports[:2], self.bridge_ports, strict=True)
                }
                for vm, iface in zip(self.routers, self.bridge_ports):
                    self.firewall.relay[iface.port] = vm.links[vm.ports[1].port]
            self.restore_transit()
            self.configure()
            return self
        except BaseException:
            self.resources.close()
            raise

    def __exit__(self, *args):
        self.resources.close()

    def directions(self):
        return ((self.edge, self.remote), (self.remote, self.edge))

    def restore_transit(self):
        for i, (vm, other) in enumerate(self.directions()):
            peer = (
                self.firewall.links[self.bridge_ports[i].port]
                if self.firewall
                else other.links[other.ports[1].port]
            )
            vm.relay[vm.ports[1].port] = peer

    def configure(self):
        self.notify(
            f"{PROTOCOLS[self.protocol]} · apprentissage des routes"
            if self.protocol != "static"
            else "Installation des routes statiques"
        )
        # Under CPU contention, TCG can take longer to load zebra and the
        # protocol daemon. Route convergence has its own deadline below.
        startup = 45 if self.engine == "QEMU/TCG" else 12
        for vm, other in self.directions():
            if self.protocol in EXTRA:
                if not vm.multi_routing:
                    raise RuntimeError(
                        "Image incompatible. Relancez bash fusion.sh setup"
                    )
                local, remote = vm.ports[1].address, other.ports[1].address
                site = 1 if local.ip < remote.ip else 2
                vm.write(
                    f"{self.protocol}\n{site} {local.ip} {remote.ip} {65000 + site} {65003 - site} "
                    f"{vm.ports[0].address.network} {local.network} {other.ports[0].address.network}"
                )
                vm.read_until("STARTED", startup, pump=self.pump)
            elif self.protocol == "ospf":
                if self.plan:
                    if not vm.custom_ospf:
                        raise RuntimeError(
                            "Image OSPF incompatible. Relancez bash fusion.sh setup"
                        )
                    config = self.plan[vm.ports[0].port.device.name]
                    vm.write(f"ospf-plan\n{config['router_id']} {config['area']}")
                else:
                    vm.write("ospf")
                vm.read_until("STARTED", startup, pump=self.pump)
            else:
                vm.write(
                    f"route\n{other.ports[0].address.network} {other.ports[1].address.ip}"
                )
                vm.read_until("INSTALLED", pump=self.pump)
        self.routes, self.convergence_ms = self.wait_routes()

    def wait_routes(self):
        start = time.monotonic()
        deadline = start + 40
        while time.monotonic() < deadline:
            routes = self.status()
            if len(routes) == 2:
                return routes, round((time.monotonic() - start) * 1000)
            until = time.monotonic() + 0.6
            while time.monotonic() < until:
                self.pump(0.01)
        raise RuntimeError(
            f"{PROTOCOLS[self.protocol]} · apprentissage incomplet sur les deux VM."
        )

    def outage(self):
        """Drop only transit frames until each Linux kernel has withdrawn its remote route."""
        self.notify("Coupure WAN · attente du retrait des deux routes")
        start = time.monotonic()
        first = len(self.frames)
        for vm in self.routers:
            vm.relay[vm.ports[1].port] = None
        down = {}
        try:
            while time.monotonic() - start < 20:
                until = time.monotonic() + 0.4
                while time.monotonic() < until:
                    self.pump(0.01)
                down = {}
                for vm, other in self.directions():
                    vm.write("status")
                    lines = vm.read_until("STATUS", pump=self.pump)
                    routes = [s for s in lines if " dev " in s]
                    remote = str(other.ports[0].address.network)
                    if (
                        any(
                            s.startswith(f"{vm.ports[0].address.network} dev eth0 ")
                            for s in routes
                        )
                        and not any(s.startswith(remote + " ") for s in routes)
                        and not any("Full/" in s for s in lines)
                    ):
                        down[vm.ports[0].port.device.name] = routes
                if len(down) == 2:
                    break
            else:
                raise RuntimeError(
                    "OSPF n’a pas retiré les deux routes après la coupure."
                )
        finally:
            self.restore_transit()
        withdrawal = round((time.monotonic() - start) * 1000)
        last = len(self.frames)
        self.notify("Lien rétabli · réapprentissage OSPF")
        routes, delay = self.wait_routes()
        return {
            "withdraw_ms": withdrawal,
            "withdrawn_tables": down,
            "recovery_ms": delay,
            "recovered_routes": routes,
            "dropped_range": [first, last],
        }

    def status(self):
        # FRR calls can be slow under TCG. Relay Hellos while waiting for each
        # serial reply so reading the neighbor table cannot break adjacency.
        routes = {}
        self.readbacks = {}
        for vm, other in self.directions():
            vm.write("status")
            lines = vm.read_until("STATUS", pump=self.pump)
            self.readbacks[vm.ports[0].port.device.name] = lines
            route = learned(
                lines,
                other.ports[0].address.network,
                other.ports[1].address.ip,
                self.protocol,
                self.plan[other.ports[0].port.device.name]["router_id"]
                if self.plan
                else None,
            )
            if route:
                routes[vm.ports[0].port.device.name] = route
        return routes

    def receive(self, frame, port):
        self.links[port].receive(frame, port)

    def pump(self, timeout):
        for vm in self.routers:
            vm.pump(timeout / (3 if self.firewall else 2))
        if self.firewall:
            self.firewall.pump(timeout / 3)

    def apply(self, src, dst, action):
        return (self.firewall or self.edge).apply(src, dst, action, pump=self.pump)

    def hits(self):
        return (self.firewall or self.edge).hits(pump=self.pump)

    @property
    def ignored(self):
        return sum(vm.ignored for vm in self.routers)
