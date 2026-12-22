"""How Ubuntu finds the address of a name, and the name of an address, for ping and tracepath.

glibc reads /etc/hosts first ("hosts: files dns" in /etc/nsswitch.conf: libnss-resolve is not
installed), then asks systemd-resolved through its stub, 127.0.0.53. resolved answers itself
for "_gateway" (the default gateway's address, and back) and for the name of the server's
own addresses (its hostname, read on a capture), and asks the card's DNS server
(from DHCP or netplan) the rest; a name with no dot gets the domain DHCP gave. With no DNS
server it fails at once: "Temporary failure in name resolution"; a name the server does not
know: "Name or service not known" (tests/fixtures/linux_ubuntu.json). How long resolved waits
for a server that does not answer is not verified yet (docs/FIDELITY.md).
"""

from __future__ import annotations

from ipaddress import IPv4Address
from typing import Callable

from ...devices.resolver import Lookup, answer_of
from ...engine.scheduler import SECOND
from ...net.dns import NAME_ERROR, NO_ERROR, PTR, A, can_ask, reverse_name

LOCALHOST = IPv4Address('127.0.0.1')  # /etc/hosts: 127.0.0.1 localhost
GATEWAY = '_gateway'
TIMEOUTS = (5 * SECOND, 5 * SECOND)  # glibc's two tries of 5 s to the stub (resolv.conf)


def gateways(device) -> list[IPv4Address]:
    """The gateways of the default routes, as `ip route` lists them."""
    return [route.gateway for route in device.table()
            if route.network.prefixlen == 0 and route.gateway is not None]


def servers(device) -> list[IPv4Address]:
    """The card's DNS servers: from the DHCP lease, or from netplan."""
    if device.netplan.dhcp:
        lease = device.dhcp.lease
        return list(lease.dns) if lease is not None else []
    return list(device.netplan.dns)


def _domain(device) -> str | None:
    lease = device.dhcp.lease if device.netplan.dhcp else None
    return lease.domain if lease is not None else None


def local(device, name: str) -> str | None:
    """Why the lab cannot look NAME up ('names_local', 'resolve_single',
    'dns_name'), or None."""
    low = name.lower().rstrip('.')
    if low == device.hostname.lower():
        return 'names_local'
    if '.' not in low and low not in ('localhost', GATEWAY) and not _domain(device):
        return 'resolve_single'
    if low == GATEWAY and not gateways(device):
        return 'resolve_single'
    return None if can_ask(_asked(device, low)) else 'dns_name'


def _asked(device, low: str) -> str:
    """The name resolved asks: a name with no dot gets the domain DHCP gave."""
    return low if '.' in low else f'{low}.{_domain(device)}'


def address_of(device, name: str, done: Callable) -> Lookup | None:
    """Find NAME: `done(canonical name, address, None)`, or `done(None, None, error)` with the
    key of glibc's error ('nxdomain', 'again', 'no_address'). Returns the lookup under way,
    or None when it ended at once. `local(name)` must have allowed NAME."""
    low = name.lower().rstrip('.')
    if low == 'localhost':
        done(name, LOCALHOST, None)
        return None
    if low == GATEWAY:
        done(name, gateways(device)[0], None)
        return None
    asked = _asked(device, low)
    known = servers(device)
    if not known:
        done(None, None, 'again')
        return None

    def answered(result) -> None:
        message = result.message
        if result.outcome != 'answer' or message.rcode not in (NO_ERROR, NAME_ERROR):
            done(None, None, 'again')
        elif message.rcode == NAME_ERROR:
            done(None, None, 'nxdomain')
        else:
            canonical, addresses, _, _ = answer_of(message, asked)
            if addresses:
                done(canonical, addresses[0], None)
            else:
                done(None, None, 'no_address')
    return Lookup(device.stack, known[0], asked, A, TIMEOUTS, on_done=answered).start()


def name_of(device, address: IPv4Address, done: Callable) -> Lookup | None:
    """The name of ADDRESS: `done(name)`, `done(None)` when it has none (the address is
    shown), `done(False)` when the lookup failed (tracepath shows ???)."""
    if address in gateways(device):
        done(GATEWAY)
        return None
    if address == LOCALHOST:
        done('localhost')
        return None
    if any(each.interface.ip == address for each in device.addresses):
        done(device.hostname)
        return None
    known = servers(device)
    if not known:
        done(False)
        return None

    def answered(result) -> None:
        message = result.message
        if result.outcome != 'answer' or message.rcode not in (NO_ERROR, NAME_ERROR):
            done(False)
            return
        names = [record.data for record in message.answers if record.type == PTR]
        done(names[0].rstrip('.') if names else None)
    return Lookup(device.stack, known[0], reverse_name(address), PTR, TIMEOUTS,
                  on_done=answered).start()
