"""What is configured for OSPF: each `router ospf` process, and `ip ospf` on interfaces."""

from __future__ import annotations

from dataclasses import dataclass, field
from ipaddress import IPv4Address

DEFAULT_REFERENCE = 100  # auto-cost reference-bandwidth, in Mbit/s
DEFAULT_HELLO = 10  # seconds, on broadcast and point-to-point networks
DEFAULT_PRIORITY = 1
DEFAULT_EXTERNAL_METRIC = 1  # default-information originate
RETRANSMIT = 5  # seconds
TRANSMIT_DELAY = 1
MAX_PATHS = 4  # equal-cost paths installed for one network


@dataclass(frozen=True)
class Network:
    """`network ADDRESS WILDCARD area AREA`: the interfaces whose address matches."""

    address: IPv4Address
    wildcard: IPv4Address
    area: IPv4Address

    @classmethod
    def make(cls, address: IPv4Address, wildcard: IPv4Address, area: IPv4Address) -> Network:
        """As IOS keeps it: the address without the bits the wildcard frees."""
        kept = ~int(wildcard) & 0xFFFFFFFF
        return cls(IPv4Address(int(address) & kept), wildcard, area)

    def covers(self, ip: IPv4Address) -> bool:
        kept = ~int(self.wildcard) & 0xFFFFFFFF
        return int(ip) & kept == int(self.address)

    @property
    def free_bits(self) -> int:
        return bin(int(self.wildcard)).count('1')


@dataclass(frozen=True)
class DefaultRoute:
    """`default-information originate [always] [metric N] [metric-type 1|2]`."""

    always: bool = False
    metric: int | None = None  # None: not typed, the default 1
    metric_type: int | None = None  # None: not typed, type 2

    @property
    def cost(self) -> int:
        return DEFAULT_EXTERNAL_METRIC if self.metric is None else self.metric

    @property
    def e2(self) -> bool:
        return self.metric_type != 1


@dataclass
class ProcessConfig:
    """One `router ospf PID`."""

    pid: int
    router_id: IPv4Address | None = None
    networks: list[Network] = field(default_factory=list)  # in the order they were typed
    passive_default: bool = False
    passive: set[str] = field(default_factory=set)  # passive-interface NAME
    active: set[str] = field(default_factory=set)  # no passive-interface NAME, under default
    reference: int = DEFAULT_REFERENCE
    default_route: DefaultRoute | None = None
    log_changes: bool = True  # log-adjacency-changes, on by default
    log_detail: bool = False
    dotted: dict[IPv4Address, bool] = field(default_factory=dict)  # how each area was typed

    def is_passive(self, name: str) -> bool:
        if self.passive_default:
            return name not in self.active
        return name in self.passive

    def note_area(self, area: IPv4Address, dotted: bool) -> None:
        """An area is written as it was typed first: 0 or 0.0.0.0."""
        self.dotted.setdefault(area, dotted)

    def area_text(self, area: IPv4Address) -> str:
        return str(area) if self.dotted.get(area, False) else str(int(area))

    def network_for(self, ip: IPv4Address) -> Network | None:
        """The network statement that takes IP: the most specific one."""
        for network in self.sorted_networks():
            if network.covers(ip):
                return network
        return None

    def sorted_networks(self) -> list[Network]:
        return sorted(self.networks, key=lambda network: network.free_bits)


@dataclass
class InterfaceConfig:
    """`ip ospf ...` on one interface."""

    process: int | None = None  # ip ospf PID area AREA
    area: IPv4Address | None = None
    cost: int | None = None
    priority: int | None = None
    hello: int | None = None
    dead: int | None = None
    network: str | None = None  # 'point-to-point' or 'broadcast'
    mtu_ignore: bool = False

    @property
    def empty(self) -> bool:
        return self == InterfaceConfig()

    @property
    def hello_interval(self) -> int:
        return DEFAULT_HELLO if self.hello is None else self.hello

    @property
    def dead_interval(self) -> int:
        """Four hellos, unless it was set."""
        return 4 * self.hello_interval if self.dead is None else self.dead

    @property
    def router_priority(self) -> int:
        return DEFAULT_PRIORITY if self.priority is None else self.priority
