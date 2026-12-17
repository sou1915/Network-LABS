"""The name commands of IOS: the default domain, the name servers, the host table, and
`show hosts`, laid out as IOSv 15.6 prints it."""

from __future__ import annotations

from ...cli.reply import fail
from ...engine.scheduler import SECOND
from . import dns_lookup as dns
from .dns_trees import NAME_SERVERS
from .handlers import command
from .text import lab_line

CODES = '\n'.join([
    'Codes: UN - unknown, EX - expired, OK - OK, ?? - revalidate',
    '       temp - temporary, perm - permanent',
    '       NA - Not Applicable None - Not defined',
])
TABLE = 'Host                      Port  Flags      Age Type   Address(es)'
HOUR = 3600 * SECOND  # `show hosts` counts a name's age in hours


@command
def ip_domain_name(session, parsed):
    session.settings.domain_name = parsed.args['name']


@command
def no_ip_domain_name(session, parsed):
    session.settings.domain_name = None


@command
def ip_name_server(session, parsed):
    servers = session.settings.name_servers
    added = [server for server in dict.fromkeys(parsed.values) if server not in servers]
    if len(servers) + len(added) > NAME_SERVERS:
        return fail(lab_line('name_servers', most=NAME_SERVERS))
    servers += added


@command
def no_ip_name_server(session, parsed):
    """Without an address, every name server goes (not verified)."""
    settings = session.settings
    if not parsed.values:
        settings.name_servers = []
        return
    settings.name_servers = [s for s in settings.name_servers if s not in parsed.values]


@command
def ip_host(session, parsed):
    name, addresses = parsed.args['name'], parsed.values[1:]
    _forget(session.settings.hosts, name)
    session.settings.hosts[name] = list(dict.fromkeys(addresses))


@command
def ip_host_additional(session, parsed):
    """`ip host NAME additional ADDRESS...`: the addresses go after those the name has."""
    hosts, name = session.settings.hosts, parsed.args['name']
    old = _forget(hosts, name)
    hosts[name] = list(dict.fromkeys(old + parsed.values[1:]))


@command
def no_ip_host(session, parsed):
    _forget(session.settings.hosts, parsed.args['name'])


def _forget(hosts: dict, name: str) -> list:
    """Take NAME out of the host table, whatever its case; returns its addresses."""
    for host in [host for host in hosts if host.lower() == name.lower()]:
        return hosts.pop(host)
    return []


@command
def show_hosts(session, parsed):
    system = session.system
    if system.xe:  # IOS XE prints its own table, not known here
        return fail(lab_line('not_simulated', command='show hosts', kind=system.device.kind))
    settings = system.settings
    domain = settings.domain_name or 'not set'
    lines = [f'Default domain is {domain}']
    if settings.domain_lookup:
        servers = ', '.join(map(str, settings.name_servers)) or '255.255.255.255'
        lines += ['Name/address lookup uses domain service', f'Name servers are {servers}']
    else:
        lines.append('Name/address lookup uses static mappings')
    lines += ['', CODES, '', TABLE]
    for name, addresses in settings.hosts.items():
        lines += _row(name, '(perm, OK)', 0, addresses)
    dns.forget_expired(system)
    now = system.device.clock.now
    for entry in system.learnt.values():
        lines += _row(entry.name, '(temp, OK)', (now - entry.learnt) // HOUR, entry.addresses)
    return '\n'.join(lines)


def _row(name: str, flags: str, age: int, addresses) -> list[str]:
    """One name, then each further address under the first."""
    first, *others = [str(address) for address in addresses]
    lines = [f'{name:<25} None  {flags}  {age:<3} IP    {first}']
    return lines + [' ' * 54 + address for address in others]
