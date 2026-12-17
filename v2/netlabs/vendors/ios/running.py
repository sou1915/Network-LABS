"""The running-config, as `show running-config` prints it.

Only what this simulator models is written; each line is one IOS writes, in IOS's order,
and reading the text back gives the same device (see tests).
"""

from __future__ import annotations

from ...devices.dhcp_server import DEFAULT_LEASE
from ...devices.switch import ALL_VLANS
from .acl_words import config_lines as acl_lines, group_lines
from . import ospf_running as ospf
from . import xe_config as xe
from .system import DEFAULT_TIMEOUT
from .vlans import format_vlans

VTY_BLOCK = 5  # IOS writes `line vty 0 4` and `line vty 5 15` apart


def running_config(system) -> str:
    text = config_text(system)
    size = len(text) + 1  # with the newline after `end`
    return f'Building configuration...\n\nCurrent configuration : {size} bytes\n{text}'


def config_text(system) -> str:
    """The configuration from its first `!` to `end`, as NVRAM keeps it."""
    device, settings = system.device, system.settings
    lines = ['!']
    stamps = []
    if system.last_change is not None:
        stamps.append(f'! Last configuration change at {system.clock_text(system.last_change)}')
    if system.saved_at is not None:
        stamps.append(f'! NVRAM config last updated at {system.saved_at}')
    if stamps:
        lines += stamps + ['!']
    lines += [f'version {system.version}', 'service timestamps debug datetime msec',
              'service timestamps log datetime msec']
    if settings.password_encryption:
        lines.append('service password-encryption')
    elif not system.xe:  # IOS XE does not write the default
        lines.append('no service password-encryption')
    lines += ['!', f'hostname {device.hostname}', '!']
    lines += _section(_enable(settings))
    lines += _dhcp(device)
    lines += _section(_names(settings))
    if system.xe:
        lines += xe.bridge_domains(device)
    for block in _interfaces(system):
        lines += block + ['!']
    if device.kind == 'router':
        lines += ospf.router_blocks(system)
    lines += _section(_nat(device) + _routes(device))
    lines += _section(acl_lines(device))
    if settings.banner_motd is not None:
        lines += [f'banner motd ^C{settings.banner_motd}^C', '!']
    lines += _lines(settings, system.xe) + ['!', 'end']
    return '\n'.join(lines)


def _section(lines: list[str]) -> list[str]:
    return lines + ['!'] if lines else []


def _names(settings) -> list[str]:
    """How the device finds names, in IOS's order: lookups off, the default domain, the host
    table, the name servers."""
    lines = [] if settings.domain_lookup else ['no ip domain lookup']
    if settings.domain_name is not None:
        lines.append(f'ip domain name {settings.domain_name}')
    for name, addresses in settings.hosts.items():
        lines.append(f'ip host {name} ' + ' '.join(map(str, addresses)))
    lines += [f'ip name-server {server}' for server in settings.name_servers]
    return lines


def _enable(settings) -> list[str]:
    lines = []
    if settings.enable_secret is not None:
        lines.append(f'enable secret 5 {settings.enable_secret}')
    if settings.enable_password is not None:
        hidden = '7 ' if settings.enable_password_encrypted else ''
        lines.append(f'enable password {hidden}{settings.enable_password}')
    return lines


# ---- DHCP server (router) ----

def _dhcp(device) -> list[str]:
    """The DHCP section of the running-config: excluded addresses, then each pool."""
    server = getattr(device, 'dhcp', None)
    if server is None:
        return []
    lines = []
    for low, high in server.excluded:
        lines.append(f'ip dhcp excluded-address {low}' + ('' if high == low else f' {high}'))
    if lines:
        lines.append('!')
    for pool in server.pools.values():
        lines += [f'ip dhcp pool {pool.name}'] + _pool_lines(pool) + ['!']
    if server.pools:
        lines.append('!')
    return lines


def _pool_lines(pool) -> list[str]:
    lines = []
    if pool.network is not None:
        lines.append(f' network {pool.network.network_address} {pool.network.netmask}')
    for option, value in pool.options.items():
        text = ' '.join(str(item) for item in value) if isinstance(value, list) else value
        lines.append(f' {option} {text}')
    if pool.lease is None:
        lines.append(' lease infinite')
    elif pool.lease != DEFAULT_LEASE:
        days, hours, minutes = pool.lease
        words = [days] + ([hours] if hours or minutes else []) + ([minutes] if minutes else [])
        lines.append(' lease ' + ' '.join(str(word) for word in words))
    return lines


# ---- interfaces ----

def _interfaces(system) -> list[list[str]]:
    device = system.device
    blocks = []
    if device.kind == 'router':
        for name in sorted(device.loopbacks, key=lambda n: int(n[8:])):
            blocks.append(_loopback(system, name))
        for name in device.ports:
            blocks.append(_router_port(system, name))
            subs = [s for s in device.subinterfaces.values() if s.port.name == name]
            for sub in sorted(subs, key=lambda s: int(s.name.rpartition('.')[2])):
                blocks.append(_subinterface(system, sub))
        return blocks + (xe.nves(system) if system.xe else [])
    for name in device.ports:
        blocks.append(_switch_port(system, name))
    for vlan in sorted(device.svi_shutdown):
        blocks.append(_svi(system, vlan))
    return blocks


def _address(system, name: str) -> str:
    address = system.device.stack.interfaces[name].address
    if address is None:
        return ' no ip address'
    return f' ip address {address.ip} {address.netmask}'


def _description(system, name: str) -> list[str]:
    text = system.settings.descriptions.get(name)
    return [] if text is None else [f' description {text}']


def _router_port(system, name: str) -> list[str]:
    settings = system.settings
    lines = [f'interface {name}'] + _description(system, name) + [_address(system, name)]
    lines += _ip_lines(system, name)
    if system.device.ports[name].shutdown:
        lines.append(' shutdown')
    if system.xe:
        return lines + xe.PORT_LINES + xe.services(system.device, name)
    lines.append(f' duplex {settings.duplex.get(name, "auto")}')
    lines.append(f' speed {settings.speed.get(name, "auto")}')
    return lines


def _loopback(system, name: str) -> list[str]:
    lines = [f'interface {name}'] + _description(system, name) + [_address(system, name)]
    lines += _ip_lines(system, name)
    if system.device.loopbacks[name].shutdown:
        lines.append(' shutdown')
    return lines


def _subinterface(system, sub) -> list[str]:
    lines = [f'interface {sub.name}'] + _description(system, sub.name)
    if sub.vlan is not None:
        native = ' native' if sub.native else ''
        lines.append(f' encapsulation dot1Q {sub.vlan}{native}')
    lines.append(_address(system, sub.name))
    lines += _ip_lines(system, sub.name)
    if sub.shutdown:
        lines.append(' shutdown')
    return lines


def _switch_port(system, name: str) -> list[str]:
    device, settings = system.device, system.settings
    port = device.switchports[name]
    lines = [f'interface {name}'] + _description(system, name)
    if port.access_vlan != 1:
        lines.append(f' switchport access vlan {port.access_vlan}')
    if port.native_vlan != 1:
        lines.append(f' switchport trunk native vlan {port.native_vlan}')
    if port.allowed != ALL_VLANS:
        allowed = format_vlans(port.allowed) if port.allowed else 'none'
        lines.append(f' switchport trunk allowed vlan {allowed}')
    if port.mode != 'dynamic auto':
        lines.append(f' switchport mode {port.mode}')
    if port.nonegotiate:
        lines.append(' switchport nonegotiate')
    if device.ports[name].shutdown:
        lines.append(' shutdown')
    for key, values in (('speed', settings.speed), ('duplex', settings.duplex)):
        if values.get(name, 'auto') != 'auto':
            lines.append(f' {key} {values[name]}')
    return lines


def _svi(system, vlan: int) -> list[str]:
    name = f'Vlan{vlan}'
    lines = [f'interface {name}'] + _description(system, name) + [_address(system, name)]
    if system.device.svi_shutdown[vlan]:
        lines.append(' shutdown')
    return lines


# ---- routes and lines ----

def _routes(device) -> list[str]:
    stack = device.stack
    if device.kind == 'switch':
        return [] if stack.gateway is None else [f'ip default-gateway {stack.gateway}']
    lines = []
    for route in sorted(stack.statics, key=_route_order):
        words = [f'ip route {route.network.network_address} {route.network.netmask}']
        if route.interface is not None:
            words.append(route.interface)
        if route.next_hop is not None:
            words.append(str(route.next_hop))
        if route.distance != 1:
            words.append(str(route.distance))
        lines.append(' '.join(words))
    return lines


def _route_order(route):
    return (int(route.network.network_address), route.network.prefixlen,
            route.interface or '', int(route.next_hop or 0))


def _lines(settings, xe_router: bool = False) -> list[str]:
    lines = ['line con 0'] + _line_body(settings.lines[('con', 0)])
    if xe_router:  # the console's serial settings, last (a CSR1000V's)
        lines.append(' stopbits 1')
    vty = sorted(number for kind, number in settings.lines if kind == 'vty')
    groups: list[list[int]] = []
    for number in vty:
        last = groups[-1] if groups else None
        same = last is not None and settings.lines[('vty', last[-1])] == settings.lines[
            ('vty', number)]
        if same and last[-1] == number - 1 and number != VTY_BLOCK:
            last.append(number)
        else:
            groups.append([number])
    for group in groups:
        span = f'{group[0]} {group[-1]}' if len(group) > 1 else f'{group[0]}'
        lines += [f'line vty {span}'] + _line_body(settings.lines[('vty', group[0])])
    return lines


def _line_body(line) -> list[str]:
    body = []
    if line.exec_timeout not in (None, DEFAULT_TIMEOUT):
        body.append(f' exec-timeout {line.exec_timeout[0]} {line.exec_timeout[1]}')
    if line.password is not None:
        hidden = '7 ' if line.encrypted else ''
        body.append(f' password {hidden}{line.password}')
    if line.logging_synchronous:
        body.append(' logging synchronous')
    if line.login:
        body.append(' login')
    if line.transport_input is not None:
        body.append(f' transport input {line.transport_input}')
    return body


def _nat(device) -> list[str]:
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


def _ip_lines(system, name: str) -> list[str]:
    """` ip access-group 1 in`, ` ip nat inside|outside`, ` ip virtual-reassembly in` and the
    ` ip ospf` lines, after the address."""
    lines = group_lines(system.device, name)
    role = system.device.nat.roles.get(name)
    if role is not None:
        lines.append(f' ip nat {role}')
    if name in system.settings.reassembly:
        lines.append(' ip virtual-reassembly in')
    return lines + ospf.interface_lines(system, name)
