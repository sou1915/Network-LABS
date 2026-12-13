"""Materialize the three port assignments against the immutable Campus template."""

import json
import re
from ipaddress import IPv4Interface

from netlabs.project import from_dict

from network_labs.appliances import ios_store
from network_labs.appliances.web_observations import revision

from .runner import CAMPUS


def validate_access(rows):
    if not isinstance(rows, list) or len(rows) != 3:
        raise ValueError("Trois ports d’accès sont requis.")
    for n, entry in enumerate(rows, 1):
        if (
            not isinstance(entry, dict)
            or set(entry) != {"id", "name"}
            or type(entry["id"]) is not int
            or not 2 <= entry["id"] <= 1001
            or not isinstance(entry["name"], str)
            or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,30}", entry["name"])
        ):
            raise ValueError(f"Port {n} · VLAN ou nom invalide.")
    if len({r["id"] for r in rows}) != 3 or len({r["name"].lower() for r in rows}) != 3:
        raise ValueError("Les trois VLAN et leurs noms doivent être distincts.")
    return rows


def build(rows, pc_addresses=None):
    rows = validate_access(rows)
    data = json.loads(CAMPUS.read_text(encoding="utf-8"))
    devices = {entry["name"]: entry for entry in data["devices"]}
    for name, address in (pc_addresses or {}).items():
        devices[name]["windows"]["address"] = address
    switch, router = devices["SW1"], devices["R1"]
    switch["vlans"] = {"1": "default", **{str(r["id"]): r["name"] for r in rows}}
    # Rewrite only known template records, simultaneously so a VLAN swap is safe.
    for node, patterns in (
        (switch, (" switchport access vlan ",)),
        (router, ("interface GigabitEthernet0/0.", " encapsulation dot1Q ")),
    ):
        replacements = {
            prefix + str(i * 10): prefix + str(row["id"])
            for i, row in enumerate(rows, 1)
            for prefix in patterns
        }
        for section in ("running", "startup"):
            lines = node["ios"][section]
            if not all(lines.count(key) == 1 for key in replacements):
                raise ValueError("Le modèle Campus a changé.")
            node["ios"][section] = [replacements.get(line, line) for line in lines]
    allowed = ",".join(str(v) for v in sorted(r["id"] for r in rows))
    for section in ("running", "startup"):
        lines = switch["ios"][section]
        lines.insert(
            lines.index(" switchport mode trunk") + 1,
            " switchport trunk allowed vlan " + allowed,
        )
    data["notes"] = [
        "Campus · SW1 ↔ R1 · 802.1Q",
        *[f"PC{i} · VLAN {row['id']} · {row['name']}" for i, row in enumerate(rows, 1)],
    ]
    project = from_dict(data)
    if project.refused:
        raise ValueError("La référence V2 refuse le plan de VLAN.")
    return project


def label(sw, rows):
    for row in rows:
        ios_store.store(
            sw, "config-vlan", "name " + row["name"], block=f"vlan {row['id']}"
        )


def _node(spec, name):
    return next(n for n in spec["nodes"] if n["name"] == name)


def _rows(sw):
    rows = []
    for i in range(3):
        port = sw["switchports"][f"eth{i}"]
        if port["mode"] != "access" or f"eth{i}" in sw["shutdown"]:
            raise ValueError(f"SW1 · Fa0/{i + 1} doit être un port d’accès actif.")
        vid = port["vlan"]
        rows.append(
            {"id": vid, "name": ios_store.vlan_name(sw, vid) or f"VLAN{vid:04d}"}
        )
    return validate_access(rows)


def pc_addresses(spec):
    """Keep each host in its assigned /24 with its Campus gateway."""
    result = {}
    for i in (1, 2, 3):
        name = f"PC{i}"
        node = _node(spec, name)
        gateway = IPv4Interface(f"192.168.{i * 10}.1/24")
        if (
            not node["interfaces"]["eth0"]
            or "eth0" in node["shutdown"]
            or "eth0" in node["dhcp_clients"]
        ):
            raise ValueError(
                f"{name} · Une adresse IPv4 fixe et un port actif sont requis."
            )
        ip = IPv4Interface(node["interfaces"]["eth0"])
        if (
            ip.network != gateway.network
            or ip.ip
            in (gateway.ip, ip.network.network_address, ip.network.broadcast_address)
            or node.get("gateway") != str(gateway.ip)
        ):
            raise ValueError(
                f"{name} · Utilisez une adresse du réseau {gateway.network} et la passerelle {gateway.ip}."
            )
        result[name] = str(ip)
    return result


def preview(desk, access=None):
    """Check both editors and bind the review to the exact three-port proposal."""
    with desk.lock:
        sw = _node(desk.spec, "SW1")
        baseline = _node(desk.applied, "SW1")
        before = _rows(baseline)
        draft = _rows(sw)
        rows = draft if access is None else validate_access(access)
        if draft != before and rows != draft:
            raise ValueError(
                "SW1 a changé. Validez d’abord le plan VLAN de la topologie."
            )
        trunk = sw["switchports"]["eth3"]
        if (
            trunk["mode"] != "trunk"
            or trunk["native_vlan"] != 1
            or "eth3" in sw["shutdown"]
        ):
            raise ValueError(
                "SW1 · Le port Gi0/1 doit être un trunk actif avec VLAN natif 1."
            )
        tags = sorted(row["id"] for row in rows)
        if (
            trunk != baseline["switchports"]["eth3"]
            and sorted(trunk["allowed"]) != tags
        ):
            raise ValueError(
                "SW1 · Le trunk modifié doit autoriser uniquement les trois VLAN du plan."
            )
        router = _node(desk.spec, "R1")
        prior = _node(desk.applied, "R1")
        if (
            router["subinterfaces"] != prior["subinterfaces"]
            or "eth0" in router["shutdown"]
        ):
            raise ValueError(
                "R1 · Restaurez le trunk et ses sous-interfaces avant la synchronisation."
            )
        prev = pc_addresses(desk.applied)
        pcs = pc_addresses(desk.spec)
        return {
            "previous_pcs": prev,
            "pcs": pcs,
            "revision": revision([desk.spec, before, rows, prev]),
            "before": before,
            "rows": rows,
            "tags": tags,
            "changed": pcs != prev
            or rows != before
            or trunk != baseline["switchports"]["eth3"],
        }


def apply(desk, token, access=None):
    """Move access ports and router tags together, including cyclic VLAN swaps."""
    with desk.lock:
        plan = preview(desk, access)
        if plan["revision"] != token:
            raise ValueError("Le plan VLAN a changé. Rouvrez-le avant de valider.")
        rows = plan["rows"]
        build(rows, plan["pcs"])
        updated = desk.manifest()
        sw = _node(updated, "SW1")
        router = _node(updated, "R1")
        sw["vlans"] = sorted(set(sw["vlans"]).union(plan["tags"]))
        label(sw, rows)
        sw["switchports"]["eth3"]["allowed"] = plan["tags"]
        subs = router["subinterfaces"]
        moved = {}
        for i, (old, row) in enumerate(zip(plan["before"], rows, strict=True)):
            vid = row["id"]
            sw["switchports"][f"eth{i}"]["vlan"] = vid
            moved[f"eth0.{vid}"] = {**subs[f"eth0.{old['id']}"], "vlan": vid}
        router["subinterfaces"] = moved
        desk.commit_edit(updated)
        desk.applied = desk.manifest()
        desk.plan = rows
        return rows
