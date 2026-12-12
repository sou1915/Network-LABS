"""NAT on an IOS router: inside and outside interfaces, pools, static and dynamic rules,
`show ip nat translations` and `clear ip nat translation *`.

The messages and the layout are a real router's (docs/FIDELITY.md gives the captures).
"""

from __future__ import annotations

from ipaddress import IPv4Network

from ...cli.reply import fail
from ...devices.nat import INSIDE, OUTSIDE, DynamicRule, Pool, StaticRule
from ...net.packets import PROTO_ICMP, PROTO_UDP
from .handlers import command
from .text import lab_line

HEADER = 'Pro Inside global      Inside local       Outside local      Outside global'
COLUMNS = (23, 42, 61)  # where the second, third and fourth columns start
NAMES = {PROTO_ICMP: 'icmp', PROTO_UDP: 'udp'}
DYNAMIC_IN_USE = '\nDynamic mapping in use, do you want to delete all entries? [no]: '
STATIC_IN_USE = 'Static entry in use, do you want to delete child entries? [no]: '


# ---- interfaces ----

@command
def ip_nat_inside(session, parsed):
    _role(session, INSIDE)


@command
def ip_nat_outside(session, parsed):
    _role(session, OUTSIDE)


def _role(session, role: str) -> None:
    """An interface is inside or outside, not both; IOS 15 adds `ip virtual-reassembly in`
    to it and keeps it after `no ip nat`."""
    session.device.nat.roles[session.target] = role
    session.settings.reassembly.add(session.target)


@command
def no_ip_nat(session, parsed):
    role = INSIDE if 'inside' in parsed.keywords else OUTSIDE
    roles = session.device.nat.roles
    if roles.get(session.target) == role:
        del roles[session.target]


@command
def ip_virtual_reassembly(session, parsed):
    session.settings.reassembly.add(session.target)


@command
def no_ip_virtual_reassembly(session, parsed):
    session.settings.reassembly.discard(session.target)


# ---- pools ----

@command
def ip_nat_pool(session, parsed):
    nat, name = session.device.nat, parsed.args['name']
    start, end = parsed.args['start'], parsed.args['end']
    if 'prefix' in parsed.args:
        network = IPv4Network(f'{start}/{parsed.args["prefix"]}', strict=False)
    else:
        try:
            network = IPv4Network(f'{start}/{parsed.args["mask"]}', strict=False)
        except ValueError:
            return fail(lab_line('nat_mask', mask=parsed.args['mask']))
    if end < start or end not in network:
        return fail(lab_line('nat_pool', start=start, end=end, prefix=network.prefixlen))
    old = nat.pools.get(name)
    if old is not None and nat.uses(old):
        return fail(f'%Pool {name} in use, cannot redefine')
    nat.pools[name] = Pool(name, start, end, network, 'prefix' in parsed.args)


@command
def no_ip_nat_pool(session, parsed):
    nat, name = session.device.nat, parsed.args['name']
    pool = nat.pools.get(name)
    if pool is None:
        return fail(f'%Pool {name} not found')
    if nat.uses(pool):
        return fail(f'%Pool {name} in use, cannot destroy')
    del nat.pools[name]


# ---- rules ----

@command
def ip_nat_source_list(session, parsed):
    nat, acl = session.device.nat, str(parsed.args['acl'])
    old = nat.rule_for(acl)
    if old is not None and nat.uses(old):
        return fail('%Dynamic mapping in use, cannot change')
    nat.set_rule(DynamicRule(acl, parsed.args.get('pool'), parsed.args.get('interface'),
                             'overload' in parsed.keywords))


@command
def no_ip_nat_source_list(session, parsed):
    """The rule for the access list goes, whatever pool or interface is typed after it."""
    nat = session.device.nat
    rule = nat.rule_for(str(parsed.args['acl']))
    if rule is None:
        return fail(lab_line('nat_no_rule'))
    if not nat.uses(rule):
        nat.remove_rule(rule)
        return ''
    return session.ask(DYNAMIC_IN_USE, _remove_if_yes(nat, rule))


@command
def ip_nat_source_static(session, parsed):
    nat, local, outer = session.device.nat, parsed.args['local'], parsed.args['outer']
    if nat.static_for(local, outer) is not None:
        return ''
    if nat.clashing(local, outer) is not None:
        return fail(lab_line('nat_static_twice', local=local, outer=outer))
    nat.add_static(StaticRule(local, outer))


@command
def no_ip_nat_source_static(session, parsed):
    nat = session.device.nat
    rule = nat.static_for(parsed.args['local'], parsed.args['outer'])
    if rule is None:
        return fail('%Translation not found')
    if len(nat.uses(rule)) == 1:  # its own entry only
        nat.remove_rule(rule)
        return ''
    return session.ask(STATIC_IN_USE, _remove_if_yes(nat, rule))


def _remove_if_yes(nat, rule):
    def answer(typed: str):
        word = typed.strip().lower()
        if word and 'yes'.startswith(word):
            nat.remove_rule(rule)
        return ''
    return answer


# ---- show and clear ----

@command
def show_ip_nat_translations(session, parsed):
    """Nothing at all when the table is empty, as on a real router."""
    entries = session.device.nat.entries()
    if not entries:
        return ''
    return '\n'.join([HEADER] + [_row(entry) for entry in entries])


def _row(entry) -> str:
    if entry.proto is None:
        cells = ('---', str(entry.inside_global), str(entry.inside_local), '---', '---')
    else:
        # an ICMP identifier is translated too: inside, the outside host answers the local one
        icmp = entry.proto == PROTO_ICMP
        seen_inside = entry.local_port if icmp else entry.outside_port
        seen_outside = entry.global_port if icmp else entry.outside_port
        cells = (NAMES.get(entry.proto, str(entry.proto)),
                 f'{entry.inside_global}:{entry.global_port}',
                 f'{entry.inside_local}:{entry.local_port}',
                 f'{entry.outside}:{seen_inside}', f'{entry.outside}:{seen_outside}')
    line = f'{cells[0]} {cells[1]}'
    for text, column in zip(cells[2:], COLUMNS):
        line += ' ' * max(1, column - len(line)) + text
    return line


@command
def clear_ip_nat_translation(session, parsed):
    session.device.nat.clear()


# ---- the running-config ----

def global_lines(device) -> list[str]:
    """`ip nat pool`, then the dynamic rules, then the static ones."""
    nat = getattr(device, 'nat', None)
    if nat is None:
        return []
    lines = []
    for pool in nat.pools.values():
        size = (f'prefix-length {pool.network.prefixlen}' if pool.prefix_typed
                else f'netmask {pool.network.netmask}')
        lines.append(f'ip nat pool {pool.name} {pool.start} {pool.end} {size}')
    for rule in nat.rules:
        target = f'interface {rule.interface}' if rule.interface else f'pool {rule.pool}'
        overload = ' overload' if rule.overload else ''
        lines.append(f'ip nat inside source list {rule.acl} {target}{overload}')
    for rule in nat.statics:
        lines.append(f'ip nat inside source static {rule.local} {rule.outer}')
    return lines


def interface_lines(system, name: str) -> list[str]:
    """` ip nat inside|outside` and ` ip virtual-reassembly in`, after the address."""
    lines = []
    role = system.device.nat.roles.get(name)
    if role is not None:
        lines.append(f' ip nat {role}')
    if name in system.settings.reassembly:
        lines.append(' ip virtual-reassembly in')
    return lines
