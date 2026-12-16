"""`show` commands, laid out as IOS prints its tables."""

from __future__ import annotations

from ipaddress import IPv4Address, IPv4Network

from ...devices.routing import CONNECTED, DEFAULT_NETWORK, LOCAL, OSPF, STATIC
from ...devices.switch import RESERVED_VLANS
from ...engine.scheduler import SECOND
from .ages import age
from .handlers import command
from .names import short
from .running import running_config
from .states import interface_states

IOS_CODES = '\n'.join([
    'Codes: L - local, C - connected, S - static, R - RIP, M - mobile, B - BGP',
    '       D - EIGRP, EX - EIGRP external, O - OSPF, IA - OSPF inter area',
    '       N1 - OSPF NSSA external type 1, N2 - OSPF NSSA external type 2',
    '       E1 - OSPF external type 1, E2 - OSPF external type 2, E - EGP',
    '       i - IS-IS, L1 - IS-IS level-1, L2 - IS-IS level-2, ia - IS-IS inter area',
    '       * - candidate default, U - per-user static route, o - ODR',
    '       P - periodic downloaded static route',
])
XE_CODES = '\n'.join([  # IOS XE 17.3 (its second line ends with a space)
    'Codes: L - local, C - connected, S - static, R - RIP, M - mobile, B - BGP',
    '       D - EIGRP, EX - EIGRP external, O - OSPF, IA - OSPF inter area ',
    '       N1 - OSPF NSSA external type 1, N2 - OSPF NSSA external type 2',
    '       E1 - OSPF external type 1, E2 - OSPF external type 2, m - OMP',
    '       n - NAT, Ni - NAT inside, No - NAT outside, Nd - NAT DIA',
    '       i - IS-IS, su - IS-IS summary, L1 - IS-IS level-1, L2 - IS-IS level-2',
    '       ia - IS-IS inter area, * - candidate default, U - per-user static route',
    '       H - NHRP, G - NHRP registered, g - NHRP registration summary',
    '       o - ODR, P - periodic downloaded static route, l - LISP',
    '       a - application route',
    '       + - replicated route, % - next hop override, p - overrides from PfR',
    '       & - replicated local route overrides by connected',
])
CODES = {CONNECTED: 'C', LOCAL: 'L', STATIC: 'S'}
# The addresses a Catalyst 2960 sends to its CPU: CDP, VTP and DTP, the IEEE reserved
# block, broadcast.
CPU_MACS = (['0100.0ccc.cccc', '0100.0ccc.cccd']
            + [f'0180.c200.{n:04x}' for n in range(0x11)] + ['ffff.ffff.ffff'])
VLAN_TYPES = {1002: ('fddi', '-'), 1003: ('tr', '-'), 1004: ('fdnet', 'ieee'),
              1005: ('trnet', 'ibm')}
HISTORY = 10  # terminal history size


@command
def show_running_config(session, parsed):
    return running_config(session.system)


@command
def show_startup_config(session, parsed):
    startup = session.system.startup
    return 'startup-config is not present' if startup is None else startup


@command
def show_clock(session, parsed):
    return session.system.clock_text(precise=True)


@command
def show_history(session, parsed):
    return '\n'.join(f'  {line}' for line in session.history[-HISTORY:])


# ---- interfaces ----

@command
def show_ip_interface_brief(session, parsed):
    methods = session.settings.methods
    lines = [f'{"Interface":<23}{"IP-Address":<16}OK? Method {"Status":<22}Protocol']
    width = 8 if session.system.xe else 0  # IOS XE pads the last column
    for name, status, protocol in interface_states(session.device):
        interface = session.device.stack.interfaces.get(name)  # a switch port has none
        address = None if interface is None else interface.address
        shown = 'unassigned' if address is None else str(address.ip)
        method = 'unset' if address is None else methods.get(name, 'manual')
        lines.append(f'{name:<23}{shown:<16}YES {method:<6} {status:<22}{protocol:<{width}}')
    return '\n'.join(lines)


# ---- routes ----

@command
def show_ip_route(session, parsed):
    device = session.device
    if device.kind == 'switch':
        gateway = device.stack.gateway
        first = 'Default gateway is not set' if gateway is None else f'Default gateway is {gateway}'
        return '\n'.join([first, '',
                          'Host               Gateway           Last Use    Total Uses  Interface',
                          'ICMP redirect cache is empty'])
    table = device.stack.table
    default = table.exact(DEFAULT_NETWORK)
    if default:
        via = _gateway(default[0])
        last_resort = f'Gateway of last resort is {via or IPv4Address(0)} to network 0.0.0.0'
    else:
        last_resort = 'Gateway of last resort is not set'
    only_ospf, pid = 'ospf' in parsed.keywords, parsed.args.get('pid')
    entries = []
    for route in table:
        shown = not only_ospf or (route.source == OSPF and pid in (None, route.detail.pid))
        entries.append((_code(route), route.network, _route_text(route, device), shown))
    codes = XE_CODES if session.system.xe else IOS_CODES
    return '\n'.join([codes, '', last_resort, ''] + ios_table(entries))


def _code(route) -> str:
    """C, L, S, O, O IA, O E2...; the default route gets a star: S*, O*E2."""
    code = route.detail.code if route.source == OSPF else CODES[route.source]
    return code[0] + '*' + code[2:] if route.network == DEFAULT_NETWORK else code


def _gateway(route):
    """The next hop the default route names (a static one: as configured)."""
    if route.source == OSPF:
        return route.next_hop
    return route.configured.next_hop if route.configured else None


def _route_text(route, device) -> str:
    if route.source == OSPF:
        since = age((device.clock.now - route.detail.since) // SECOND)
        return (f'[{route.distance}/{route.metric}] via {route.next_hop}, {since}, '
                f'{route.interface}')
    static = route.configured
    if static is None or static.next_hop is None:
        return f'is directly connected, {route.interface}'
    via = f'[{route.distance}/{route.metric}] via {static.next_hop}'
    return via if static.interface is None else f'{via}, {static.interface}'


def _classful(network: IPv4Network) -> IPv4Network | None:
    """The class A, B or C network NETWORK lies in (None: default route, supernet, D or E)."""
    first = network.network_address.packed[0]
    length = 8 if first < 128 else 16 if first < 192 else 24 if first < 224 else None
    if not network.prefixlen or length is None or network.prefixlen < length:
        return None
    return network.supernet(new_prefix=length)


def ios_table(entries) -> list[str]:
    """Routes as IOS lays them out: the subnets of one class A, B or C network under its
    `is subnetted` (one mask: each by its address alone) or `is variably subnetted` line; a
    lone classful network, the default route or a supernet on a line of its own; a second
    path under the first. ENTRIES are (code, network, text, shown): a heading counts every
    route of its network, but only those SHOWN are printed (`show ip route ospf`)."""
    blocks: dict[IPv4Network, list] = {}
    for code, network, rest, shown in entries:
        blocks.setdefault(_classful(network) or network, []).append((network, code, rest, shown))
    lines = []
    for major in sorted(blocks, key=lambda n: (int(n.network_address), n.prefixlen)):
        routes = sorted(blocks[major], key=lambda r: (int(r[0].network_address), r[0].prefixlen))
        if not any(route[3] for route in routes):
            continue
        networks = list(dict.fromkeys(route[0] for route in routes))
        if networks == [major]:
            lines += _entries(routes, 6, str)
            continue
        masks = sorted({network.prefixlen for network in networks})
        if len(masks) == 1:
            lines.append(f'      {major.network_address}/{masks[0]} is subnetted, '
                         f'{len(networks)} subnets')
            lines += _entries(routes, 9, lambda network: str(network.network_address))
        else:
            lines.append(f'      {major} is variably subnetted, {len(networks)} subnets, '
                         f'{len(masks)} masks')
            lines += _entries(routes, 9, str)
    return lines


def _entries(routes, width: int, name) -> list[str]:
    lines = []
    previous = None
    for network, code, rest, shown in routes:
        if not shown:
            continue
        text = name(network)
        if network == previous:
            lines.append(' ' * (width + len(text) + 1) + rest)
        else:
            lines.append(f'{code:<{width}}{text} {rest}')
        previous = network
    return lines


# ---- ARP and MAC tables ----

@command
def show_arp(session, parsed):
    stack = session.device.stack
    now = session.device.clock.now
    rows = []
    for interface in stack.interfaces.values():
        if interface.address is not None and interface.is_up:
            rows.append((interface.address.ip, '-', interface.mac.cisco(), interface.name))
    for entry in stack.arp:
        if entry.mac is None:
            rows.append((entry.ip, '0', 'Incomplete', ''))
        else:
            age = str((now - entry.learned) // (60 * SECOND))
            rows.append((entry.ip, age, entry.mac.cisco(), entry.interface))
    lines = [f'{"Protocol":<10}{"Address":<17}{"Age (min)":<11}{"Hardware Addr":<16}'
             f'{"Type":<7}Interface']
    for ip, age, mac, name in sorted(rows):
        lines.append(f'{"Internet":<10}{str(ip):<17}{age:>8}   {mac:<16}{"ARPA":<7}{name}'.rstrip())
    return '\n'.join(lines)


@command
def clear_arp(session, parsed):
    session.device.stack.arp.clear()


@command
def show_mac_address_table(session, parsed):
    switch = session.device
    rows = []
    if 'dynamic' not in parsed.keywords:
        rows += [f' All    {mac:<18}{"STATIC":<12}CPU' for mac in CPU_MACS]
    for vlan, mac in sorted(switch.mac_table):
        port = switch.lookup(mac, vlan)  # forgets what has aged out
        if port is not None:
            rows.append(f'{vlan:>4}    {mac.cisco():<18}{"DYNAMIC":<12}{short(port)}')
    lines = ['          Mac Address Table', '-' * 43, '',
             f'{"Vlan":<8}{"Mac Address":<18}{"Type":<12}Ports',
             f'{"----":<8}{"-----------":<18}{"--------":<12}-----']
    return '\n'.join(lines + rows + [f'Total Mac Addresses for this criterion: {len(rows)}'])


@command
def clear_mac(session, parsed):
    session.device.mac_table.clear()


# ---- VLANs ----

@command
def show_vlan(session, parsed):
    switch = session.device
    members: dict[int, list[str]] = {}
    for name, settings in switch.switchports.items():
        if switch.mode(name) == 'access':  # trunks are listed by `show interfaces trunk`
            members.setdefault(settings.access_vlan, []).append(short(name))
    lines = [f'{"VLAN":<5}{"Name":<33}{"Status":<10}Ports',
             '---- -------------------------------- --------- -------------------------------']
    for vlan, name in sorted(switch.vlans.items()):
        ports = members.get(vlan, [])
        rows = [', '.join(ports[i:i + 4]) for i in range(0, len(ports), 4)] or ['']
        lines.append(f'{vlan:<5}{name:<33}{"active":<10}{rows[0]}'.rstrip())
        lines += [' ' * 48 + row for row in rows[1:]]
    lines += [f'{vlan:<5}{name:<33}act/unsup' for vlan, name in RESERVED_VLANS.items()]
    if 'brief' in parsed.keywords:
        return '\n'.join(lines)
    lines += ['', 'VLAN Type  SAID       MTU   Parent RingNo BridgeNo Stp  BrdgMode Trans1 Trans2',
              '---- ----- ---------- ----- ------ ------ -------- ---- -------- ------ ------']
    for vlan in sorted(switch.vlans) + sorted(RESERVED_VLANS):
        kind, stp = VLAN_TYPES.get(vlan, ('enet', '-'))
        lines.append(f'{vlan:<5}{kind:<6}{100000 + vlan:<11}{1500:<6}{"-":<7}{"-":<7}{"-":<9}'
                     f'{stp:<5}{"-":<9}{0:<7}0')
    lines += ['', 'Remote SPAN VLANs',
              '-' * 78, '', '',
              'Primary Secondary Type              Ports',
              '------- --------- ----------------- ------------------------------------------']
    return '\n'.join(lines)
