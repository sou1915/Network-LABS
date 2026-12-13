"""Index the IPv4 routing advertisements in a Fusion point-to-point capture."""

from .wan import PROTOCOLS


def _matches_prefix(data, network):
    width = (network.prefixlen + 7) // 8
    return data.startswith(
        bytes([network.prefixlen]) + network.network_address.packed[:width]
    )


def _announces(protocol, data, network):
    """Read the IPv4 advertisement formats used by the lab's four FRR daemons."""
    if protocol == "rip":
        # UDP + RIP header, then 20-byte route entries. Metric 16 is unreachable.
        for offset in range(12, len(data) - 19, 20):
            entry = data[offset : offset + 20]
            if (
                entry[:2] == b"\x00\x02"
                and entry[4:12]
                == network.network_address.packed + network.netmask.packed
                and 1 <= int.from_bytes(entry[16:], "big") < 16
            ):
                return True
    elif protocol == "bgp":
        if len(data) < 23:
            return False
        # Skip withdrawn prefixes and attributes, then walk the UPDATE's NLRI.
        pos = 21 + int.from_bytes(data[19:21], "big")
        pos += 2 + int.from_bytes(data[pos : pos + 2], "big")
        while pos < len(data) and data[pos] <= 32:
            if _matches_prefix(data[pos:], network):
                return True
            pos += 1 + (data[pos] + 7) // 8
    elif protocol == "eigrp":
        pos = 20
        while pos + 4 <= len(data):
            size = int.from_bytes(data[pos + 2 : pos + 4], "big")
            if size < 4 or pos + size > len(data):
                return False
            if data[pos : pos + 2] == b"\x01\x02" and _matches_prefix(
                data[pos + 24 : pos + size], network
            ):
                return True
            pos += size
    elif protocol == "isis" and len(data) >= 27:
        # Level 2 LSP, extended IPv4 reachability (TLV 135).
        pos = data[1]
        while pos + 2 <= len(data):
            end = pos + 2 + data[pos + 1]
            if end > len(data):
                return False
            if data[pos] == 135:
                entry = pos + 2
                while entry + 5 <= end:
                    flags = data[entry + 4]
                    length = flags & 63
                    if length > 32:
                        return False
                    if _matches_prefix(
                        bytes([length]) + data[entry + 5 : end], network
                    ):
                        return True
                    entry += 5 + (length + 7) // 8
                    if flags & 64 and entry < end:
                        entry += 1 + data[entry]
            pos = end
    return False


def packet_types(raw, protocol):
    """Recognise complete control messages in a single untagged transit frame."""
    if protocol == "isis":
        if len(raw) >= 25 and raw[14:18] == b"\xfe\xfe\x03\x83":
            kind = {17: "Hello", 20: "LSP", 25: "CSNP", 27: "PSNP"}.get(raw[21] & 31)
            if kind:
                yield kind, raw[17:]
        return
    if len(raw) < 42 or raw[12:14] != b"\x08\x00" or raw[14] >> 4 != 4:
        return
    header = (raw[14] & 15) * 4
    length = int.from_bytes(raw[16:18], "big")
    if (
        header < 20
        or length < header + 8
        or len(raw) < 14 + length
        or int.from_bytes(raw[20:22], "big") & 0x3FFF
    ):
        return
    data = raw[14 + header : 14 + length]
    if protocol == "eigrp" and raw[23] == 88 and len(data) >= 20 and data[0] == 2:
        kind = {1: "Update", 3: "Query", 4: "Reply", 5: "Hello"}.get(data[1])
        if kind:
            yield ("Ack" if kind == "Hello" and any(data[12:16]) else kind), data
    if (
        protocol == "rip"
        and raw[23] == 17
        and data[2:4] == b"\x02\x08"
        and len(data) >= 32
        and data[9] == 2
    ) and data[8] in (1, 2):
        yield ("Request" if data[8] == 1 else "Response"), data
    if (
        protocol == "bgp"
        and raw[23] == 6
        and len(data) >= 20
        and b"\x00\xb3" in (data[:2], data[2:4])
    ):
        offset = (data[12] >> 4) * 4
        if offset < 20:
            return
        data = data[offset:]
        while len(data) >= 19 and data[:16] == b"\xff" * 16:
            size = int.from_bytes(data[16:18], "big")
            if not 19 <= size <= len(data):
                return
            yield (
                {
                    1: "OPEN",
                    2: "UPDATE",
                    3: "NOTIFICATION",
                    4: "KEEPALIVE",
                    5: "ROUTE-REFRESH",
                }.get(data[18], "Other"),
                data[:size],
            )
            data = data[size:]


def routing_packets(frames, protocol, ports):
    """Require an advertisement from each transit MAC, alongside the kernel proof."""
    macs = {
        str(i.port.mac).lower(): (str(i.address.ip), lan.address.network)
        for i, lan in zip(ports[2:], ports[:2])
    }
    expected = {"bgp": "UPDATE", "rip": "Response", "isis": "LSP", "eigrp": "Update"}[
        protocol
    ]
    messages = []
    seen = set()
    for number, (_, raw) in enumerate(frames, 1):
        origin = macs.get(raw[6:12].hex(":"))
        if not origin:
            continue
        source, lan = origin
        for kind, payload in packet_types(raw, protocol):
            messages.append({"number": number, "source": source, "type": kind})
            if kind == expected and _announces(protocol, payload, lan):
                messages[-1]["prefix"] = str(lan)
                seen.add(source)
    if len(seen) != 2:
        raise RuntimeError(
            f"{PROTOCOLS[protocol]} · préfixe LAN absent des messages {expected} dans un sens."
        )
    return messages
