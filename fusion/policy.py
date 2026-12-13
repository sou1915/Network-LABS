"""Compile V1's inbound ACL for the selected V2 flow, then verify the guest's readback."""

from network_labs.appliances import acl, guest_firewall


def model(source, destination, action, ingress="eth0"):
    packet = {
        "source": str(source),
        "destination": str(destination),
        "protocol": "icmp",
    }
    entry = dict(packet, action=action)
    node = {
        "role": "router",
        "interfaces": {ingress: {}},
        "acl_ports": {ingress: "LAB"},
        "acls": {"LAB": [entry, {"action": "permit", "protocol": "ip"}]},
    }
    acl.validate_lists(node)
    return node, acl.evaluate(node, ingress, packet)


def compile_policy(source, destination, action, ingress="eth0"):
    node, decision = model(source, destination, action, ingress)
    chain = guest_firewall.expected(acl.policy(node))
    lines = [
        "*filter",
        ":INPUT ACCEPT [0:0]",
        ":OUTPUT ACCEPT [0:0]",
        ":FORWARD " + chain["default"].upper() + " [0:0]",
    ]
    flags = {"in": "-i", "protocol": "-p", "source": "-s", "destination": "-d"}
    for rule in chain["rules"]:
        args = ["-A", "FORWARD"]
        if "state" in rule:
            args += ["-m", "conntrack", "--ctstate", ",".join(sorted(rule["state"]))]
        for key, flag in flags.items():
            if key in rule:
                args += [flag, rule[key]]
        lines.append(" ".join([*args, "-j", rule["action"].upper()]))
    return decision, chain, "\n".join([*lines, "COMMIT"])


def verify(chain, lines):
    actual = guest_firewall.parse("\n".join(lines))
    if actual != chain:
        raise RuntimeError(f"Unexpected Linux policy: {actual!r} (wanted {chain!r})")
