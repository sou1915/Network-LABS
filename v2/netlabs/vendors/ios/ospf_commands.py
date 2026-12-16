"""OSPF configuration on an IOS router: `router ospf` and its mode, `ip ospf` on interfaces,
and `clear ip ospf process`."""

from __future__ import annotations

from ipaddress import IPv4Address

from ...cli.reply import fail
from ...devices.ospf.config import DEFAULT_REFERENCE, DefaultRoute, Network
from .handlers import command
from .ospf_common import missing_interface
from .text import lab_line

RELOAD = '% OSPF: Reload or use "clear ip ospf process" command, for this to take effect'
BAD_ID = '% OSPF: {id} is not a valid router-id'
REFERENCE = ('% OSPF: Reference bandwidth is changed.\n'
             '        Please ensure reference bandwidth is consistent across all routers.')
NO_ADDRESS = '% OSPF will not operate on this interface until IP is configured on it.'
RESET_ALL = 'Reset ALL OSPF processes? [no]: '
RESET_ONE = 'Reset OSPF process {pid}? [no]: '
ALL_ONES = 0xFFFFFFFF


def area_id(value) -> tuple[IPv4Address, bool]:
    """An area as typed: (its ID, whether it was typed dotted, 0.0.0.1, rather than 1)."""
    if isinstance(value, IPv4Address):
        return value, True
    return IPv4Address(value), False


def wildcard(bits: IPv4Address) -> IPv4Address:
    """A network statement's wildcard: a subnet mask typed in its place (255.255.0.0) is
    turned into the wildcard it stands for (0.0.255.255)."""
    value = int(bits)
    inverse = ~value & ALL_ONES
    if value >> 31 and value != ALL_ONES and (inverse + 1) & inverse == 0:
        return IPv4Address(inverse)
    return bits


def _changed(session) -> None:
    session.device.ospf.changed()


# ---- router ospf ----

@command
def router_ospf(session, parsed):
    session.enter('router-ospf', session.device.ospf.add(parsed.args['pid']))


@command
def no_router_ospf(session, parsed):
    session.device.ospf.remove(parsed.args['pid'])


@command
def ospf_network(session, parsed):
    config = session.target
    area, dotted = area_id(parsed.args['area'])
    network = Network.make(parsed.args['address'], wildcard(parsed.args['wildcard']), area)
    for held in config.networks:
        if (held.address, held.wildcard) == (network.address, network.wildcard):
            if held.area == area:
                return None
            return fail(lab_line('ospf_network_area', network=network.address,
                                 wildcard=network.wildcard, area=config.area_text(held.area)))
    config.note_area(area, dotted)
    config.networks.append(network)
    _changed(session)


@command
def no_ospf_network(session, parsed):
    config = session.target
    area, _ = area_id(parsed.args['area'])
    network = Network.make(parsed.args['address'], wildcard(parsed.args['wildcard']), area)
    if network in config.networks:
        config.networks.remove(network)
        named = [held.area for held in config.networks]
        named += [settings.area for settings in session.device.ospf.interfaces.values()
                  if settings.process == config.pid]
        if area not in named:
            config.dotted.pop(area, None)  # typed anew, it is written as typed then
        _changed(session)


@command
def router_id(session, parsed):
    config, wanted = session.target, parsed.args['id']
    if not int(wanted):
        return fail(BAD_ID.format(id=wanted))
    config.router_id = wanted
    process = session.device.ospf.processes.get(config.pid)
    _changed(session)
    if process is not None and process.router_id not in (None, wanted):
        return RELOAD  # the new ID waits for `clear ip ospf process`
    return None


@command
def no_router_id(session, parsed):
    session.target.router_id = None
    _changed(session)


@command
def passive_interface(session, parsed):
    config = session.target
    if 'default' in parsed.keywords:
        config.passive_default = True
        config.passive.clear()
        config.active.clear()
    else:
        name = parsed.args['name']
        if name not in session.device.stack.interfaces:
            return missing_interface(session, parsed)
        config.active.discard(name)
        if not config.passive_default:
            config.passive.add(name)
    _changed(session)
    return None


@command
def no_passive_interface(session, parsed):
    config = session.target
    if 'default' in parsed.keywords:
        config.passive_default = False
        config.passive.clear()
        config.active.clear()
    else:
        name = parsed.args['name']
        if name not in session.device.stack.interfaces:
            return missing_interface(session, parsed)
        config.passive.discard(name)
        if config.passive_default:
            config.active.add(name)
    _changed(session)
    return None


@command
def auto_cost(session, parsed):
    config, mbps = session.target, parsed.args.get('mbps')
    if mbps is None or mbps == config.reference:
        return None  # `auto-cost` alone: on, as it is by default
    config.reference = mbps
    _changed(session)
    return REFERENCE


@command
def no_auto_cost(session, parsed):
    session.target.reference = DEFAULT_REFERENCE
    _changed(session)


@command
def default_information(session, parsed):
    session.target.default_route = DefaultRoute('always' in parsed.keywords,
                                                parsed.args.get('metric'),
                                                parsed.args.get('metric_type'))
    _changed(session)


@command
def no_default_information(session, parsed):
    session.target.default_route = None
    _changed(session)


@command
def log_adjacency_changes(session, parsed):
    session.target.log_changes = True
    session.target.log_detail = 'detail' in parsed.keywords


@command
def no_log_adjacency_changes(session, parsed):
    if 'detail' not in parsed.keywords:
        session.target.log_changes = False
    session.target.log_detail = False


# ---- ip ospf, on an interface ----

@command
def ip_ospf_area(session, parsed):
    ospf, name, pid = session.device.ospf, session.target, parsed.args['pid']
    area, dotted = area_id(parsed.args['area'])
    config = ospf.add(pid)  # `router ospf PID` comes with it
    config.note_area(area, dotted)
    settings = ospf.configure(name)
    settings.process, settings.area = pid, area
    ospf.changed()
    ip = session.device.stack.interfaces.get(name)
    return NO_ADDRESS if ip is None or ip.address is None else None


@command
def no_ip_ospf_area(session, parsed):
    ospf, name = session.device.ospf, session.target
    settings = ospf.interfaces.get(name)
    if settings is not None and settings.process == parsed.args['pid']:
        settings.process = settings.area = None
        _forget_if_empty(ospf, name)
        ospf.changed()


def _set(session, field: str, value) -> None:
    """An `ip ospf` setting of the interface (None: back to its default)."""
    ospf, name = session.device.ospf, session.target
    setattr(ospf.configure(name), field, value)
    _forget_if_empty(ospf, name)
    ospf.changed()


def _forget_if_empty(ospf, name: str) -> None:
    settings = ospf.interfaces.get(name)
    if settings is not None and settings.empty:
        del ospf.interfaces[name]


@command
def ip_ospf_cost(session, parsed):
    _set(session, 'cost', parsed.args['cost'])


@command
def no_ip_ospf_cost(session, parsed):
    _set(session, 'cost', None)


@command
def ip_ospf_priority(session, parsed):
    _set(session, 'priority', parsed.args['priority'])


@command
def no_ip_ospf_priority(session, parsed):
    _set(session, 'priority', None)


@command
def ip_ospf_hello_interval(session, parsed):
    _set(session, 'hello', parsed.args['seconds'])


@command
def no_ip_ospf_hello_interval(session, parsed):
    _set(session, 'hello', None)


@command
def ip_ospf_dead_interval(session, parsed):
    _set(session, 'dead', parsed.args['seconds'])


@command
def no_ip_ospf_dead_interval(session, parsed):
    _set(session, 'dead', None)


@command
def ip_ospf_network(session, parsed):
    _set(session, 'network', parsed.words[-1])


@command
def no_ip_ospf_network(session, parsed):
    _set(session, 'network', None)


@command
def ip_ospf_mtu_ignore(session, parsed):
    _set(session, 'mtu_ignore', True)


@command
def no_ip_ospf_mtu_ignore(session, parsed):
    _set(session, 'mtu_ignore', False)


# ---- clear ip ospf process ----

@command
def clear_ip_ospf_process(session, parsed):
    ospf, pid = session.device.ospf, parsed.args.get('pid')

    def answer(text: str):
        if text.strip().lower().startswith('y'):
            ospf.clear(pid)

    return session.ask(RESET_ALL if pid is None else RESET_ONE.format(pid=pid), answer)
