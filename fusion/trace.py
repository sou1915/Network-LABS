"""Read back each echo on the router boundary. Frame numbers use Wireshark's numbering."""

from netlabs.net.packets import Ipv4

from .wire import decode


def capture(frames, start, ports, forwarded=None):
    """Extract observed router crossings from the two directions of the private link."""
    macs = {port["mac"] for port in ports}
    trace = []
    arrivals = {}
    for number, (_, raw) in enumerate(frames[start:], start + 1):
        frame = decode(raw)
        if frame is None or not isinstance(frame.payload, Ipv4):
            continue
        ip = frame.payload
        direction = (
            "transit"
            if str(frame.src) in macs and str(frame.dst) in macs
            else "out"
            if str(frame.src) in macs
            else "in"
            if str(frame.dst) in macs
            else "unknown"
        )
        details = {}
        if forwarded is not None and direction == "transit":
            key = (ip.payload.seq, ip.payload.type)
            if number in forwarded:
                direction = "forward"
                before = arrivals.pop(key, None)
                details = {
                    "egress": forwarded[number],
                    "ingress_number": before,
                    "unchanged": bool(before and frames[before - 1][1] == raw),
                }
            else:
                arrivals[key] = number
        trace.append(
            {
                **details,
                "number": number,
                "direction": direction,
                "vlan": frame.vlan,
                "ttl": ip.ttl,
                "seq": ip.payload.seq,
                "echo": ip.payload.type,
                "source": str(ip.src),
                "destination": str(ip.dst),
                "mac_src": str(frame.src),
                "mac_dst": str(frame.dst),
            }
        )
    return trace


def simulated(events, routers, firewall=None):
    if isinstance(routers, str):
        routers = [routers]
    trace = []
    for event in events:
        if event["echo"] is None or not any(
            r in (event["sender"], event["receiver"]) for r in routers
        ):
            continue
        fields = {
            key: event[key]
            for key in (
                "vlan",
                "ttl",
                "seq",
                "echo",
                "source",
                "destination",
                "mac_src",
                "mac_dst",
            )
        }
        trace.append(
            dict(
                number=None,
                direction="forward"
                if firewall and event["sender"] == firewall
                else "transit"
                if event["sender"] in routers
                and event["receiver"] in (*routers, firewall)
                else "in"
                if event["receiver"] in routers
                else "out",
                **fields,
            )
        )
    return trace


def valid(trace, info, blocked):
    """Require all expected links up to the selected policy point or destination."""
    src, dst = info["src"], info["dst"]
    a, b = info["ports"][:2]
    expected = [("in", 8, a, src, dst)]
    if not blocked:
        expected.extend(
            [("out", 8, b, src, dst), ("in", 0, b, dst, src), ("out", 0, a, dst, src)]
        )
    if info.get("wan") and (not blocked or info.get("firewall")):
        x, y = info["ports"][2:]
        expected.insert(1, ("transit", 8, x, src, dst))
        if not blocked:
            expected.insert(4, ("transit", 0, y, dst, src))
            if info.get("firewall"):
                expected.insert(5, ("forward", 0, y, dst, src))
                expected.insert(2, ("forward", 8, x, src, dst))
    if len(trace) != 4 * len(expected):
        return False
    for seq in range(4):
        hops = [f for f in trace if f["seq"] == seq]
        if len(hops) != len(expected):
            return False
        for i, (direction, echo, port, source, destination) in enumerate(expected):
            hop = hops[i]
            if (
                hop["direction"],
                hop["echo"],
                hop["vlan"],
                hop["source"],
                hop["destination"],
            ) != (direction, echo, port["vlan"], source, destination):
                return False
            if (
                direction in ("transit", "forward")
                and hop["mac_dst"] != (y if echo == 8 else x)["mac"]
            ):
                return False
            if hop["mac_src" if direction != "in" else "mac_dst"] != port["mac"]:
                return False
            if direction == "forward":
                if hop["ttl"] != hops[i - 1]["ttl"]:
                    return False
                if hop["number"] is not None and (
                    hop.get("egress")
                    != info["firewall"]["links"][1 if echo == 8 else 0][-1]
                    or hop.get("ingress_number") != hops[i - 1]["number"]
                    or not hop.get("unchanged")
                ):
                    return False
            elif direction != "in" and hop["ttl"] != hops[i - 1]["ttl"] - 1:
                return False
    return True
