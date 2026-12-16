"""Take a fresh snapshot for each backend. No edit or external NIC reaches the original lab."""

import json
import struct
import time
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event

from netlabs.devices.apps import Ping
from netlabs.engine.events import Hop
from netlabs.engine.port import Port
from netlabs.net.packets import Icmp, protocol_name
from netlabs.project import from_dict

from network_labs.appliances import acl

from . import services, trace, v2_ospf
from .advertisements import routing_packets
from .guest import Guest
from .policy import model
from .switch_vm import CampusRouter
from .wan import (
    EXTRA,
    PROTOCOLS,
    RouterPair,
    ospf_packets,
    validate_ospf,
    verify_hellos,
)

SAMPLE = Path(__file__).resolve().parents[1] / "v2/labs/02-deux-reseaux.netlab"


@dataclass
class Report:
    info: dict
    runs: list = field(default_factory=list)
    frames: list = field(default_factory=list)
    console: object = field(default=None, repr=False)  # V2's routers after an OSPF measurement

    @property
    def ok(self):
        return (
            bool(self.runs)
            and all(row["ok"] for row in self.runs)
            and self.info.get("services", {}).get("ok", True)
            and self.info.get("v2", {}).get("agrees", True)
        )

    def data(self):
        return {
            "info": self.info,
            "runs": self.runs,
            "ok": self.ok,
            "frames": len(self.frames),
        }

    def export(self, folder):
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "report.json").write_text(
            json.dumps(self.data(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        if self.frames:
            (folder / "router.pcap").write_bytes(self.pcap())

    def pcap(self):
        capture = bytearray(struct.pack("<IHHIIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1))
        for ns, raw in self.frames:
            sec, us = divmod(ns // 1000, 1000000)
            capture.extend(struct.pack("<IIII", sec, us, len(raw), len(raw)))
            capture.extend(raw)
        return bytes(capture)


WAN = Path(__file__).with_name("wan.netlab")
CAMPUS = Path(__file__).with_name("campus.netlab")
TRUNK = SAMPLE.with_name("03-vlans-et-routeur.netlab")


@dataclass(frozen=True)
class Interface:
    """A routed IOS interface and its physical carrier, ordered by the chosen flow."""

    port: Port
    name: str
    parent: str
    vlan: int | None = None

    @property
    def address(self):
        return self.port.device.interface(self.name).address

    @property
    def linux(self):
        return self.parent if self.vlan is None else f"{self.parent}.{self.vlan}"

    def describe(self):
        return {
            "name": self.name,
            "router": self.port.device.name,
            "address": str(self.address),
            "mac": str(self.port.mac),
            "carrier": self.port.name,
            "linux": self.linux,
            "vlan": self.vlan,
        }


def interfaces(router, src, dst):
    active = [p for p in router.ports.values() if p.is_up]
    if router.subinterfaces:
        subs = list(router.subinterfaces.values())
        if (
            len(active) != 1
            or not 2 <= len(subs) <= 16
            or router.interface(active[0].name).address
            or any(
                s.port is not active[0]
                or not s.is_up()
                or s.native
                or not s.interface.address
                or not 1 <= s.vlan <= 4094
                for s in subs
            )
        ):
            raise ValueError(
                "Le trunk nécessite un port actif sans IP et 2 à 16 sous-interfaces dot1Q actives, taguées et adressées."
            )
        candidates = [Interface(s.port, s.name, "eth0", s.vlan) for s in subs]
    elif len(active) == 2:
        candidates = [Interface(p, p.name, f"eth{i}") for i, p in enumerate(active)]
    else:
        raise ValueError(
            "Utilisez deux ports routés ou un trunk avec sous-interfaces dot1Q."
        )

    def gateway(host):
        for iface in candidates:
            addr = iface.address
            if (
                addr
                and addr.network == host.address.network
                and addr.ip == host.gateway
            ):
                return iface
        raise ValueError(f"Vérifiez la passerelle et le masque de {host.name}.")

    first, second = gateway(src), gateway(dst)
    if first == second:
        raise ValueError("Les PC doivent être sur deux réseaux différents.")
    if first.vlan is None:
        # Virtio enumeration follows the order in which we create the two NICs.
        return [
            Interface(first.port, first.name, "eth0"),
            Interface(second.port, second.name, "eth1"),
        ]
    return [first, second, *(i for i in candidates if i not in (first, second))]


def wan_interfaces(routers, src, dst):
    """Validate the V2 reference routes independently of Linux route acquisition."""

    def side(host):
        for router in routers:
            active = [p for p in router.ports.values() if p.is_up]
            if len(active) != 2 or router.subinterfaces:
                raise ValueError(
                    "WAN · Deux ports physiques actifs sont requis sur chaque routeur."
                )
            for port in active:
                addr = router.interface(port.name).address
                if (
                    addr
                    and addr.network == host.address.network
                    and addr.ip == host.gateway
                ):
                    transit = next(p for p in active if p is not port)
                    return Interface(port, port.name, "eth0"), Interface(
                        transit, transit.name, "eth1"
                    )
        raise ValueError(f"WAN · Passerelle incorrecte pour {host.name}.")

    a, x = side(src)
    b, y = side(dst)
    if (
        x.port.peer is not y.port
        or not x.address
        or not y.address
        or x.address.network != y.address.network
        or x.address.ip == y.address.ip
        or a.address.network.overlaps(b.address.network)
    ):
        raise ValueError(
            "WAN · Reliez les routeurs directement sur un réseau de transit commun."
        )
    for local, remote, peer in [(a, b, y), (b, a, x)]:
        router = local.port.device
        routes = router.stack.statics
        if (
            len(routes) != 1
            or routes[0].network != remote.address.network
            or routes[0].next_hop != peer.address.ip
            or routes[0].interface is not None
            or routes[0].distance != 1
        ):
            raise ValueError(
                f"{router.name} · La référence V2 nécessite une route statique vers {remote.address.network} via {peer.address.ip}."
            )
    return [a, b, x, y]


def topology(data, source=None, target=None):
    p = from_dict(data)
    devices = list(p.devices.values())
    routers = [d for d in devices if d.kind == "router"]
    hosts = [d for d in devices if d.kind == "pc"]
    if (
        p.refused
        or len(routers) not in (1, 2)
        or len(hosts) < 2
        or any(d.kind not in ("pc", "router", "switch") for d in devices)
    ):
        raise ValueError(
            "Sélectionnez un labo local avec un ou deux routeurs et deux PC, sans Internet."
        )
    for r in routers:
        if (
            r.loopbacks
            or (len(routers) == 1 and r.stack.statics)
            or r.dhcp.pools
            or r.nat.roles
            or r.nat.rules
            or r.nat.statics
            or r.acls
            or (
                r.bridging
                and (r.bridging.services or r.bridging.nves or r.bridging.domains)
            )
        ):
            raise ValueError(
                "Ce scénario exclut NAT, ACL préexistantes, services et boucles locales."
            )
    if any(h.dhcp.enabled for h in hosts):
        raise ValueError("Choisissez des adresses statiques pour la comparaison.")
    src = p.devices.get(source) if source else hosts[0]
    dst = (
        p.devices.get(target) if target else next((h for h in hosts if h != src), None)
    )
    if (
        src not in hosts
        or dst not in hosts
        or not src.address
        or not dst.address
        or src == dst
    ):
        raise ValueError("Deux PC distincts avec IPv4 sont nécessaires.")
    if len(routers) == 2:
        return p, src, dst, wan_interfaces(routers, src, dst)
    return p, src, dst, interfaces(routers[0], src, dst)


def insert_firewall(project, ports):
    """A two-port V2 switch models the L2 path. Only the temporary snapshot changes."""
    if "FW1" in project.devices or len(ports) != 4 or ports[0].vlan is not None:
        raise ValueError("FW1 nécessite le transit de deux routeurs WAN.")
    fw = project.add("cisco-2960", "FW1")
    project.lab.unplug(ports[2].port.link)
    pair = []
    for index, transit in enumerate(ports[2:]):
        name = f"GigabitEthernet0/{index + 1}"
        member = fw.ports[name]
        project.lab.plug(transit.port, member)
        pair.append(Interface(member, name, f"eth{index}"))
    return pair


def probe(p, src, dst, guest=None):
    if isinstance(guest, CampusRouter):
        return guest.probe(src, dst)
    events = []

    def hear(e):
        if isinstance(e, Hop):
            body = getattr(e.frame.payload, "payload", None)
            events.append(
                {
                    "sender": e.sender.device.name,
                    "receiver": e.receiver.device.name,
                    "protocol": protocol_name(e.frame),
                    "vlan": e.frame.vlan,
                    "mac_src": str(e.frame.src),
                    "mac_dst": str(e.frame.dst),
                    "source": str(getattr(e.frame.payload, "src", "")),
                    "destination": str(getattr(e.frame.payload, "dst", "")),
                    "tx": e.sender.name,
                    "rx": e.receiver.name,
                    "ttl": getattr(e.frame.payload, "ttl", None),
                    "seq": body.seq if isinstance(body, Icmp) else None,
                    "time_us": e.sent,
                    "echo": body.type if isinstance(body, Icmp) else None,
                }
            )

    p.lab.fabric.listeners.append(hear)
    try:
        job = Ping(
            src.stack,
            dst.address.ip,
            count=4,
            timeout=1_000_000,
            interval=50_000,
            data=32,
            wait_on_failure=False,
        ).start()
        if guest is None:
            if not p.lab.run_while(lambda: not job.done, seconds=12):
                raise RuntimeError("Délai de simulation dépassé")
        else:
            # Keep the simulated endpoints in wall time while Linux is on the link.
            start = time.monotonic()
            origin = p.lab.clock.now
            while not job.done:
                guest.pump(0.002)
                elapsed = time.monotonic() - start
                if elapsed > 12:
                    raise RuntimeError("Délai du test hybride dépassé")
                p.lab.clock.run_until(origin + round(elapsed * 1e6))
        replies = sum(pr.outcome == "reply" for pr in job.probes)
        delivered = sum(e["receiver"] == dst.name and e["echo"] == 8 for e in events)
        return {
            "replies": replies,
            "sent": len(job.probes),
            "delivered": delivered,
            "events": events,
        }
    finally:
        p.lab.fabric.listeners.remove(hear)


PHASES = [("allow", "permit"), ("block", "deny"), ("restore", "permit")]


def control_host(p, ports):
    """Use the first PC in a third routed VLAN to expose an overbroad deny."""
    if ports[0].vlan is None:
        return None
    for iface in ports[2:]:
        for host in p.devices.values():
            if (
                host.kind == "pc"
                and host.address
                and host.address.network == iface.address.network
                and host.gateway == iface.address.ip
            ):
                return host, iface
    return None


def control_probe(p, src, control, ingress, guest=None):
    host, iface = control
    info = {
        "src": str(src.address.ip),
        "dst": str(host.address.ip),
        "target": host.name,
        "ports": [ingress.describe(), iface.describe()],
    }
    if guest:
        start = len(guest.frames)
    else:
        # Resolve the extra gateway neighbour before the measured simulated series.
        probe(p, src, host)
    result = probe(p, src, host, guest)
    if guest:
        result["frame_range"] = [start, len(guest.frames)]
        observed = trace.capture(guest.frames, start, info["ports"])
    else:
        observed = trace.simulated(result["events"], ingress.port.device.name)
    valid = trace.valid(observed, info, False)
    return dict(
        **result,
        info=info,
        trace=observed,
        trace_ok=valid,
        ok=valid and result["replies"] == result["delivered"] == 4,
    )


def offline(p, src, dst, ingress, mode, action, control, *, bridge=False):
    """Evaluate V1's ACL at the selected router or transparent bridge ingress."""
    name = "br0" if bridge else ingress.linux
    node, decision = model(src.address.ip, dst.address.ip, action, name)
    hits = 0

    def receive(frame, port):
        nonlocal hits
        ip = frame.payload
        if (
            frame.vlan == ingress.vlan
            and (bridge or frame.dst == port.mac)
            and isinstance(getattr(ip, "payload", None), Icmp)
        ):
            packet = {
                "source": str(ip.src),
                "destination": str(ip.dst),
                "protocol": "icmp",
            }
            verdict = acl.evaluate(node, name, packet)
            if ip.src == src.address.ip and ip.dst == dst.address.ip:
                hits += 1
            if verdict == "deny":
                return
        port.device.receive(frame, port)

    p.lab.fabric.external_ports[ingress.port] = receive
    try:
        result = probe(p, src, dst)
        if mode == "block" and control:
            result["control"] = control_probe(p, src, control, ingress)
    finally:
        del p.lab.fabric.external_ports[ingress.port]
    expected = 4 if action == "permit" else 0
    ok = (
        decision == action
        and result.get("control", {}).get("ok", True)
        and hits == result["sent"] == 4
        and result["replies"] == result["delivered"] == expected
    )
    return dict(mode=mode, decision=decision, hits=hits, **result, ok=ok)


def run(
    data,
    source=None,
    target=None,
    *,
    hybrid=True,
    campus=False,
    live=None,
    firewall=False,
    profile="all",
    service_policy=None,
    ospf_plan=None,
    routing="ospf",
    notify=lambda s: None,
    cancelled=None,
):
    cancelled = cancelled or Event()
    p, src, dst, ports = topology(data, source, target)
    if service_policy is not None:
        if not hybrid or not firewall or profile != "all":
            raise ValueError("Politique personnalisée réservée à FW1 sous Linux.")
        services.validate_policy(service_policy)
    if profile not in services.CHOICES or (profile != "all" and not firewall):
        raise ValueError("Profil réservé au pare-feu WAN.")
    if not isinstance(routing, str) or routing not in PROTOCOLS:
        raise ValueError("Protocole WAN invalide.")
    routers = list(dict.fromkeys(i.port.device.name for i in ports))
    wan = len(routers) == 2
    if routing in EXTRA and (not wan or firewall):
        raise ValueError("Ce protocole exige un WAN direct à deux routeurs.")
    if ospf_plan is not None:
        if not hybrid or routing != "ospf" or set(routers) != {"R1", "R2"} or firewall:
            raise ValueError("Plan OSPF réservé au WAN Linux R1 et R2.")
        validate_ospf(ospf_plan)
    bridge = insert_firewall(p, ports) if firewall else None
    report = Report(
        {
            "routers": routers,
            "wan": wan,
            "routing": routing if hybrid and wan else "static" if wan else "connected",
            "source": src.name,
            "target": dst.name,
            "router": ports[0].port.device.name,
            "src": str(src.address.ip),
            "dst": str(dst.address.ip),
            "ports": [iface.describe() for iface in ports],
            "trunk": ports[0].vlan is not None,
            "hybrid": hybrid,
        }
    )
    if firewall:
        report.info["firewall"] = {
            "name": "FW1",
            "bridge": "br0",
            "links": [
                [router, transit.name, "FW1", member.linux]
                for router, transit, member in zip(routers, ports[2:], bridge)
            ],
        }
    if wan and routing == "ospf":
        # V2 runs its own OSPF, configured as FRRouting is, instead of the static reference.
        notify("OSPF dans V2")
        plan = v2_ospf.configure(p, ports, ospf_plan)
        report.info["v2"] = v2_ospf.converge(p, ports, plan)
        report.console = v2_ospf.Console(p, routers)
    notify("Simulation V2")
    p.lab.run(5)
    row = probe(p, src, dst)
    # IOS can discard the first echo during ARP resolution. Measure a warm series too.
    warm = probe(p, src, dst)
    report.runs.append(
        dict(
            mode="simulation",
            cold_replies=row["replies"],
            **warm,
            ok=warm["replies"] == warm["delivered"] == 4,
        )
    )

    def audit(row):
        row["trace"] = trace.simulated(
            row["events"], routers, "FW1" if firewall else None
        )
        row["trace_ok"] = trace.valid(row["trace"], report.info, row["mode"] == "block")
        row["ok"] = row["ok"] and row["trace_ok"]

    audit(report.runs[0])
    if not report.ok:
        return report
    control = control_host(p, ports)
    predictions = [
        offline(
            p,
            src,
            dst,
            bridge[0] if bridge else ports[0],
            mode,
            action,
            control,
            bridge=firewall,
        )
        for mode, action in PHASES
    ]
    for prediction in predictions:
        audit(prediction)
    if not hybrid or not all(r["ok"] for r in predictions):
        report.runs.extend(predictions)
        return report
    notify("Vérification du labo" if live else "Démarrage du routeur Linux")
    p, src, dst, ports = topology(data, source, target)
    control = control_host(p, ports)
    if campus:
        if wan or len(ports) != 3 or not control:
            raise ValueError("SW1 nécessite le modèle Campus à trois VLAN.")
        runtime = CampusRouter(ports, cancelled, p.devices["SW1"], notify)
    elif wan:
        runtime = RouterPair(ports, cancelled, routing, notify, bridge, ospf_plan)
    else:
        runtime = Guest(ports, cancelled)
    if live:
        if not (campus or wan) or routing in EXTRA:
            raise ValueError("Mode direct indisponible pour ce scénario.")
        runtime = live.reuse(runtime)
    with runtime as guest:
        if firewall:
            for link, iface in zip(
                report.info["firewall"]["links"], guest.bridge_ports, strict=True
            ):
                link[-1] = iface.linux
        count = len(guest.machines) if campus else len(routers) + int(firewall)
        report.info.update(
            engine=guest.engine,
            kernel=guest.kernel,
            memory_mib=sum(vm.memory_mib for vm in guest.machines)
            if campus
            else Guest.memory_mib * count,
            vcpus=count,
            vms=count,
        )
        report.info["linux_addresses"] = {
            vm.ports[0].port.device.name: [
                line for line in vm.addresses if " inet " in line and " eth" in line
            ]
            for vm in (guest.routers if wan else [guest])
        }
        if wan:
            report.info.update(routes=guest.routes, convergence_ms=guest.convergence_ms)
            if "v2" in report.info:
                report.info["v2"]["agrees"] = v2_ospf.agrees(
                    report.info["v2"], guest.routes
                )
        if campus:
            report.info["vm_memory"] = {
                next(iter(vm.links)).device.name: vm.memory_mib for vm in guest.machines
            }
            report.info["endpoints"] = {k: pc.readback for k, pc in guest.pcs.items()}
        else:
            p.lab.fabric.external_ports.update(
                dict.fromkeys(guest.links, guest.receive)
            )
            p.lab.run(5)
        for (mode, action), reference in zip(PHASES, predictions):
            if wan and routing == "ospf" and mode == "restore":
                report.info["outage"] = guest.outage()
            notify(
                {
                    "allow": "Autorisation",
                    "block": "Blocage",
                    "restore": "Rétablissement",
                }[mode]
            )
            decision, listing = guest.apply(src.address.ip, dst.address.ip, action)
            start = len(guest.frames)
            result = probe(p, src, dst, guest)
            end = len(guest.frames)
            observed = trace.capture(
                guest.frames,
                start,
                report.info["ports"],
                guest.firewall.forwarded if firewall else None,
            )
            if firewall and mode == "block":
                status = guest.status()
                if len(status) != 2:
                    raise RuntimeError("Le filtrage a interrompu le routage WAN.")
                report.info["firewall"]["routes_during_block"] = status
            if mode == "block" and control:
                notify("Vérification du flux témoin")
                result["control"] = control_probe(p, src, control, ports[0], guest)
            hits = guest.hits()
            verified = trace.valid(observed, report.info, mode == "block")
            expected = 4 if decision == "permit" else 0
            ok = (
                verified
                and result.get("control", {}).get("ok", True)
                and decision == action
                and hits == reference["hits"] == result["sent"] == 4
                and reference["replies"] == reference["delivered"] == expected
                and result["replies"] == result["delivered"] == expected
            )
            report.runs.append(
                dict(
                    mode=mode,
                    decision=decision,
                    rules=listing,
                    hits=hits,
                    reference=reference,
                    trace=observed,
                    trace_ok=verified,
                    frame_range=[start, end],
                    **result,
                    ok=ok,
                )
            )
        if firewall:
            report.info["services"] = services.exercise(guest, profile, service_policy)
        if wan:
            if len(guest.status()) != 2:
                raise RuntimeError("Une route WAN a disparu pendant les mesures.")
            report.info["ospf_packets"] = ospf_packets(guest.frames)
            if routing in EXTRA:
                report.info["routing_packets"] = routing_packets(
                    guest.frames, routing, ports
                )
            if ospf_plan is not None:
                verify_hellos(report.info["ospf_packets"], ports, ospf_plan)
                report.info["ospf_plan"] = ospf_plan
            if firewall:
                report.info["firewall"].update(
                    forwarded=guest.firewall.forwarded,
                    readback=guest.firewall.addresses,
                )
        if campus:
            report.info["switch"] = guest.switch.evidence()
        if live:
            report.info["live"] = live.status()
        report.frames = guest.frames
        report.info["ignored"] = guest.ignored
    return report
