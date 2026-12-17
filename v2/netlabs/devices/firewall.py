"""What a FortiGate's firewall policies match: addresses, services, and the policy table.

A packet that starts a session is checked against the policies in their order in the table
(not by their numbers). The first enabled policy whose incoming and outgoing interfaces,
source and destination addresses and service all match decides: accept or deny. When no
policy matches, the packet is dropped: the implicit deny, policy 0.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from ipaddress import IPv4Address, IPv4Network

from ..net.packets import PROTO_ICMP, PROTO_TCP, PROTO_UDP, Icmp, Ipv4, Udp

ANY = 'any'  # an interface name that matches every interface
IMPLICIT_DENY = 0  # the policy number the implicit deny shows as


@dataclass
class Address:
    """config firewall address: a subnet (ipmask) or a range of addresses (iprange)."""

    name: str
    type: str = 'ipmask'
    subnet: IPv4Network = IPv4Network('0.0.0.0/0')
    start_ip: IPv4Address = IPv4Address(0)
    end_ip: IPv4Address = IPv4Address(0)
    comment: str = ''

    def holds(self, ip: IPv4Address) -> bool:
        if self.type == 'iprange':
            return self.start_ip <= ip <= self.end_ip
        return ip in self.subnet


@dataclass
class AddressGroup:
    """config firewall addrgrp: addresses and other groups."""

    name: str
    members: list[str] = field(default_factory=list)
    comment: str = ''


Ranges = list[tuple[int, int]]


@dataclass
class Service:
    """config firewall service custom: ports of TCP and UDP, an ICMP type, or an IP protocol."""

    name: str
    protocol: str = 'TCP/UDP/SCTP'  # or 'ICMP', 'IP'
    tcp: Ranges = field(default_factory=list)  # destination port ranges
    udp: Ranges = field(default_factory=list)
    icmptype: int | None = None  # None: every type
    icmpcode: int | None = None
    protocol_number: int = 0  # protocol IP: 0 is every protocol
    comment: str = ''

    def admits(self, packet: Ipv4) -> bool:
        body = packet.payload
        if self.protocol == 'IP':
            return self.protocol_number in (0, packet.proto)
        if self.protocol == 'ICMP':
            if packet.proto != PROTO_ICMP or not isinstance(body, Icmp):
                return False
            if self.icmptype is not None and body.type != self.icmptype:
                return False
            return self.icmpcode is None or body.code == self.icmpcode
        if packet.proto == PROTO_UDP and isinstance(body, Udp):
            return any(low <= body.dport <= high for low, high in self.udp)
        if packet.proto == PROTO_TCP:
            return False  # the lab carries no TCP yet
        return False


@dataclass
class ServiceGroup:
    """config firewall service group: services and other groups."""

    name: str
    members: list[str] = field(default_factory=list)
    comment: str = ''


@dataclass
class Policy:
    """One line of config firewall policy."""

    policyid: int
    name: str = ''
    srcintf: list[str] = field(default_factory=list)
    dstintf: list[str] = field(default_factory=list)
    srcaddr: list[str] = field(default_factory=list)
    dstaddr: list[str] = field(default_factory=list)
    service: list[str] = field(default_factory=list)
    schedule: str = ''
    action: str = 'deny'
    status: str = 'enable'
    nat: bool = False
    comments: str = ''
    hits: int = 0  # the sessions it accepted or denied


EVERY_PORT = [(1, 65535)]


def default_addresses() -> dict[str, Address]:
    """The addresses a FortiGate leaves the factory with that the lab keeps: all and none."""
    return {'all': Address('all'),
            'none': Address('none', subnet=IPv4Network('0.0.0.0/32'))}


def default_services() -> dict[str, Service]:
    """Some of the predefined services (see docs/FIDELITY.md)."""
    services = [
        Service('ALL', 'IP'),
        Service('ALL_TCP', tcp=list(EVERY_PORT)),
        Service('ALL_UDP', udp=list(EVERY_PORT)),
        Service('ALL_ICMP', 'ICMP'),
        Service('PING', 'ICMP', icmptype=8),
        Service('DNS', tcp=[(53, 53)], udp=[(53, 53)]),
        Service('HTTP', tcp=[(80, 80)]),
        Service('HTTPS', tcp=[(443, 443)]),
        Service('SSH', tcp=[(22, 22)]),
        Service('TRACEROUTE', udp=[(33434, 33535)]),
    ]
    return {service.name: service for service in services}


class Objects:
    """The firewall's tables: addresses, services, their groups, and the policies in order."""

    def __init__(self) -> None:
        self.addresses: dict[str, Address] = {}
        self.address_groups: dict[str, AddressGroup] = {}
        self.services: dict[str, Service] = {}
        self.service_groups: dict[str, ServiceGroup] = {}
        self.policies: list[Policy] = []
        self.reset()

    def reset(self) -> None:
        self.addresses = default_addresses()
        self.address_groups.clear()
        self.services = default_services()
        self.service_groups.clear()
        self.policies.clear()

    def policy(self, policyid: int) -> Policy | None:
        return next((p for p in self.policies if p.policyid == policyid), None)

    def address_named(self, name: str) -> bool:
        return name in self.addresses or name in self.address_groups

    def service_named(self, name: str) -> bool:
        return name in self.services or name in self.service_groups

    # ---- matching ----

    def holds(self, names: list[str], ip: IPv4Address, seen: frozenset = frozenset()) -> bool:
        """Whether one of the addresses or groups NAMES holds IP."""
        for name in names:
            address = self.addresses.get(name)
            if address is not None and address.holds(ip):
                return True
            group = self.address_groups.get(name)
            if group is not None and name not in seen and \
                    self.holds(group.members, ip, seen | {name}):
                return True
        return False

    def admits(self, names: list[str], packet: Ipv4, seen: frozenset = frozenset()) -> bool:
        """Whether one of the services or groups NAMES admits PACKET."""
        for name in names:
            service = self.services.get(name)
            if service is not None and service.admits(packet):
                return True
            group = self.service_groups.get(name)
            if group is not None and name not in seen and \
                    self.admits(group.members, packet, seen | {name}):
                return True
        return False

    def match(self, packet: Ipv4, inbound: str, outbound: str) -> Policy | None:
        """The first enabled policy that takes PACKET from INBOUND to OUTBOUND (None: the
        implicit deny)."""
        for policy in self.policies:
            if policy.status != 'enable':
                continue
            if not _interface(policy.srcintf, inbound) or not _interface(policy.dstintf, outbound):
                continue
            if not self.holds(policy.srcaddr, packet.src):
                continue
            if not self.holds(policy.dstaddr, packet.dst):
                continue
            if self.admits(policy.service, packet):
                return policy
        return None


def _interface(names: list[str], name: str) -> bool:
    return ANY in names or name in names
