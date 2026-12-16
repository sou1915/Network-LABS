"""V2's own OSPF on the WAN. R1 and R2 are configured on their IOS command line as guest.sh
configures FRRouting in the Linux routers, so both sides can be compared."""

import threading
import time

from netlabs.devices import routing
from netlabs.vendors.ios.session import IosSession

PROCESS = 1
LIMIT = 120  # simulated seconds for both routers to learn the remote LAN
MAX_IDLE = 3600  # simulated seconds a console catches up at most, per command
SETTLE = 45  # the LAN interfaces leave WAITING after 40 s: the outputs are read after that
SHOWN = (
    "show ip ospf neighbor",
    "show ip ospf interface brief",
    "show ip route ospf",
)


def plan_for(ports, plan=None):
    """Each router's ID and area: the Studio plan, else what guest.sh picks (transit address, area 0)."""
    a, b, x, y = ports
    result = {}
    for lan, transit in ((a, x), (b, y)):
        name = lan.port.device.name
        if plan:
            result[name] = {"router_id": plan[name]["router_id"], "area": plan[name]["area"]}
        else:
            result[name] = {"router_id": str(transit.address.ip), "area": 0}
    return result


def commands(router, lan, transit, config):
    """What a student types on the router: the static route goes, OSPF takes its place."""
    area = config["area"]
    typed = [
        "configure terminal",
        f"router ospf {PROCESS}",
        f" router-id {config['router_id']}",
        f" passive-interface {lan.name}",
        f"interface {lan.name}",
        f" ip ospf {PROCESS} area {area}",
        f"interface {transit.name}",
        " ip ospf network point-to-point",
        " ip ospf hello-interval 1",
        " ip ospf dead-interval 4",
        f" ip ospf {PROCESS} area {area}",
    ]
    for route in router.stack.statics:
        network = route.network
        typed.append(f"no ip route {network.network_address} {network.netmask} {route.next_hop}")
    return [*typed, "end"]


def session(project, name):
    """A privileged EXEC console on a V2 router, without paging."""
    shell = IosSession(project.systems[name], quiet=True)
    shell.mode = "enable"
    shell.length = 0
    return shell


def show(project, name, line):
    """What the V2 router prints for a show command, as its console would."""
    shell = session(project, name)
    try:
        return shell.execute(line).text
    finally:
        shell.close()


def configure(project, ports, plan=None):
    """Turn the static WAN of V2 into OSPF. Returns the plan used, by router name."""
    a, b, x, y = ports
    plan = plan_for(ports, plan)
    for lan, transit in ((a, x), (b, y)):
        router = lan.port.device
        shell = session(project, router.name)
        try:
            for line in commands(router, lan, transit, plan[router.name]):
                reply = shell.execute(line)
                if reply.failed:
                    raise ValueError(f"{router.name} · V2 refuse « {line.strip()} » : {reply.text.strip()}")
        finally:
            shell.close()
    return plan


def learned(router, network):
    return [route for route in router.stack.table.exact(network) if route.source == routing.OSPF]


def converge(project, ports, plan):
    """Run V2 until each router has its OSPF route to the other LAN. Returns what the report keeps."""
    a, b, x, y = ports
    pairs = [(a, b, y), (b, a, x)]
    start = project.lab.clock.now
    began = time.monotonic()
    for _ in range(LIMIT):
        if all(learned(lan.port.device, remote.address.network) for lan, remote, _ in pairs):
            break
        project.lab.run(1)
    else:
        raise RuntimeError("V2 · OSPF n’a pas convergé : aucune route O vers le LAN distant.")
    seconds = (project.lab.clock.now - start) / 1_000_000
    if seconds < SETTLE:
        project.lab.run(SETTLE - int(seconds))
    routers = {}
    for lan, remote, peer in pairs:
        router = lan.port.device
        route = learned(router, remote.address.network)[0]
        routers[router.name] = {
            **plan[router.name],
            "prefix": str(route.network),
            "via": str(route.next_hop),
            "interface": route.interface,
            "metric": route.metric,
            "neighbor": str(peer.port.device.ospf.router_ids()[PROCESS]),
            "show": {line: show(project, router.name, line) for line in SHOWN},
        }
    return {
        "routing": "ospf",
        "seconds": round(seconds, 1),
        "wall_ms": round((time.monotonic() - began) * 1000),
        "routers": routers,
    }


def agrees(v2, linux):
    """Whether V2 and FRRouting learned the same prefix through the same next hop."""
    return all(
        name in linux
        and linux[name]["prefix"] == route["prefix"]
        and linux[name]["via"] == route["via"]
        for name, route in v2["routers"].items()
    )


class Console:
    """Read-only show commands on the V2 routers of the last OSPF measurement.

    V2's clock follows the wall clock between two commands, so timers and uptimes move
    as on a router left running. Configuration stays in the V1 draft of the Studio."""

    def __init__(self, project, routers):
        self.project = project
        self.routers = set(routers)
        self.lock = threading.Lock()
        self.since = time.monotonic()

    def show(self, name, line):
        if name not in self.routers:
            raise ValueError("Routeur absent de la simulation V2.")
        if not isinstance(line, str) or len(line) > 512 or not line.isprintable():
            raise ValueError("Une ligne de 512 caractères maximum est attendue.")
        words = line.split()
        if not words or len(words[0]) < 2 or not "show".startswith(words[0].lower()):
            raise ValueError("Seules les commandes show sont lues dans V2.")
        with self.lock:
            now = time.monotonic()
            self.project.lab.run(min(now - self.since, MAX_IDLE))
            self.since = now
            return show(self.project, name, line)
