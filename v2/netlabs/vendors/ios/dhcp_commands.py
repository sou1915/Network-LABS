"""The DHCP server of an IOS router: pools, excluded addresses, bindings and conflicts."""

from __future__ import annotations

from ipaddress import IPv4Address, IPv4Network

from ...cli.reply import fail
from ...devices.dhcp_server import DEFAULT_LEASE
from ...net.dhcp import client_id
from .handlers import command
from .text import lab_line

MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')
OVERLAP = '% Subnet overlaps with an existing subnet [{network}, {mask}] in this pool.'


# ---- global configuration ----

@command
def ip_dhcp_excluded_address(session, parsed):
    low, high = parsed.args['low'], parsed.args.get('high', parsed.args['low'])
    if high < low:
        return fail(lab_line('dhcp_range', low=low, high=high))
    session.device.dhcp.exclude(low, high)


@command
def no_ip_dhcp_excluded_address(session, parsed):
    low = parsed.args['low']
    session.device.dhcp.include(low, parsed.args.get('high', low))


@command
def ip_dhcp_pool(session, parsed):
    session.enter('dhcp', session.device.dhcp.pool(parsed.args['name']))


@command
def no_ip_dhcp_pool(session, parsed):
    session.device.dhcp.remove_pool(parsed.args['name'])


# ---- in a pool (dhcp-config) ----

@command
def network(session, parsed):
    pool, number = session.target, parsed.args['number']
    prefix = _prefix(number, parsed.args.get('mask'))
    if prefix is None:
        return fail(lab_line('dhcp_mask', mask=parsed.args.get('mask', number)))
    new = IPv4Network(f'{number}/{prefix}', strict=False)
    old = pool.network
    if old is not None and old != new and old.overlaps(new):
        return fail(OVERLAP.format(network=old.network_address, mask=old.netmask))
    session.device.dhcp.set_network(pool, new)


def _prefix(number: IPv4Address, mask: str | None) -> int | None:
    """The prefix length MASK gives (/24 or 255.255.255.0); without one, the class's."""
    if mask is None:
        first = int(number) >> 24
        return 8 if first < 128 else 16 if first < 192 else 24 if first < 224 else None
    if mask.startswith('/'):
        return int(mask[1:])
    try:
        return IPv4Network(f'0.0.0.0/{mask}').prefixlen
    except ValueError:
        return None  # not a mask: its ones are not all on the left


@command
def no_network(session, parsed):
    session.device.dhcp.set_network(session.target, None)


@command
def default_router(session, parsed):
    return _addresses(session, parsed, 'default-router')


@command
def dns_server(session, parsed):
    return _addresses(session, parsed, 'dns-server')


def _addresses(session, parsed, option: str):
    names = [value for value in parsed.values if not isinstance(value, IPv4Address)]
    if names:
        return fail(lab_line('dhcp_hostname', name=names[0]))
    session.target.options[option] = list(parsed.values)


@command
def no_default_router(session, parsed):
    session.target.options.pop('default-router', None)


@command
def no_dns_server(session, parsed):
    session.target.options.pop('dns-server', None)


@command
def domain_name(session, parsed):
    session.target.options['domain-name'] = parsed.args['name']


@command
def no_domain_name(session, parsed):
    session.target.options.pop('domain-name', None)


@command
def lease(session, parsed):
    if 'infinite' in parsed.keywords:
        session.target.lease = None
        return
    args = parsed.args
    session.target.lease = (args['days'], args.get('hours', 0), args.get('minutes', 0))


@command
def no_lease(session, parsed):
    session.target.lease = DEFAULT_LEASE


# ---- show and clear ----

@command
def show_ip_dhcp_binding(session, parsed):
    server = session.device.dhcp
    lines = ['Bindings from all pools not associated with VRF:',
             f'{"IP address":<20}{"Client-ID/":<24}{"Lease expiration":<24}Type',
             f'{"":<20}Hardware address/', f'{"":<20}User name']
    for ip in sorted(server.bindings):
        binding = server.bindings[ip]
        expires = 'Infinite' if binding.expires is None else date(session, binding.expires)
        lines.append(f'{str(ip):<20}{client_id(binding.mac):<24}{expires:<24}Automatic')
    return '\n'.join(lines)


@command
def show_ip_dhcp_conflict(session, parsed):
    lines = [f'{"IP address":<18}{"Detection method":<19}{"Detection time":<24}VRF']
    conflicts = session.device.dhcp.conflicts
    for ip in sorted(conflicts):
        lines.append(f'{str(ip):<18}{"Ping":<19}{date(session, conflicts[ip])}')
    return '\n'.join(lines)


@command
def show_ip_dhcp_pool(session, parsed):
    server = session.device.dhcp
    name = parsed.args.get('name')
    pools = list(server.pools.values()) if name is None else [server.pools.get(name)]
    lines = []
    for pool in pools:
        if pool is not None:
            lines += _pool(server, pool)
    return '\n'.join(lines)


def _pool(server, pool) -> list[str]:
    first, last = pool.first, pool.last
    total = 0 if first is None else int(last) - int(first) + 1
    leased = server.leased(pool)
    lines = ['', f'Pool {pool.name} :',
             ' Utilization mark (high/low)    : 100 / 0',
             ' Subnet size (first/next)       : 0 / 0',
             f' Total addresses                : {total}',
             f' Leased addresses               : {leased}',
             ' Pending event                  : none',
             f' {0 if first is None else 1} subnet is currently in the pool :',
             f' {"Current index":<21}{"IP address range":<36}Leased addresses']
    if first is not None:
        lines.append(f' {str(pool.current):<21}{str(first):<17}- {str(last):<18}{leased}')
    return lines


@command
def clear_ip_dhcp_binding(session, parsed):
    server = session.device.dhcp
    for ip in list(server.bindings) if '*' in parsed.keywords else [parsed.args['ip']]:
        server.unbind(ip)


@command
def clear_ip_dhcp_conflict(session, parsed):
    conflicts = session.device.dhcp.conflicts
    if '*' in parsed.keywords:
        conflicts.clear()
    else:
        conflicts.pop(parsed.args['ip'], None)


def date(session, when: int) -> str:
    """May 30 2018 05:49 AM, as the DHCP tables write a time."""
    now = session.system.now(when)
    hour = now.hour % 12 or 12
    noon = 'AM' if now.hour < 12 else 'PM'
    return f'{MONTHS[now.month - 1]} {now.day:02d} {now.year} {hour:02d}:{now.minute:02d} {noon}'
