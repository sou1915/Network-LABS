"""How IOS turns a name into an address: its host table (`ip host`) first, then the names DNS
gave it before, then a question to each name server in turn, or to everyone on its links
(255.255.255.255) when it knows none.

While it asks, IOS shows `Translating "NAME"...domain server (SERVER)`, each server it tries
in brackets, and ` [OK]` once one answers.
"""

from __future__ import annotations

from dataclasses import dataclass
from ipaddress import IPv4Address
from typing import Callable

from ...devices.resolver import BROADCAST, Lookup
from ...engine.scheduler import SECOND
from ...net.dns import A, NAME_ERROR, NO_ERROR, can_ask
from .text import lab_line

TIMEOUT = 3 * SECOND  # ip domain timeout, each try (not verified: docs/FIDELITY.md)
TRIES = 3  # the first try, then ip domain retry 2 (not verified)
ABORTED = ' % Name lookup aborted'  # after the escape sequence


@dataclass
class Learnt:
    """A name DNS answered: IOS keeps it for the time the answer allows."""

    name: str
    addresses: list
    learnt: int  # lab time
    expires: int


def known(system, name: str) -> list[IPv4Address] | None:
    """The addresses IOS has for NAME without asking: `ip host`, then what DNS said before."""
    low = name.lower()
    for host, addresses in system.settings.hosts.items():
        if host.lower() == low:
            return list(addresses)
    for key in (low, qualified(system.settings, name).lower()):
        entry = system.learnt.get(key)
        if entry is not None and entry.expires > system.device.clock.now:
            return list(entry.addresses)
    return None


def qualified(settings, name: str) -> str:
    """The name asked: a name with no dot gets the default domain (ip domain name)."""
    if '.' in name or settings.domain_name is None:
        return name
    return f'{name}.{settings.domain_name}'


def forget_expired(system) -> None:
    now = system.device.clock.now
    for key in [key for key, entry in system.learnt.items() if entry.expires <= now]:
        del system.learnt[key]


def translate(session, name: str, job, done: Callable, lead: str = '') -> None:
    """Ask the name servers for NAME, writing what IOS shows to JOB; `done(address)` with the
    first address, or `done(None)` when no server gave one. LEAD comes before `Translating`.
    A name DNS cannot carry ends JOB with the lab's line."""
    system = session.system
    settings = system.settings
    servers = list(settings.name_servers) or [BROADCAST]
    wanted = qualified(settings, name)
    if not can_ask(wanted):
        job.finish(lab_line('dns_name', name=wanted))
        return
    job.write(f'{lead}Translating "{name}"...domain server')
    current = []

    def ask(index: int) -> None:
        if index == len(servers):
            done(None)
            return
        job.write(f' ({servers[index]})')
        lookup = Lookup(system.device.stack, servers[index], wanted, A,
                        timeouts=(TIMEOUT,) * TRIES,
                        on_done=lambda result: answered(index, result))
        current[:] = [lookup]
        lookup.start()

    def answered(index: int, result) -> None:
        message = result.message
        if result.outcome != 'answer' or message.rcode not in (NO_ERROR, NAME_ERROR):
            ask(index + 1)  # no answer, or the server could not: the next one
            return
        addresses = [record.data for record in message.answers
                     if record.type == A and isinstance(record.data, IPv4Address)]
        if message.rcode == NAME_ERROR or not addresses:
            done(None)
            return
        ttl = min(record.ttl for record in message.answers if record.type == A)
        now = system.device.clock.now
        system.learnt[wanted.lower()] = Learnt(wanted, addresses, now, now + ttl * SECOND)
        job.write(' [OK]')
        done(addresses[0])

    def stop() -> None:
        for lookup in current:
            lookup.abort()
        job.finish(ABORTED)
    job.stop = stop
    ask(0)
