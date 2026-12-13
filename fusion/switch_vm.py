"""Campus uses one Linux VM per network device. Only R1 records the trunk PCAP."""

import json
import select
import time
from dataclasses import dataclass

from netlabs.engine.port import Port
from netlabs.net.packets import Icmp, protocol_name

from .guest import Guest
from .pc_vm import Endpoint
from .wire import decode


@dataclass(frozen=True)
class Member:
    port: Port


def read_table(lines):
    # BusyBox console can interleave kernel notices before the JSON line.
    return json.loads(next((line for line in lines if line.startswith("[")), "[]"))


def verify_table(table, vlans):
    expected = {
        f"eth{i}": {vid: {"PVID", "Egress Untagged"}} for i, vid in enumerate(vlans)
    }
    expected["eth3"] = {vid: set() for vid in vlans}
    observed = {
        row["ifname"]: {x["vlan"]: set(x.get("flags", [])) for x in row["vlans"]}
        for row in table
        if row.get("vlans")
    }
    if observed != expected:
        raise RuntimeError(f"SW1 · Table VLAN Linux inattendue · {table}")


class Switch(Guest):
    def __init__(self, sw, cancelled):
        names = [
            "FastEthernet0/1",
            "FastEthernet0/2",
            "FastEthernet0/3",
            "GigabitEthernet0/1",
        ]
        members = [Member(sw.ports[name]) for name in names]
        access = [sw.switchports[name] for name in names[:3]]
        trunk = sw.switchports[names[3]]
        self.vlans = [p.access_vlan for p in access]
        if (
            len(set(self.vlans)) != 3
            or any(type(v) is not int or not 2 <= v <= 1001 for v in self.vlans)
            or any(p.mode != "access" for p in access)
            or trunk.mode != "trunk"
            or trunk.native_vlan != 1
            or not set(self.vlans).issubset(trunk.allowed)
            or any(not m.port.is_up for m in members)
        ):
            raise ValueError(
                "SW1 · Vérifiez les trois ports d’accès et le trunk Campus."
            )
        super().__init__(members, cancelled)

    def configure(self):
        if not self.vlan_switch:
            raise RuntimeError("Image SW1 absente. Relancez bash fusion.sh setup")
        self.set_vlans("switch")

    def set_vlans(self, op):
        self.write(op)
        for vid in self.vlans:
            self.write(str(vid))
        self.table = read_table(self.read_until("READY"))
        verify_table(self.table, self.vlans)

    def evidence(self):
        self.write("switching")
        learned = read_table(self.read_until("LEARNED"))
        return {"name": "SW1", "bridge": "br0", "vlans": self.table, "learned": learned}


class CampusRouter(Guest):
    def __init__(self, ports, cancelled, sw, notify):
        super().__init__(ports, cancelled)
        self.switch = Switch(sw, cancelled)
        self.notify = notify

        endpoints = [
            Endpoint(Member(m.port.peer), cancelled) for m in self.switch.ports[:3]
        ]
        self.pcs = {pc.host.name: pc for pc in endpoints}
        if len(self.pcs) != 3 or self.switch.ports[3].port.peer is not ports[0].port:
            raise ValueError("Câblage Campus incorrect.")
        self.machines = [self, self.switch, *endpoints]

    def boot(self):
        super().boot()
        self.notify("Démarrage de SW1 · Vérification des VLAN sous Linux")
        self.resources.enter_context(self.switch)
        for name, pc in self.pcs.items():
            self.notify(f"Démarrage de {name} · Vérification de la passerelle")
            self.resources.enter_context(pc)
        if len({pc.readback["boot_id"] for pc in self.pcs.values()}) != 3:
            raise RuntimeError("Identifiants de démarrage identiques.")
        # Use the actual topology cables. Copy raw Ethernet bytes directly to
        # the other guest so Linux ping payloads and checksums survive unchanged.
        sockets = {
            port: sock for vm in self.machines for port, sock in vm.links.items()
        }
        self.events = []
        self.sockets = list(sockets.values())
        self.start = time.monotonic_ns()
        for vm in self.machines:
            vm.tap = self.observe
            for port in vm.links:
                vm.relay[port] = sockets[port.peer]

    def observe(self, port, record):
        peer = port.peer
        if peer in self.links:
            self.frames.append(record)
        frame = decode(record[1])
        if not frame:
            return
        ip = frame.payload
        msg = getattr(ip, "payload", None)
        self.events.append(
            {
                "sender": port.device.name,
                "receiver": peer.device.name,
                "tx": port.name,
                "rx": peer.name,
                "mac_src": str(frame.src),
                "mac_dst": str(frame.dst),
                "protocol": protocol_name(frame),
                "vlan": frame.vlan,
                "source": str(getattr(ip, "src", "")),
                "destination": str(getattr(ip, "dst", "")),
                "ttl": getattr(ip, "ttl", None),
                "seq": msg.seq if isinstance(msg, Icmp) else None,
                "echo": msg.type if isinstance(msg, Icmp) else None,
                "time_us": (time.monotonic_ns() - self.start) // 1000,
            }
        )

    def pump(self, timeout):
        if select.select(self.sockets, [], [], timeout)[0]:
            for vm in self.machines:
                Guest.pump(vm, 0)

    def probe(self, src, dst):
        self.events = []
        result = self.pcs[src.name].ping(self.pcs[dst.name], self.pump)
        return {**result, "events": self.events}
