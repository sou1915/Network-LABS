"""A tiny Campus endpoint. Read the sender and receiver counters independently."""

import re
from ipaddress import IPv4Address
from uuid import UUID

from .guest import Guest


def field(lines, prefix):
    matches = [x[len(prefix) :] for x in lines if x.startswith(prefix)]
    if len(matches) != 1:
        raise RuntimeError(f"Relevé Linux incomplet · {prefix} · {lines[-4:]}")
    return matches[0]


def ping_counts(lines):
    summary = next(
        (
            re.match(r"(\d+) packets transmitted, (\d+) packets received,", s)
            for s in lines
            if "packets transmitted" in s
        ),
        None,
    )
    if not summary:
        raise RuntimeError(f"Ping sans bilan · {lines[-3:]}")
    sent, replies = map(int, summary.groups())
    if (
        sent != 4
        or not 0 <= replies <= sent
        or field(lines, "EXIT ") != ("0" if replies else "1")
    ):
        raise RuntimeError(f"Ping incomplet · {lines[-3:]}")
    return sent, replies


class Endpoint(Guest):
    initrd = "pc.gz"
    memory_mib = 96

    def __init__(self, member, cancelled):
        self.host = member.port.device
        if self.host.kind != "pc" or self.host.name not in ("PC1", "PC2", "PC3"):
            raise ValueError("Campus requiert trois postes sur les ports d’accès.")
        super().__init__([member], cancelled)

    def configure(self):
        host = self.host
        gateway = IPv4Address(host.gateway)
        self.write(f"{host.name} {host.address} {gateway}")
        lines = self.read_until("READY")
        ip = field(lines, "inet ").split()[0]
        mac = field(lines, "MAC ")
        route = field(lines, "default via ")
        if (
            field(lines, "NAME ") != host.name
            or ip != str(host.address)
            or mac != str(self.ports[0].port.mac)
            or route.split()[:3] != [str(gateway), "dev", "eth0"]
        ):
            raise RuntimeError(f"{host.name} · Interface ou passerelle incorrecte.")
        self.readback = {
            "address": ip,
            "mac": mac,
            "gateway": route.split()[0],
            "boot_id": str(UUID(field(lines, "BOOT_ID "))),
            "memory_mib": self.memory_mib,
            "mem_total_kib": int(field(lines, "MemTotal:").split()[0]),
            "console": lines,
        }

    def received(self):
        self.write("received")
        return int(field(self.read_until("COUNT_END"), "IN_ECHOS "))

    def ping(self, peer, pump):
        before = peer.received()
        self.write("ping\n" + str(peer.host.address.ip))
        lines = self.read_until("PING_END", pump=pump)
        sent, replies = ping_counts(lines)
        after = peer.received()
        return {
            "sent": sent,
            "replies": replies,
            "delivered": after - before,
            "ping": lines,
            "in_echos": [before, after],
        }
