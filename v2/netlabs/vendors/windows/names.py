"""How Windows finds the address of a name for ping and tracert: its DNS cache, then a
question (type A) to the first DNS server of the card.

With one server, Windows asks at 0, 1, 2, 4 and 8 seconds, the same question each time, and
gives up at 10 seconds (Microsoft's « DNS client resolution timeouts »). A name with no dot
gets the card's DNS suffix (from DHCP); without one, Windows would use LLMNR and NetBIOS,
which the lab does not simulate.
"""

from __future__ import annotations

from dataclasses import dataclass
from ipaddress import IPv4Address
from typing import Callable

from ...devices.resolver import Lookup
from ...engine.scheduler import SECOND
from ...net.dns import A, CNAME, NO_ERROR

TIMEOUTS = tuple(seconds * SECOND for seconds in (1, 1, 2, 4, 2))
LOCAL = ('localhost',)  # names Windows answers itself, with ::1 (IPv6: not simulated)


@dataclass
class Cached:
    canonical: str
    addresses: list
    expires: int  # lab time


def servers(device) -> list[IPv4Address]:
    """The card's DNS servers, from DHCP or typed in."""
    dhcp = device.dhcp
    if dhcp.enabled:
        return list(dhcp.lease.dns) if dhcp.lease is not None else []
    return [device.dns] if device.dns is not None else []


def suffix(device) -> str | None:
    """The connection's DNS suffix (DHCP option 15)."""
    dhcp = device.dhcp
    lease = dhcp.lease if dhcp.enabled else None
    return lease.domain if lease is not None else None


def asked_name(device, name: str) -> str | None:
    """The name Windows asks its DNS server: NAME, NAME.suffix for a name with no dot, or
    None when only LLMNR or NetBIOS could find it."""
    name = name.rstrip('.')
    if '.' in name:
        return name
    found = suffix(device)
    return f'{name}.{found}' if found else None


def answer_of(message, asked: str, kind: int = A) -> tuple[str, list, list[str], int]:
    """(canonical name, addresses of KIND, aliases, shortest TTL) of a response: the CNAME
    chain is followed from ASKED."""
    canonical, aliases = asked, []
    names = {record.name.lower(): record for record in message.answers
             if record.type == CNAME}
    while canonical.lower() in names and len(aliases) < 16:
        record = names[canonical.lower()]
        aliases.append(record.name)
        canonical = record.data
    records = [record for record in message.answers
               if record.type == kind and record.name.lower() == canonical.lower()]
    ttl = min((record.ttl for record in records), default=0)
    return canonical, [record.data for record in records], aliases, ttl


def resolve(session, name: str, done: Callable[[str | None, IPv4Address | None], None]):
    """Find NAME: `done(canonical name, address)`, or `done(None, None)` when Windows finds
    nothing. Returns the lookup under way (to stop it), or None when it ended at once."""
    system, device = session.system, session.device
    asked = asked_name(device, name)
    found = system.dns_cache.get(asked.lower()) if asked else None
    if found is not None and found.expires > device.clock.now:
        done(found.canonical, found.addresses[0])
        return None
    known = servers(device)
    if asked is None or not known:
        done(None, None)
        return None

    def answered(result) -> None:
        message = result.message
        if result.outcome != 'answer' or message.rcode != NO_ERROR:
            done(None, None)
            return
        canonical, addresses, _, ttl = answer_of(message, asked)
        if not addresses:
            done(None, None)
            return
        expires = device.clock.now + ttl * SECOND
        system.dns_cache[asked.lower()] = Cached(canonical, addresses, expires)
        done(canonical, addresses[0])
    return Lookup(device.stack, known[0], asked, A, TIMEOUTS, on_done=answered).start()
