"""Project LAN IPv4 settings from the selected topology draft into a fresh lab."""

import json
from copy import deepcopy
from ipaddress import IPv4Address, IPv4Interface, IPv4Network

from netlabs.project import from_dict

from network_labs.appliances.web_observations import revision

from .runner import SAMPLE, WAN, topology

LABS = {"lan", "wan", "firewall"}


def _interface(device, port):
    name = device["name"]
    text = device["interfaces"].get(port)
    if (
        not text
        or port in device.get("shutdown", [])
        or port in device.get("dhcp_clients", [])
    ):
        raise ValueError(f"{name} · {port} doit être actif avec une adresse IPv4 fixe.")
    addr = IPv4Interface(text)
    if (
        addr.ip in (addr.network.network_address, addr.network.broadcast_address)
        or addr.ip.is_multicast
        or addr.ip.is_unspecified
        or addr.ip.is_loopback
        or addr.ip.is_reserved
    ):
        raise ValueError(f"{name} · Adresse d’hôte invalide sur {port}.")
    return addr


def _nodes(spec):
    return {n["name"]: n for n in spec["nodes"]}


def preview(desk):
    """Validate without committing. Infer a gateway only if the PC kept its old value."""
    with desk.lock:
        nodes = _nodes(desk.spec)
        prior = _nodes(desk.applied)
        wan = desk.lab != "lan"
        links = []
        networks = []
        for i in (1, 2):
            router = f"R{i}" if wan else "R1"
            port = "eth0" if wan else f"eth{i - 1}"
            pc = f"PC{i}"
            lan = _interface(nodes[router], port)
            host = _interface(nodes[pc], "eth0")
            if host.network != lan.network:
                raise ValueError(
                    f"{pc} et {router} doivent partager le même réseau et le même masque."
                )
            if host.ip == lan.ip:
                raise ValueError(
                    f"{pc} et {router} utilisent la même adresse {host.ip}."
                )
            if any(lan.network.overlaps(n) for n in networks):
                raise ValueError(
                    "Les deux LAN doivent être distincts et sans chevauchement."
                )
            networks.append(lan.network)
            if wan:
                transit = _interface(nodes[router], "eth1")
                if transit != _interface(prior[router], "eth1"):
                    raise ValueError(
                        f"{router} · Le transit de ce labo reste sur 10.0.0.0/30."
                    )
                if lan.network.overlaps(transit.network):
                    raise ValueError("Le LAN chevauche le transit WAN.")
            if desk.lab == "firewall" and (
                lan.network.prefixlen != 24
                or lan.network.network_address + 100 in (host.ip, lan.ip)
            ):
                raise ValueError(
                    "FW1 requiert un LAN /24 avec l’adresse .100 réservée aux services."
                )
            before = _interface(prior[router], port)
            old_gateway = nodes[pc].get("gateway")
            if old_gateway != str(lan.ip) and not (
                before.ip != lan.ip and old_gateway == str(before.ip)
            ):
                raise ValueError(f"{pc} · La passerelle doit être {lan.ip}.")
            links.append(
                {
                    "router": router,
                    "port": port,
                    "pc": pc,
                    "interface": "GigabitEthernet0/0"
                    if wan or i == 1
                    else "GigabitEthernet0/1",
                    "address": str(lan),
                    "host": str(host),
                    "gateway": str(lan.ip),
                    "previous": str(before),
                    "previous_host": str(_interface(prior[pc], "eth0")),
                    "previous_gateway": prior[pc].get("gateway"),
                }
            )
        return {
            "revision": revision(desk.spec),
            "links": links,
            "changed": any(
                row["address"] != row["previous"]
                or row["host"] != row["previous_host"]
                or row["gateway"] != row["previous_gateway"]
                for row in links
            ),
        }


def build(path, links):
    """Only emit canonical addresses. Never splice command text from a console."""
    if path not in (SAMPLE, WAN):
        raise ValueError("Ce labo ne prend pas en charge ce plan IPv4.")
    source = json.loads(path.read_text(encoding="utf-8"))
    devices = {n["name"]: n for n in source["devices"]}
    for local, remote in (links, links[::-1]):
        dev = devices[local["router"]]
        addr = IPv4Interface(local["address"])
        host = IPv4Interface(local["host"])
        devices[local["pc"]]["windows"].update(address=str(host), gateway=str(addr.ip))
        for section in ("running", "startup"):
            lines = dev["ios"][section]
            index = lines.index("interface " + local["interface"]) + 1
            if not lines[index].startswith(" ip address "):
                raise ValueError("Interface absente du modèle.")
            lines[index] = f" ip address {addr.ip} {addr.netmask}"
            if path == WAN:
                (route,) = [
                    i for i, line in enumerate(lines) if line.startswith("ip route ")
                ]
                network = IPv4Interface(remote["address"]).network
                peer = IPv4Address(lines[route].split()[-1])
                lines[route] = (
                    f"ip route {network.network_address} {network.netmask} {peer}"
                )
    project = from_dict(source)
    if project.refused:
        raise ValueError("Plan IPv4 refusé par la référence V2.")
    return project


def apply(desk, token, path):
    """Commit the reviewed addressing atomically, preserving unrelated V1 changes."""
    with desk.lock:
        if token != revision(desk.spec):
            raise ValueError(
                "Le brouillon a changé. Rouvrez le plan IPv4 avant de l’appliquer."
            )
        links = preview(desk)["links"]
        topology(build(path, links).to_dict())
        updated = desk.manifest()
        nodes = _nodes(updated)
        for local, remote in (links, links[::-1]):
            nodes[local["pc"]]["gateway"] = local["gateway"]
            if path == WAN:
                previous = IPv4Interface(remote["previous"]).network
                current = IPv4Interface(remote["address"]).network
                if previous != current:
                    routes = (nodes[local["router"]].get("guest_network") or {}).get(
                        "routes", []
                    )
                    peer = str(_interface(nodes[remote["router"]], "eth1").ip)
                    for route in routes:
                        if (
                            IPv4Network(route["network"]) == previous
                            and route["gateway"] == peer
                        ):
                            route["network"] = str(current)
        desk.commit_edit(updated)
        desk.applied = deepcopy(desk.spec)
        desk.plan = links
        return links
