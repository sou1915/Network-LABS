"""How each operating system's IPv4 stack behaves, where systems really differ."""

from __future__ import annotations

from dataclasses import dataclass, replace

from ..engine.scheduler import MILLISECOND, SECOND
from .tcp_profiles import FORTIOS_TCP, IOS_TCP, LINUX_TCP, WINDOWS_TCP, TcpProfile


@dataclass(frozen=True)
class Profile:
    """How one operating system's IPv4 stack behaves where systems differ."""

    ttl: int  # TTL of the packets it sends
    forwards: bool  # a router forwards; a PC or a Layer 2 switch does not
    queues_while_resolving: bool  # a PC holds packets until ARP answers; IOS drops them
    arp_tries: int  # ARP requests before giving up
    arp_interval: int  # microseconds between two requests for one address
    unreachable_interval: int  # at least this long between two ICMP unreachables (0: no limit)
    proxy_arp: bool  # answers ARP for addresses it routes out of another interface
    local_routes: bool  # installs a /32 route for each of its addresses
    reply_delay: int  # microseconds to answer an echo request
    forward_delay: int  # microseconds to forward a packet
    tcp: TcpProfile  # how its TCP behaves
    loopback: bool = False  # answers 127.0.0.0/8 itself, as Windows does


IOS_ROUTER = Profile(
    ttl=255, forwards=True, queues_while_resolving=False, arp_tries=1, arp_interval=2 * SECOND,
    unreachable_interval=500 * MILLISECOND, proxy_arp=True, local_routes=True,
    reply_delay=600, forward_delay=30, tcp=IOS_TCP,
)
IOS_SWITCH = replace(IOS_ROUTER, forwards=False, proxy_arp=False, local_routes=False)
WINDOWS = Profile(
    ttl=128, forwards=False, queues_while_resolving=True, arp_tries=3, arp_interval=SECOND,
    unreachable_interval=0, proxy_arp=False, local_routes=False, reply_delay=50,
    forward_delay=0, tcp=WINDOWS_TCP, loopback=True,
)
FORTIOS = Profile(  # see docs/FIDELITY.md: TTL 255 seen in Fortinet's own examples
    ttl=255, forwards=True, queues_while_resolving=True, arp_tries=3, arp_interval=SECOND,
    unreachable_interval=0, proxy_arp=False, local_routes=False, reply_delay=100,
    forward_delay=30, tcp=FORTIOS_TCP,
)
LINUX = Profile(  # Ubuntu 24.04's kernel defaults, read in /proc/sys (docs/FIDELITY.md)
    ttl=64, forwards=False, queues_while_resolving=True, arp_tries=3, arp_interval=SECOND,
    unreachable_interval=0, proxy_arp=False, local_routes=False, reply_delay=30,
    forward_delay=0, tcp=LINUX_TCP, loopback=True,
)
