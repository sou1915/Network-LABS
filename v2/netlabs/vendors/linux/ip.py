"""`ip` (iproute2 6.1): address, link, route and neigh, as Ubuntu's prints them.

ip takes any prefix of an object or a command, the first one that matches in its own order
(`ip a` is address, `ip link s` is set, `ip route g` is get: read on the real binary). What
changes the kernel's tables needs root: a user is told "Operation not permitted".
"""

from __future__ import annotations

from ipaddress import IPv4Address, IPv4Interface, IPv4Network

from ...cli.grammar import is_ipv4
from ...cli.reply import Reply, fail
from ...devices.linux import Route
from . import ip_show
from .text import IP, lab_line

# iproute2's objects, in the order it matches them (ip/ip.c)
OBJECTS = ('address', 'addrlabel', 'maddress', 'route', 'rule', 'neighbor', 'neighbour',
           'ntable', 'ntbl', 'link', 'l2tp', 'fou', 'ila', 'macsec', 'tunnel', 'tunl', 'tuntap',
           'tap', 'token', 'tcpmetrics', 'tcp_metrics', 'monitor', 'xfrm', 'mroute', 'mrule',
           'netns', 'netconf', 'vrf', 'sr', 'nexthop', 'mptcp', 'ioam', 'help', 'stats')
SIMULATED = {'address': 'address', 'route': 'route', 'neighbor': 'neigh', 'neighbour': 'neigh',
             'link': 'link'}
COMMANDS = {  # each object's commands, in the order ip matches them
    'address': ('add', 'change', 'replace', 'delete', 'list', 'show', 'lst', 'flush', 'save',
                'showdump', 'restore', 'help'),
    'route': ('add', 'change', 'replace', 'prepend', 'append', 'test', 'delete', 'list',
              'show', 'lst', 'get', 'flush', 'save', 'restore', 'showdump', 'help'),
    'link': ('add', 'set', 'change', 'replace', 'delete', 'show', 'lst', 'list', 'xstats',
             'afstats', 'property', 'help'),
    'neigh': ('add', 'change', 'replace', 'delete', 'get', 'show', 'list', 'lst', 'flush',
              'help'),
}
SHOW = ('list', 'show', 'lst')
FORMS = {
    'address': 'ip address [show] [dev] NOM, add/del ADRESSE/LONGUEUR [brd +] dev NOM, '
               'flush dev NOM',
    'route': 'ip route [show], get ADRESSE, add/del PRÉFIXE|default [via ADRESSE] [dev NOM] '
             '[metric N]',
    'link': 'ip link [show] [dev] NOM, set [dev] NOM up|down',
    'neigh': 'ip neigh [show] [dev NOM]',
}
# ip's own options, in the order it tries them (ip/ip.c of iproute2 6.1): the first that the
# word starts matches it, except the EXACT ones; -color may carry '=WHEN'
OPTIONS = ('-loops', '-family', '-human', '-human-readable', '-iec', '-stats', '-statistics',
           '-details', '-resolve', '-oneline', '-timestamp', '-tshort', '-Version', '-force',
           '-batch', '-brief', '-json', '-pretty', '-rcvbuf', '-color', '-help', '-netns',
           '-Numeric', '-all')
EXACT = ('-4', '-6', '-0', '-M', '-B', '-echo')
SIMULATED_OPTIONS = {'-4': '4', '-brief': 'br', '-help': 'help'}


class IpError(Exception):
    """What ip prints when it refuses a line."""


def prefix_of(word: str, names) -> str | None:
    """The first of NAMES that WORD starts (iproute2's matches())."""
    return next((name for name in names if word and name.startswith(word)), None)


def option_of(word: str) -> str | None:
    """The option of ip that WORD is, or None when ip does not know it."""
    if word in EXACT:
        return word
    if '=' in word:  # only -color takes a value this way: always, auto or never
        name, value = word.split('=', 1)
        known = '-color'.startswith(name) and value in ('', 'always', 'auto', 'never')
        return '-color' if known else None
    return prefix_of(word, OPTIONS)


def ip(session, args: list[str]) -> Reply:
    options = set()
    while args and args[0].startswith('-'):
        if args[0] == '--':
            args = args[1:]
            break
        word = args[0][1:] if args[0].startswith('--') else args[0]
        option = option_of(word)
        if option is None:
            return fail(IP['option'].format(word=word) + '\n')
        if option not in SIMULATED_OPTIONS:
            return fail(lab_line('ip_option', word=args[0]) + '\n')
        options.add(SIMULATED_OPTIONS[option])
        args = args[1:]
    if not args or 'help' in options:
        return fail(IP['usage'] + '\n')
    found = prefix_of(args[0], OBJECTS)
    if found is None:
        return fail(IP['object'].format(word=args[0]) + '\n')
    if found == 'help':
        return fail(IP['usage'] + '\n')
    if found not in SIMULATED:
        return fail(lab_line('ip_object', object=found) + '\n')
    obj = SIMULATED[found]
    words = args[1:] or ['show']
    command = prefix_of(words[0], COMMANDS[obj])
    if command is None:
        shown = 'address' if obj == 'address' else obj
        return fail(IP['command'].format(word=words[0], object=shown) + '\n')
    from . import ip_change
    try:
        if command in SHOW:
            return Reply(_show(session, obj, words[1:], options))
        if obj == 'route' and command == 'get':
            return Reply(_get(session, words[1:]))
        handler = ip_change.HANDLERS.get((obj, command))
        if handler is None:
            return fail(lab_line('ip_syntax', object=obj, forms=FORMS[obj]) + '\n')
        return handler(session, words[1:])
    except IpError as error:
        return fail(str(error) + '\n')


def _lines(lines: list[str]) -> str:
    return ''.join(line + '\n' for line in lines)


# ---- show ----

def _show(session, obj: str, words: list[str], options: set) -> str:
    device = session.device
    brief = 'br' in options
    if obj == 'route':
        if words:
            if words[0] != 'default' and not _is_prefix(words[0]):
                raise IpError(IP['bad-prefix'].format(word=words[0]))
            raise IpError(lab_line('ip_syntax', object='route', forms=FORMS['route']))
        if brief:
            return ''
        return _lines([ip_show.route_line(route, device.nic.name) for route in device.table()])
    if obj == 'neigh':
        return _neighbours(device, words)
    name = _device_word(words, obj)
    chosen = ip_show.links(device)
    if name is not None:
        chosen = [link for link in chosen if link.name == name]
        if not chosen:
            raise IpError(IP['no-device'].format(name=name))
    if obj == 'link':
        return _lines(ip_show.link_lines(chosen, brief))
    return _lines(ip_show.address_lines(chosen, '4' in options, brief))


def _device_word(words: list[str], obj: str) -> str | None:
    """NAME of `show [dev] NAME`, None for every link."""
    if not words:
        return None
    if words[0] == 'dev' and len(words) == 2:
        return words[1]
    if len(words) == 1 and words[0] != 'dev':
        return words[0]
    raise IpError(lab_line('ip_syntax', object=obj, forms=FORMS[obj]))


def _neighbours(device, words: list[str]) -> str:
    card = device.nic.name
    with_device = True
    if words:
        if words[:1] != ['dev'] or len(words) != 2:
            raise IpError(lab_line('ip_syntax', object='neigh', forms=FORMS['neigh']))
        if words[1] not in ('lo', card):
            raise IpError(IP['cannot-find'].format(name=words[1]))
        if words[1] == 'lo':
            return ''
        with_device = False
    return _lines([ip_show.neighbour_line(address, mac, state, card, with_device)
                   for address, mac, state in device.neighbours()])


# ---- route get ----

def _get(session, words: list[str]) -> str:
    if words[:1] == ['to']:
        words = words[1:]
    if not words:
        raise IpError('need at least a destination address')
    if len(words) > 1 or not is_ipv4(words[0]):
        if not _is_prefix(words[0]):
            raise IpError(IP['bad-prefix'].format(word=words[0]))
        raise IpError(lab_line('ip_syntax', object='route', forms=FORMS['route']))
    device = session.device
    target = IPv4Address(words[0])
    uid = 0 if session.root else session.system.uid
    own = [address.interface.ip for address in device.addresses]
    if target.is_loopback or target in own:
        source = target if target in own else ip_show.LOOPBACK.ip
        return f'local {target} dev lo src {source} uid {uid} \n    cache <local> \n'
    route = _lookup(device, target)
    if route is None:
        raise IpError(IP['unreachable'])
    via = f' via {route.gateway}' if route.gateway is not None else ''
    source = route.src or _source(device)
    return f'{target}{via} dev {device.nic.name} src {source} uid {uid} \n    cache \n'


def _lookup(device, target: IPv4Address) -> Route | None:
    """The route the kernel picks: the longest prefix, then the lowest metric."""
    routes = [route for route in device.table() if target in route.network]
    if not routes:
        return None
    return min(routes, key=lambda route: (-route.network.prefixlen, route.metric))


def _source(device):
    return device.addresses[0].interface.ip if device.addresses else None


def _is_prefix(word: str) -> bool:
    try:
        IPv4Network(word, strict=False)
    except ValueError:
        return False
    return True


def interface_of(word: str) -> IPv4Interface | None:
    """ADDRESS/LENGTH (a bare address: /32), or None when it is not one."""
    try:
        return IPv4Interface(word)
    except ValueError:
        return None
