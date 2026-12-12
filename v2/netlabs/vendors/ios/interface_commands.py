"""Interface configuration: router ports and subinterfaces, switch ports, VLAN interfaces,
and config-vlan mode."""

from __future__ import annotations

from ipaddress import IPv4Interface

from ...cli.reply import fail
from ...devices.router import VlanInUseError
from ...devices.switch import ALL_VLANS, RESERVED_VLANS
from .handlers import command
from .vlans import parse_vlans

SUBINTERFACE_FIRST = (
    '% Configuring IP routing on a LAN subinterface is only allowed if that subinterface is '
    'already configured as part of an IEEE 802.10, IEEE 802.1Q, or ISL vLAN.')
CONFLICT = "Command rejected: Conflict between 'nonegotiate' and 'dynamic' status."


@command
def description(session, parsed):
    session.settings.descriptions[session.target] = parsed.args['text']


@command
def no_description(session, parsed):
    session.settings.descriptions.pop(session.target, None)


@command
def shutdown(session, parsed):
    _shut(session, True)


@command
def no_shutdown(session, parsed):
    _shut(session, False)


def _shut(session, value: bool) -> None:
    device, name = session.device, session.target
    if name in device.ports:
        device.ports[name].shutdown = value
        return
    if session.mode == 'if-nve':
        device.bridging.nves[name].shutdown = value
        return
    if session.mode == 'subif':
        device.subinterfaces[name].shutdown = value
    elif session.mode == 'if-loopback':
        device.loopbacks[name].shutdown = value
    else:
        device.svi_shutdown[int(name[4:])] = value
    if value:
        device.stack.interface_down(name)
    device.stack.changed()


# ---- addresses ----

@command
def ip_address(session, parsed):
    address, mask = parsed.args['address'], parsed.args['mask']
    problem = address_problem(address, mask)
    if problem is not None:
        return fail(problem)
    wanted = IPv4Interface(f'{address}/{mask}')
    device, name = session.device, session.target
    if session.mode == 'subif' and device.subinterfaces[name].vlan is None:
        return fail(SUBINTERFACE_FIRST)
    for other in device.stack.interfaces.values():
        if other.name != name and other.address is not None:
            if other.address.network.overlaps(wanted.network):
                return fail(f'% {wanted.network.network_address} overlaps with {other.name}')
    _set_address(device, name, wanted)
    session.settings.methods[name] = session.method


def address_problem(address, mask) -> str | None:
    """What IOS says when ADDRESS MASK cannot be an interface's address, or None."""
    bits = int(mask)
    hosts = ~bits & 0xFFFFFFFF
    if hosts & (hosts + 1) or bits == 0:
        return f'Bad mask 0x{bits:08X} for address {address}'
    if address.is_multicast or address.is_loopback or address.is_unspecified or \
            address.is_reserved:
        return f'Not a valid host address - {address}'
    network = IPv4Interface(f'{address}/{mask}').network
    if network.prefixlen < 31 and address in (network.network_address,
                                               network.broadcast_address):
        return f'Bad mask /{network.prefixlen} for address {address}'
    return None


def _set_address(device, name: str, address: IPv4Interface | None) -> None:
    if device.kind == 'router':
        device.set_address(name, address)
    else:
        device.set_svi_address(int(name[4:]), address)


@command
def no_ip_address(session, parsed):
    device, name = session.device, session.target
    current = device.stack.interfaces[name].address
    if 'address' in parsed.args:
        typed = IPv4Interface(f'{parsed.args["address"]}/{parsed.args["mask"]}')
        if typed != current:
            return ''
    _set_address(device, name, None)
    session.settings.methods.pop(name, None)


# ---- duplex, speed, 802.1Q ----

@command
def duplex(session, parsed):
    session.settings.duplex[session.target] = parsed.keywords[-1]


@command
def speed(session, parsed):
    value = parsed.keywords[-1]
    if value != 'auto' and int(value) > session.device.ports[session.target].speed:
        return fail(session.marker(parsed.starts[-1]))  # 1000 on a FastEthernet port
    session.settings.speed[session.target] = value


@command
def encapsulation(session, parsed):
    vlan = parsed.args['vlan']
    try:
        session.device.set_encapsulation(session.target, vlan, 'native' in parsed.keywords)
    except VlanInUseError as error:
        return fail('%Configuration of multiple subinterfaces of the same main interface with '
                    f'the same VID ({vlan}) is not permitted.\n'
                    f'This VID is already configured on {error.other}.')


# ---- switch ports ----

def _port(session):
    return session.device.switchports[session.target]


def _set(session, **changes) -> None:
    session.device.set_switchport(session.target, **changes)


@command
def switchport_access_vlan(session, parsed):
    vlan = parsed.args['vlan']
    switch = session.device
    said = ''
    if vlan not in switch.vlans and vlan not in RESERVED_VLANS:
        switch.add_vlan(vlan)
        said = f'% Access VLAN does not exist. Creating vlan {vlan}'
    _set(session, access_vlan=vlan)
    return said


@command
def no_switchport_access_vlan(session, parsed):
    _set(session, access_vlan=1)


@command
def switchport_mode(session, parsed):
    mode = ' '.join(parsed.keywords[2:])
    if mode.startswith('dynamic') and _port(session).nonegotiate:
        return fail(CONFLICT)
    _set(session, mode=mode)


@command
def no_switchport_mode(session, parsed):
    _set(session, mode='dynamic auto', nonegotiate=False)


@command
def nonegotiate(session, parsed):
    if _port(session).mode.startswith('dynamic'):
        return fail(CONFLICT)
    _set(session, nonegotiate=True)


@command
def no_nonegotiate(session, parsed):
    _set(session, nonegotiate=False)


@command
def trunk_allowed(session, parsed):
    action = parsed.keywords[4] if len(parsed.keywords) > 4 else None
    current = _port(session).allowed
    if action == 'all':
        _set(session, allowed=ALL_VLANS)
        return ''
    if action == 'none':
        _set(session, allowed=frozenset())
        return ''
    vlans = parse_vlans(parsed.args['vlans'])
    if vlans is None:
        return fail(session.marker(parsed.starts[-1]))
    changed = {None: frozenset(vlans), 'add': current | set(vlans),
               'remove': current - set(vlans), 'except': ALL_VLANS - set(vlans)}[action]
    _set(session, allowed=frozenset(changed))


@command
def no_trunk_allowed(session, parsed):
    _set(session, allowed=ALL_VLANS)


@command
def trunk_native(session, parsed):
    _set(session, native_vlan=parsed.args['vlan'])


@command
def no_trunk_native(session, parsed):
    _set(session, native_vlan=1)
