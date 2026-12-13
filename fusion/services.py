"""Application checks between two network namespaces on the isolated WAN."""

import re
import struct
import time
from ipaddress import IPv4Address

# Each profile replaces both rules in the same nftables transaction.
PROFILES = {
    "open": ("accept", "accept"),
    "http": ("drop", "accept"),
    "dns": ("accept", "drop"),
    "both": ("drop", "drop"),
    "restore": ("accept", "accept"),
}
CHOICES = ("all", "http", "dns", "both")
SERVICES = {"http": (6, "tcp", 8080), "dns": (17, "udp", 53)}


MAX_RULES = 12


def validate_policy(document):
    """Only the two lab services and two verdicts can cross the guest boundary."""
    if not isinstance(document, dict) or set(document) != {"default", "rules"}:
        raise ValueError("La politique doit contenir default et rules.")
    rules = document["rules"]
    if not isinstance(rules, list) or len(rules) > MAX_RULES:
        raise ValueError(f"Liste attendue, {MAX_RULES} règles maximum.")
    if document["default"] not in ("accept", "drop"):
        raise ValueError("Décision par défaut invalide.")
    for number, rule in enumerate(rules, 1):
        if (
            not isinstance(rule, dict)
            or set(rule) != {"service", "action", "enabled"}
            or rule["service"] not in ("http", "dns", "both")
            or rule["action"] not in ("accept", "drop")
            or type(rule["enabled"]) is not bool
        ):
            raise ValueError(f"Règle {number} invalide.")
    return document


def plan(profile, document=None):
    """Each enabled rule expands in place. Row zero is the fallback."""
    if profile != "custom":
        return [
            (name, verdict, 0)
            for name, verdict in zip(SERVICES, PROFILES[profile], strict=True)
        ]
    validate_policy(document)
    entries = []
    for index, rule in enumerate(document["rules"], 1):
        if rule["enabled"]:
            for name in SERVICES:
                if rule["service"] in (name, "both"):
                    entries.append((name, rule["action"], index))
    entries.extend((name, document["default"], 0) for name in SERVICES)
    return entries


def read_chain(lines, source, target, entries, ingress="eth0"):
    """Check every rule, including rules masked by an earlier terminal verdict."""
    if (
        lines[:3]
        != [
            "table bridge fusion {",
            "chain services {",
            "type filter hook forward priority -100; policy accept;",
        ]
        or len(lines) != 5 + len(entries)
        or lines[-2:] != ["}", "}"]
    ):
        raise RuntimeError(f"Chaîne nftables inattendue · {lines}")
    effective = {}
    evidence = []
    for (name, verdict, index), line in zip(entries, lines[3:-2], strict=True):
        _, proto, port = SERVICES[name]
        prefix = f'iifname "{ingress}" ip saddr {source} ip daddr {target} {proto} dport {port} counter packets '
        match = re.fullmatch(re.escape(prefix) + r"(\d+) bytes (\d+) " + verdict, line)
        if not match:
            raise RuntimeError(f"Règle nftables inattendue · {line}")
        counter = {
            "verdict": verdict,
            "packets": int(match[1]),
            "bytes": int(match[2]),
            "rule": line,
            "index": index,
        }
        masked = name in effective
        if masked and (counter["packets"] or counter["bytes"]):
            raise RuntimeError("Une règle masquée a reçu du trafic.")
        effective.setdefault(name, counter)
        evidence.append({**counter, "service": name, "masked": masked})
    return effective, evidence


def policy(lines, source, target, profile):
    return read_chain(lines, source, target, plan(profile))[0]


def crossings(frames, start, forwarded, source, target, ingress="eth0"):
    """Index actual frames on both sides of the bridge. Each index is a PCAP number."""
    result = {
        key: {"incoming": [], "outgoing": [], "responses": []} for key in SERVICES
    }
    egress = "eth1" if ingress == "eth0" else "eth0"
    a, b = IPv4Address(source).packed, IPv4Address(target).packed
    for number, (_, raw) in enumerate(frames[start:], start + 1):
        if len(raw) < 42 or raw[12:14] != b"\x08\x00" or raw[14] != 0x45:
            continue
        src, dst = raw[26:30], raw[30:34]
        sport, dport = struct.unpack_from("!HH", raw, 34)
        for name, (proto, _, port) in SERVICES.items():
            if raw[23] != proto:
                continue
            if (src, dst, dport) == (a, b, port):
                if number in forwarded and forwarded[number] != egress:
                    raise RuntimeError("Sortie FW1 inattendue")
                result[name]["outgoing" if number in forwarded else "incoming"].append(
                    number
                )
            elif (src, dst, sport) == (b, a, port) and forwarded.get(number) == ingress:
                result[name]["responses"].append(number)
    return result


def evaluate(name, target, lines, counter, observed, frames):
    """A timeout alone cannot establish that a firewall rule blocked a service."""
    text = next((s for s in lines if s.startswith(name.upper() + " ")), "")
    success = text == ("HTTP 0 FUSION-HTTP-OK" if name == "http" else f"DNS 0 {target}")
    timed_out = (
        text == "HTTP 28"
        if name == "http"
        else text.startswith("DNS 9 ") and "timed out" in text
    )
    inbound = observed["incoming"]
    outbound = observed["outgoing"]
    evidence = (
        bool(inbound) and counter["packets"] == len(inbound) and counter["bytes"] > 0
    )
    if counter["verdict"] == "accept":
        evidence = (
            evidence
            and success
            and bool(observed["responses"])
            and len(inbound) == len(outbound)
            and all(
                i < o and frames[i - 1][1] == frames[o - 1][1]
                for i, o in zip(inbound, outbound)
            )
        )
    else:
        evidence = evidence and timed_out and not outbound and not observed["responses"]
    return {**counter, **observed, "received": success, "output": text, "ok": evidence}


def exercise(pair, choice, document=None):
    if choice not in CHOICES:
        raise ValueError("Profil de services inconnu.")
    if document is not None:
        validate_policy(document)
        choice = "custom"
    pair.notify("Préparation du client et du serveur dans deux espaces réseau Linux")
    addresses = []
    for vm, role in zip(pair.routers, ("client", "server"), strict=True):
        network = vm.ports[0].address.network
        if network.prefixlen != 24:
            raise ValueError("Le labo de services nécessite deux LAN /24.")
        addr = str(network.network_address + 100)
        addresses.append(addr)
        # Both sites host the two lab services in a persistent session so the
        # client and server can exchange roles without replacing a namespace.
        if pair.persistent:
            role = "server"
        if pair.endpoints_ready:
            vm.write("endpoint-status")
        else:
            vm.write(f"endpoint\n{role} {addr}")
        lines = vm.read_until("ENDPOINT", pump=pair.pump)
        if not any(f"inet {addr} peer " in line for line in lines):
            raise RuntimeError(f"Adresse du service absente · {lines}")
    pair.endpoints_ready = True
    ingress = pair.ingress
    op = "services" if ingress == "eth0" else "services-reverse"
    source, target = addresses
    rows = []
    stages = list(PROFILES) if choice == "all" else ["open", choice, "restore"]
    for profile in stages:
        pair.notify(
            "FW1 · HTTP et DNS · "
            + {
                "custom": "politique personnalisée",
                "open": "référence",
                "http": "bloquer HTTP",
                "dns": "bloquer DNS",
                "both": "bloquer les deux",
                "restore": "rétablir",
            }[profile]
        )
        entries = plan(profile, document)
        fw = pair.firewall
        body = "\n".join(f"{name} {verdict}" for name, verdict, _ in entries)
        fw.write(f"{op}\n{source} {target}\n{body}\ncommit")
        before, _ = read_chain(
            fw.read_until("SERVICES", pump=pair.pump), source, target, entries, ingress
        )
        if any(item["packets"] or item["bytes"] for item in before.values()):
            raise RuntimeError("Compteurs nftables non remis à zéro.")
        start = len(pair.frames)
        pair.edge.write(f"request\n{target}")
        response = pair.edge.read_until("REQUEST", seconds=20, pump=pair.pump)
        # Allow the final TCP close to cross the private relay before reading counts.
        until = time.monotonic() + 0.25
        while time.monotonic() < until:
            pair.pump(0.01)
        fw.write("stats")
        counters, chain = read_chain(
            fw.read_until("STATS", pump=pair.pump), source, target, entries, ingress
        )
        observations = crossings(
            pair.frames, start, fw.forwarded, source, target, ingress
        )
        checks = {
            name: evaluate(
                name, target, response, counters[name], observations[name], pair.frames
            )
            for name in SERVICES
        }
        routes = pair.status()
        rows.append(
            {
                "profile": profile,
                **({"chain": chain} if profile == "custom" else {}),
                "frame_range": [start, len(pair.frames)],
                "routes": routes,
                **checks,
                "ok": len(routes) == 2
                and all(check["ok"] for check in checks.values()),
            }
        )
    return {
        "ingress": ingress,
        "client": source,
        "server": target,
        "choice": choice,
        **({"policy": document} if document is not None else {}),
        "stages": rows,
        "ok": all(row["ok"] for row in rows),
    }
