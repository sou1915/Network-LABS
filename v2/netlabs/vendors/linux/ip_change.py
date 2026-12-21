"""What `ip` changes: addresses, routes and the card's state (iproute2 6.1, read on the real
binary: tests/fixtures/linux_ubuntu.json).

ip reads the whole line first (a bad prefix, a word it does not know, a missing `dev`),
then finds the device, then asks the kernel, which refuses a user ("Operation not
permitted") before anything else.
"""

from __future__ import annotations

from ipaddress import IPv4Address, IPv4Network

from ...cli.grammar import is_ipv4, is_number
from ...cli.reply import Reply, fail
from ...devices.linux import DEFAULT, Route
from .ip import FORMS, IP, IpError, interface_of
from .text import lab_line

WILDCARD = '''Warning: Executing wildcard deletion to stay compatible with old scripts.
         Explicitly specify the prefix length ({address}/32) to avoid this warning.
         This special behaviour is likely to disappear in further releases,
         fix your scripts!'''
KERNEL = {  # the device's refusals, as the kernel words them
    'address-exists': IP['address-exists'], 'address-not-found': IP['address-not-found'],
    'route-exists': IP['route-exists'], 'invalid-gateway': IP['invalid-gateway'],
    'no-such-route': IP['no-such-route'],
}
INCOMPLETE = 'Command line is not complete. Try option "help"'


def _syntax(obj: str) -> IpError:
    return IpError(lab_line('ip_syntax', object=obj, forms=FORMS[obj]))


def _device(session, name: str) -> None:
    """NAME must be a link of the server; lo is there, but the lab does not change it."""
    if name == 'lo':
        raise IpError(lab_line('lo'))
    if name != session.device.nic.name:
        raise IpError(IP['cannot-find'].format(name=name))


def _kernel(session, change) -> Reply:
    """Ask the kernel: root only. CHANGE returns the key of its refusal, or None."""
    if not session.root:
        return fail(IP['not-permitted'] + '\n')
    refused = change()
    if refused is None:
        return Reply()
    if refused in KERNEL:
        return fail(KERNEL[refused] + '\n')
    address = session.device.addresses[0].interface if session.device.addresses else ''
    return fail(lab_line(refused.replace('-', '_'), address=address) + '\n')


# ---- ip address ----

def address_add(session, words: list[str]) -> Reply:
    interface, name, broadcast = None, None, False
    index = 0
    while index < len(words):
        word = words[index]
        if word in ('dev', 'brd', 'broadcast', 'local'):
            if index + 1 == len(words):
                raise IpError(INCOMPLETE)
            value = words[index + 1]
            index += 2
            if word == 'dev':
                name = value
            elif word == 'local':
                interface = _interface(value)
            elif value != '+':
                raise _syntax('address')
            else:
                broadcast = True
            continue
        if interface is not None:
            raise IpError(f'Error: either "local" is duplicate, or "{word}" is a garbage.')
        if word in ('label', 'scope', 'metric', 'peer', 'valid_lft', 'preferred_lft'):
            raise _syntax('address')
        interface = _interface(word)
        index += 1
    if interface is None or name is None:
        raise IpError('Not enough information: "dev" argument is required.')
    _device(session, name)
    return _kernel(session, lambda: session.device.add_address(interface, broadcast))


def address_delete(session, words: list[str]) -> Reply:
    if len(words) != 3 or words[1] != 'dev':
        if len(words) == 1:
            raise IpError('Not enough information: "dev" argument is required.')
        raise _syntax('address')
    interface = _interface(words[0])
    _device(session, words[2])
    device = session.device
    if '/' in words[0]:
        return _kernel(session, lambda: device.delete_address(interface))
    found = [each.interface for each in device.addresses if each.interface.ip == interface.ip]
    reply = _kernel(session, lambda: device.delete_address(found[0] if found else interface))
    warning = WILDCARD.format(address=interface.ip) + '\n'  # printed before asking
    return Reply(warning + reply.text, failed=reply.failed)


def address_flush(session, words: list[str]) -> Reply:
    if words[:1] == ['dev']:
        words = words[1:]
    if len(words) != 1:
        raise _syntax('address')
    _device(session, words[0])
    if not session.root:
        return fail(IP['flush-not-permitted'] + '\n')
    return _kernel(session, lambda: session.device.delete_address(None))


def _interface(word: str):
    interface = interface_of(word)
    if interface is None or not is_ipv4(word.split('/')[0]):
        raise IpError(IP['bad-prefix'].format(word=word))
    return interface


# ---- ip route ----

def _route(session, words: list[str]) -> tuple:
    """(network, gateway, device name, metric) of an `ip route add/del` line."""
    network = gateway = name = metric = None
    index = 0
    while index < len(words):
        word = words[index]
        if word in ('via', 'dev', 'metric', 'preference', 'priority', 'to'):
            if index + 1 == len(words):
                raise IpError(INCOMPLETE)
            value = words[index + 1]
            index += 2
            if word == 'via':
                if not is_ipv4(value):
                    raise IpError(f'Error: inet address is expected rather than "{value}".')
                gateway = IPv4Address(value)
            elif word == 'dev':
                name = value
            elif word == 'to':
                network = _network(value)
            elif not is_number(value) or int(value) > 0xFFFFFFFF:
                raise IpError(f'Error: argument "{value}" is wrong: "metric" value is '
                              'invalid\n')
            else:
                metric = int(value)
            continue
        if network is not None:
            raise IpError(f'Error: either "to" is duplicate, or "{word}" is a garbage.')
        if word in ('proto', 'scope', 'src', 'table', 'onlink', 'mtu', 'type', 'nexthop'):
            raise _syntax('route')
        network = _network(word)
        index += 1
    if network is None:
        raise _syntax('route')
    if name is not None:
        _device(session, name)
    return network, gateway, name, metric


def _network(word: str) -> IPv4Network:
    if word == 'default':
        return DEFAULT
    try:
        network = IPv4Network(word, strict=False)
    except ValueError:
        raise IpError(IP['bad-prefix'].format(word=word)) from None
    if str(network.network_address) != word.split('/')[0]:
        raise IpError(lab_line('host_bits', prefix=word))
    return network


def route_add(session, words: list[str]) -> Reply:
    network, gateway, name, metric = _route(session, words)
    if not session.root:
        return fail(IP['not-permitted'] + '\n')
    if gateway is None and name is None:
        return fail('RTNETLINK answers: No such device\n')
    route = Route(network, gateway, 'boot', None, metric or 0)
    return _kernel(session, lambda: session.device.add_route(route))


def route_delete(session, words: list[str]) -> Reply:
    network, gateway, _, metric = _route(session, words)
    return _kernel(session, lambda: session.device.delete_route(network, gateway, metric))


# ---- ip link ----

def link_set(session, words: list[str]) -> Reply:
    name, state = None, None
    index = 0
    while index < len(words):
        word = words[index]
        if word in ('up', 'down'):
            state = word
        elif word == 'dev' and index + 1 < len(words):
            name = words[index + 1]
            index += 1
        elif name is None:
            name = word
        elif word in ('mtu', 'address', 'name', 'arp', 'multicast', 'promisc', 'txqueuelen'):
            raise _syntax('link')
        else:
            raise IpError(f'Error: either "dev" is duplicate, or "{word}" is a garbage.')
        index += 1
    if name is None:
        raise _syntax('link')
    _device(session, name)
    if state is None:
        return Reply()
    return _kernel(session, lambda: session.device.set_link(state == 'up'))


HANDLERS = {
    ('address', 'add'): address_add, ('address', 'delete'): address_delete,
    ('address', 'flush'): address_flush, ('route', 'add'): route_add,
    ('route', 'delete'): route_delete, ('link', 'set'): link_set,
}
