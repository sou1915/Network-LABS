"""DHCP messages (RFC 2131) as objects: BOOTP's header and the options the lab uses.

`size` counts the fixed header, the magic cookie, the options carried and the end option,
padded to the 300 bytes a BOOTP message has at least (RFC 1542, 2.1). A message that came from
outside the lab keeps the options the lab does not read (parameter request list, vendor
class...), their order and its length.
"""

from __future__ import annotations

from dataclasses import dataclass
from ipaddress import IPv4Address

from .mac import Mac

SERVER_PORT = 67
CLIENT_PORT = 68
BOOTREQUEST = 1
BOOTREPLY = 2
DISCOVER, OFFER, REQUEST, DECLINE, ACK, NAK, RELEASE, INFORM = range(1, 9)
NAMES = {DISCOVER: 'DHCPDISCOVER', OFFER: 'DHCPOFFER', REQUEST: 'DHCPREQUEST',
         DECLINE: 'DHCPDECLINE', ACK: 'DHCPACK', NAK: 'DHCPNAK', RELEASE: 'DHCPRELEASE',
         INFORM: 'DHCPINFORM'}
BROADCAST_FLAG = 0x8000
NO_ADDRESS = IPv4Address(0)
INFINITE = 0xFFFFFFFF  # option 51: a lease that never ends
HEADER = 236  # op to file (RFC 2131, figure 1)
COOKIE = 4
MINIMUM = 300


@dataclass(frozen=True)
class Dhcp:
    """One DHCP message. Each option is None (or empty) when the message does not carry it."""

    op: int
    kind: int  # option 53, the message type
    xid: int
    chaddr: Mac
    flags: int = 0
    ciaddr: IPv4Address = NO_ADDRESS
    yiaddr: IPv4Address = NO_ADDRESS
    siaddr: IPv4Address = NO_ADDRESS
    giaddr: IPv4Address = NO_ADDRESS
    client_id: bool = False  # option 61: hardware type 1 and chaddr, as Windows sends it
    hostname: str | None = None  # option 12
    requested: IPv4Address | None = None  # option 50
    server_id: IPv4Address | None = None  # option 54
    lease: int | None = None  # option 51, in seconds
    mask: IPv4Address | None = None  # option 1
    routers: tuple[IPv4Address, ...] = ()  # option 3
    dns: tuple[IPv4Address, ...] = ()  # option 6
    domain: str | None = None  # option 15
    secs: int = 0
    hops: int = 0
    boot: bytes = b''  # the sname and file fields (192 bytes), when not all zeros
    extra: tuple[tuple[int, bytes], ...] = ()  # options the lab does not read, as they came
    order: tuple[int, ...] = ()  # the options' codes as they came (0: a pad), end excluded
    length: int = 0  # its length when it came from outside: padding after the end option

    @property
    def name(self) -> str:
        return NAMES.get(self.kind, f'DHCP {self.kind}')

    @property
    def broadcast(self) -> bool:
        """The client asks for broadcast answers: it cannot take unicast before its address."""
        return bool(self.flags & BROADCAST_FLAG)

    @property
    def size(self) -> int:
        options = 3 + 1  # the message type, then the end option
        options += 9 if self.client_id else 0
        options += sum(6 for value in (self.requested, self.server_id, self.lease, self.mask)
                       if value is not None)
        options += sum(2 + 4 * len(addresses) for addresses in (self.routers, self.dns)
                       if addresses)
        options += sum(2 + len(text.encode()) for text in (self.hostname, self.domain) if text)
        options += sum(2 + len(value) for _, value in self.extra) + self.order.count(0)
        return max(self.length or MINIMUM, HEADER + COOKIE + options)


def client_id(mac: Mac) -> str:
    """Option 61 as IOS prints it: 01 (Ethernet) then the MAC address, in groups of four
    hexadecimal digits (0108.0027.69db.5b)."""
    digits = f'01{mac.value:012x}'
    return '.'.join(digits[start:start + 4] for start in range(0, len(digits), 4))
