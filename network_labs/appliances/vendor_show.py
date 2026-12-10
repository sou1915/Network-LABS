"""Live 'show' commands for modelled nodes: the running node's Linux state printed in its vendor's format.

observe_guest() and observe_container() turn what a running node reports (the micro-VM agent's read-only
requests, or `ip -j` in a container) into one neutral observation; show() prints it in IOS, FortiOS, Junos
or RouterOS layout. Every value comes from the running Linux node; nothing is invented to fill a vendor
column the node does not have (counters, protocol timers, hardware state).
"""
import ipaddress
import re

from .native_models import port_names
from .guest_startup import learned as bird_route
from .vendor_config import dialect

COMMANDS = {
    'ios': ['show ip interface brief', 'show ip route', 'show vlan brief', 'show ip ospf neighbor', 'show ip ospf interface brief',
            'show access-lists', 'show ip bgp summary', 'show ip bgp'],
    'fortios': ['get system interface', 'get router info routing-table all'],
    'junos': ['show interfaces terse', 'show route', 'show ospf neighbor', 'show bgp summary'],
    'routeros': ['/interface print', '/ip address print', '/ip route print'],
    'eos': ['show ip interface brief', 'show ip route', 'show vlan', 'show ip ospf neighbor', 'show ip ospf interface brief',
            'show ip bgp summary', 'show ip bgp'],
    'vrp': ['display ip interface brief', 'display ip routing-table', 'display vlan', 'display ospf peer brief', 'display bgp peer',
            'display bgp routing-table'],
    'panos': ['show interface all', 'show routing route'],
}
PROMPTS = {'ios': '{}#', 'fortios': '{} #', 'junos': 'admin@{}>', 'routeros': '[admin@{}] >', 'eos': '{}#',
           'vrp': '<{}>', 'panos': 'admin@{}>'}
SWITCH_ONLY = {'show vlan brief', 'show vlan', 'display vlan'}
OSPF_ONLY = {'show ip ospf neighbor', 'show ip ospf interface brief', 'show ospf neighbor', 'display ospf peer brief'}
BGP_ONLY = {'show ip bgp summary', 'show ip bgp', 'show bgp summary', 'display bgp peer', 'display bgp routing-table'}


# ---- observations ----

def observe_guest(query, node):
    """Neutral observation of a micro-VM through its agent; query(operation) returns the reply text."""
    interfaces, current = {}, None
    for line in query('addresses').splitlines():
        header = re.match(r'^\d+: ([^:@]+)(?:@[^:]+)?: <([^>]*)>', line)
        if header:
            current = header[1]
            interfaces[current] = {'port': current, 'up': 'UP' in header[2].split(','), 'addresses': []}
            continue
        fields = line.split()
        if fields[:1] == ['inet'] and current in interfaces:
            interfaces[current]['addresses'].append(str(ipaddress.IPv4Interface(fields[1])))
    bgp = None
    if node.get('bgp'):
        bgp = parse_bgp(query('bgp-show', state='summary'), query('bgp-show', state='routes'))
    ospf = None
    if node.get('ospf'):
        ospf = {'router_id': node['ospf']['router_id'], 'neighbors': parse_neighbors(query('ospf-show', state='neighbors')),
                'metrics': parse_ospf_metrics(query('ospf-show', state='routes'))}
    from .rip import process as rip_process
    rip = parse_rip_metrics(query('rip-show', state='routes')) if rip_process(node) else None
    from . import eigrp as eigrp_module
    eigrp = None
    if eigrp_module.process(node):  # FRR's feasible distances and adjacencies, read in the guest
        eigrp = {'metrics': eigrp_module.parse_topology(query('eigrp-show', state='topology')),
                 'neighbors': eigrp_module.parse_neighbors(query('eigrp-show', state='neighbors')),
                 'asn': eigrp_module.process(node)['asn']}
    routes = []
    for line in query('routes').splitlines():
        fields = line.split()
        if not fields or 'dev' not in fields:
            continue
        network = '0.0.0.0/0' if fields[0] == 'default' else str(ipaddress.IPv4Network(fields[0], strict=False))
        gateway = fields[fields.index('via') + 1] if 'via' in fields else None
        learned = bool(node.get('ospf') or node.get('bgp') or rip is not None or eigrp is not None) and bird_route(fields)
        if learned and gateway is None:
            continue  # BIRD's copy of a connected network: the kernel's own entry is shown
        route = {'network': network, 'gateway': gateway, 'port': fields[fields.index('dev') + 1]}
        if learned and eigrp is not None:
            frr = eigrp['metrics'].get(network)
            gigabit = port_names(node).get(route['port'], '').lower().startswith('gi')
            route.update(protocol='eigrp', metric=eigrp_module.ios_metric(frr, gigabit) if frr else None)
        elif learned and rip is not None:
            route.update(protocol='rip', metric=rip.get(network))
        elif learned and bgp is not None:
            best = bgp['paths'].get(network, {})
            route.update(protocol='bgp', metric=0, path=best.get('path', ''))
        elif learned:
            route.update(protocol='ospf', metric=(ospf or {}).get('metrics', {}).get(network))
        routes.append(route)
    observation = {'node': node['name'], 'interfaces': _declared(node, interfaces), 'routes': routes, 'vlans': None, 'ospf': ospf,
                   'bgp': bgp, 'eigrp': eigrp}
    if node['role'] == 'switch':
        observation['vlans'] = _vlans(node, query('bridge-vlans'))
    return observation


def parse_bgp(summary, table):
    """FRR's 'show ip bgp summary json' and 'show ip bgp json': {asn, router_id, peers, paths}."""
    import json
    unicast = (json.loads(summary or '{}') or {}).get('ipv4Unicast', {})
    peers = [{'address': address, 'remote_as': peer.get('remoteAs'), 'state': peer.get('state', ''),
              'uptime': peer.get('peerUptime', ''), 'received': peer.get('pfxRcd', 0), 'sent': peer.get('pfxSnt', 0),
              'msg_in': peer.get('msgRcvd', 0), 'msg_out': peer.get('msgSent', 0)}
             for address, peer in sorted(unicast.get('peers', {}).items())]
    paths = {}
    for prefix, entries in ((json.loads(table or '{}') or {}).get('routes') or {}).items():
        best = next((e for e in entries if e.get('bestpath')), entries[0] if entries else None)
        if best:
            hop = (best.get('nexthops') or [{}])[0].get('ip', '0.0.0.0')
            paths[prefix] = {'path': best.get('path', ''), 'nexthop': hop, 'local': hop == '0.0.0.0', 'origin': best.get('origin', 'IGP')}
    return {'asn': unicast.get('as'), 'router_id': unicast.get('routerId'), 'peers': peers, 'paths': paths}


def parse_neighbors(text):
    """BIRD 'show ospf neighbors' rows: [{router_id, priority, state, dead, port, address}]."""
    rows = []
    for line in text.splitlines():
        fields = line.split()
        if len(fields) != 6 or not re.fullmatch(r'\d+\.\d+\.\d+\.\d+', fields[0]) or not fields[1].isdigit():
            continue
        state, _, role = fields[2].partition('/')
        rows.append({'router_id': fields[0], 'priority': int(fields[1]), 'state': state, 'role': role,
                     'dead': float(fields[3]), 'port': fields[4], 'address': fields[5]})
    return rows


def parse_rip_metrics(text):
    """BIRD 'show route protocol rip4': {network: hop count as IOS shows it}. BIRD's metric includes the cost of the
    network itself (a neighbour's connected network comes in at 2), IOS counts the routers on the way (1): one less."""
    metrics = {}
    for line in text.splitlines():
        match = re.match(r'^(\d+\.\d+\.\d+\.\d+/\d+)\s+unicast \[rip4[^\]]*\][^(]*\((\d+)/(\d+)', line)
        if match:
            metrics[match[1]] = max(1, int(match[3]) - 1)
    return metrics


def parse_ospf_metrics(text):
    """BIRD 'show route protocol ospf4': {network: OSPF metric}."""
    metrics = {}
    for line in text.splitlines():
        match = re.match(r'^(\d+\.\d+\.\d+\.\d+/\d+)\s+unicast \[ospf4[^\]]*\][^(]*\((\d+)/(\d+)', line)
        if match:
            metrics[match[1]] = int(match[3])
    return metrics


def observe_container(observed, node):
    """Neutral observation of a container from lan.observe()'s `ip -j` addresses and routes."""
    interfaces = {}
    for item in observed['addresses']:
        addresses = [f'{a["local"]}/{a["prefixlen"]}' for a in item.get('addr_info', []) if a.get('family') == 'inet']
        interfaces[item['ifname']] = {'port': item['ifname'], 'up': 'UP' in item.get('flags', []), 'addresses': addresses}
    routes = []
    for route in observed['routes']:
        network = '0.0.0.0/0' if route['dst'] == 'default' else str(ipaddress.IPv4Network(route['dst'], strict=False))
        routes.append({'network': network, 'gateway': route.get('gateway'), 'port': route.get('dev')})
    return {'node': node['name'], 'interfaces': _declared(node, interfaces), 'routes': routes, 'vlans': None}


def _declared(node, interfaces):
    """Declared ports and their subinterfaces, in port order; loopback and bridge devices are not ports."""
    wanted = [*node['interfaces'], *node.get('subinterfaces', {})]
    found = [interfaces.get(port, {'port': port, 'up': False, 'addresses': []}) for port in wanted]
    from .svi import routed
    devices = {held['name']: held['device'] for held in routed(node)}  # a routing switch's SVIs: br0.N in the guest
    for name, policy in (node.get('svis') or {}).items() if node.get('runtime') == 'firecracker' else ():
        # A switch's SVI: up when its address is on the guest bridge (or its br0.N); IOS shows the address even when shut.
        device = interfaces.get(devices.get(name, 'br0'), {'addresses': []})
        found.append({'port': name, 'up': bool(device['addresses']), 'addresses': [policy['address']] if policy.get('address') else []})
    return found


def _vlans(node, listing):
    entries = []
    for line in listing.splitlines():
        fields = line.split()
        if len(fields) >= 2 and fields[0] in node['interfaces'] and fields[1].isdigit():
            entries.append({'port': fields[0], 'vlan': int(fields[1]), 'untagged': 'untagged' in fields[2:]})
    return entries


# ---- formatting ----

def _names(node, full=True):
    names = port_names(node)
    if dialect(node) == 'ios':
        from .vendor_config import ios_name
        names = {port: ios_name(label) for port, label in names.items()}  # IOS writes its ports in full
        names.update({svi: ios_name(svi) for svi in node.get('svis') or {}})  # vlan1 -> Vlan1
    elif dialect(node) == 'vrp' and full:  # GigabitEthernet0/0/1; display vlan keeps GE0/0/1
        from .vendor_config import vrp_name
        names = {port: vrp_name(label) for port, label in names.items()}

    def name(port):
        parent, dot, vid = (port or '').partition('.')
        return names.get(parent, parent) + dot + vid if parent in names else (port or '')
    return name


def _connected(observation):
    """(network, address, port) for each address on a working port (a shut port keeps its address, not its route)."""
    found = []
    for interface in observation['interfaces']:
        for address in interface['addresses'] if interface['up'] else []:
            value = ipaddress.IPv4Interface(address)
            found.append((str(value.network), str(value.ip), interface['port']))
    return found


def _static(observation):
    return [r for r in observation['routes'] if r['gateway'] and r.get('protocol') not in ('ospf', 'bgp', 'rip', 'eigrp')]


def _rip(observation):
    return [r for r in observation['routes'] if r.get('protocol') == 'rip']


def _eigrp(observation):
    return [r for r in observation['routes'] if r.get('protocol') == 'eigrp']


def _ospf(observation):
    return [r for r in observation['routes'] if r.get('protocol') == 'ospf']


def _bgp(observation):
    return [r for r in observation['routes'] if r.get('protocol') == 'bgp']


def _metric(route):
    return route['metric'] if route.get('metric') is not None else '?'


def show(node, observation, command):
    """Vendor output for one command; ValueError lists the supported commands for anything else."""
    syntax = dialect(node)
    if syntax is None:
        raise ValueError('Pas de commandes constructeur pour ce nœud.')
    wanted = ' '.join(command.split()).lower()
    for known in COMMANDS[syntax]:
        if wanted == known or (syntax != 'panos' and _abbreviates(wanted, known)):  # PAN-OS wants whole words
            if known in SWITCH_ONLY and observation.get('vlans') is None:
                raise ValueError(known + ' : uniquement sur un switch.')
            if known in OSPF_ONLY and not observation.get('ospf'):
                raise ValueError(known + ' : OSPF n’est pas configuré sur ce routeur micro-VM.')
            if known in BGP_ONLY and not observation.get('bgp'):
                raise ValueError(known + ' : BGP n’est pas configuré sur ce routeur micro-VM.')
            return FORMATS[syntax, known](node, observation, _names(node))
    raise ValueError('Commandes disponibles : ' + ', '.join(COMMANDS[syntax]) + '.')


def _abbreviates(wanted, known):
    """The start of each word: 'sh ip int br' for 'show ip interface brief', '/ip ad pr', 'get sys int'."""
    words, full = wanted.split(), known.split()
    return len(words) == len(full) and all(target.startswith(word) for word, target in zip(words, full))


def _ios_brief(node, observation, name):
    lines = [f'{"Interface":<23}{"IP-Address":<16}OK? Method {"Status":<22}Protocol']
    for interface in observation['interfaces']:
        address = interface['addresses'][0].split('/')[0] if interface['addresses'] else 'unassigned'
        method = 'manual' if interface['addresses'] else 'unset'
        state = 'up' if interface['up'] else 'down'
        shut = interface['port'] in (node.get('shutdown') or [])
        status, protocol = ('administratively down', 'down') if shut else (state, state)
        lines.append(f'{name(interface["port"]):<23}{address:<16}YES {method:<6} {status:<22}{protocol}')
    return '\n'.join(lines)


def _ios_route(node, observation, name):
    from .svi import management, routing
    if node.get('role') == 'switch' and node.get('runtime') == 'firecracker' and not routing(node):
        svi = management(node)  # a Layer 2 switch (or a Layer 3 one before « ip routing ») has no routing table
        gateway = svi['gateway'] if svi else None
        return '\n'.join([f'Default gateway is {gateway}' if gateway else 'Default gateway is not set', '',
                          'Host               Gateway           Last Use    Total Uses  Interface', 'ICMP redirect cache is empty'])
    lines = [IOS_CODES, '']
    default = next((r for r in observation['routes'] if r['network'] == '0.0.0.0/0'), None)
    lines.append(f'Gateway of last resort is {default["gateway"] or "0.0.0.0"} to network 0.0.0.0' if default
                 else 'Gateway of last resort is not set')
    lines.append('')
    entries = []  # (code, network, what follows it), laid out by ios_table
    for route in _static(observation):  # through a next hop: IOS names no port (it resolves the next hop)
        entries.append(('S*' if route['network'] == '0.0.0.0/0' else 'S', route['network'], f'[1/0] via {route["gateway"]}'))
    connected = {network for network, _, _ in _connected(observation)}
    for route in observation['routes']:  # « ip route NET MASK PORT »: no next hop, IOS calls it directly connected
        if not route['gateway'] and not route.get('protocol') and route['network'] not in connected:
            entries.append(('S*' if route['network'] == '0.0.0.0/0' else 'S', route['network'],
                            f'is directly connected, {name(route["port"])}'))
    for code, distance, found in (('R', 120, _rip), ('D', 90, _eigrp), ('O', 110, _ospf)):
        entries += [(code, route['network'], f'[{distance}/{_metric(route)}] via {route["gateway"]}, {name(route["port"])}')
                    for route in found(observation)]
    entries += [('B', route['network'], f'[20/0] via {route["gateway"]}, {name(route["port"])}') for route in _bgp(observation)]
    for network, address, port in _connected(observation):
        entries.append(('C', network, f'is directly connected, {name(port)}'))
        entries.append(('L', f'{address}/32', f'is directly connected, {name(port)}'))
    return '\n'.join(lines + ios_table(entries))


IOS_CODES = '\n'.join([
    'Codes: L - local, C - connected, S - static, R - RIP, M - mobile, B - BGP',
    '       D - EIGRP, EX - EIGRP external, O - OSPF, IA - OSPF inter area',
    '       N1 - OSPF NSSA external type 1, N2 - OSPF NSSA external type 2',
    '       E1 - OSPF external type 1, E2 - OSPF external type 2, E - EGP',
    '       i - IS-IS, L1 - IS-IS level-1, L2 - IS-IS level-2, ia - IS-IS inter area',
    '       * - candidate default, U - per-user static route, o - ODR',
    '       P - periodic downloaded static route'])


def _classful(network):
    """The class A, B or C network NETWORK is a subnet of (None for the default route, a supernet or class D/E)."""
    first = network.network_address.packed[0]
    length = 8 if first < 128 else 16 if first < 192 else 24 if first < 224 else None
    if not network.prefixlen or length is None or network.prefixlen < length:
        return None
    return network.supernet(new_prefix=length)


def ios_table(entries):
    """The routes as IOS lays them out: by network address; the subnets of one class A, B or C network under its
    « is subnetted » (one mask) or « is variably subnetted » line; a lone classful network, the default route or a
    supernet on a line of its own."""
    blocks = {}  # (address, length) -> [(network, code, rest)]
    for code, network, rest in entries:
        network = ipaddress.IPv4Network(network, strict=False)
        major = _classful(network) or network
        blocks.setdefault((int(major.network_address), major.prefixlen, str(major)), []).append((network, code, rest))
    lines = []
    for (_, _, major), routes in sorted(blocks.items()):
        routes.sort(key=lambda item: (int(item[0].network_address), item[0].prefixlen))
        if len(routes) == 1 and str(routes[0][0]) == major:
            network, code, rest = routes[0]
            lines.append(f'{code:<6}{network} {rest}')
            continue
        masks = sorted({network.prefixlen for network, _, _ in routes})
        address = major.split('/')[0]
        if len(masks) == 1:
            lines.append(f'      {address}/{masks[0]} is subnetted, {len(routes)} subnets')
        else:
            lines.append(f'      {major} is variably subnetted, {len(routes)} subnets, {len(masks)} masks')
        lines += [f'{code:<9}{network} {rest}' for network, code, rest in routes]
    return lines


def _ios_vlan(node, observation, name):
    tagged = {e['port'] for e in observation['vlans'] if not e['untagged']}
    members = {}
    for entry in observation['vlans']:
        if entry['untagged'] and entry['port'] not in tagged:
            members.setdefault(entry['vlan'], []).append(name(entry['port']))
    # As IOS: short port names, four per line; trunk ports are not listed (show interfaces trunk lists them).
    from .ios_store import vlan_name
    from .vendor_config import ios_short
    lines = [f'{"VLAN":<5}{"Name":<33}{"Status":<10}Ports', f'{"-" * 4} {"-" * 32} {"-" * 9} {"-" * 31}']
    for vid in sorted({*members, *(e['vlan'] for e in observation['vlans']), *(node.get('vlans') or [])}):
        label = vlan_name(node, vid) or ('default' if vid == 1 else f'VLAN{vid:04d}')
        ports = [ios_short(p) for p in members.get(vid, [])]
        rows = [', '.join(ports[i:i + 4]) for i in range(0, len(ports), 4)] or ['']
        lines.append(f'{vid:<5}{label:<33}{"active":<10}' + rows[0])
        lines += [' ' * 48 + row for row in rows[1:]]
    lines += [f'{vid:<5}{label:<33}act/unsup' for vid, label in
              ((1002, 'fddi-default'), (1003, 'token-ring-default'), (1004, 'fddinet-default'), (1005, 'trnet-default'))]
    return '\n'.join(line.rstrip() for line in lines)


def _forti_interfaces(node, observation, name):
    lines = []
    for interface in observation['interfaces']:
        address = ipaddress.IPv4Interface(interface['addresses'][0]) if interface['addresses'] else None
        ip = f'{address.ip} {address.netmask}' if address else '0.0.0.0 0.0.0.0'
        lines += [f'== [ {name(interface["port"])} ]',
                  f'name: {name(interface["port"])}   mode: static    ip: {ip}   status: {"up" if interface["up"] else "down"}']
    return '\n'.join(lines)


FORTI_CODES = '\n'.join([
    'Codes: K - kernel, C - connected, S - static, R - RIP, B - BGP',
    '       O - OSPF, IA - OSPF inter area',
    '       N1 - OSPF NSSA external type 1, N2 - OSPF NSSA external type 2',
    '       E1 - OSPF external type 1, E2 - OSPF external type 2',
    '       i - IS-IS, L1 - IS-IS level-1, L2 - IS-IS level-2, ia - IS-IS inter area',
    '       * - candidate default'])


def _by_network(entries):
    """Routes in the order a routing table lists them: by network address, then by mask."""
    return sorted(entries, key=lambda entry: (int(ipaddress.IPv4Network(entry[1]).network_address),
                                              ipaddress.IPv4Network(entry[1]).prefixlen))


def _forti_routes(node, observation, name):
    """« get router info routing-table all »: FortiOS 7's legend, its VRF line and the routes by network (a static route
    ends with its priority and weight)."""
    entries = [('S*' if r['network'] == '0.0.0.0/0' else 'S', r['network'], f'[10/0] via {r["gateway"]}, {name(r["port"])}, [1/0]')
               for r in _static(observation)]
    entries += [('C', network, f'is directly connected, {name(port)}') for network, _, port in _connected(observation)]
    return '\n'.join([FORTI_CODES, '', 'Routing table for VRF=0'] + [f'{code:<8}{network} {rest}' for code, network, rest in
                                                                   _by_network(entries)])


def _unit(name, port):
    """A Junos logical interface: a port's unit 0 (xe-0/0/0.0), a VLAN subinterface's own unit (xe-0/0/0.10)."""
    return name(port) if '.' in port else name(port) + '.0'


def _junos_terse(node, observation, name):
    """« show interfaces terse »: each port, then its logical units (unit 0, or each VLAN subinterface's own unit) with
    their addresses; a port shut from the GUI is down in Admin too (its unit stays up, as on Junos)."""
    lines = [f'{"Interface":<24}{"Admin":<6}{"Link":<5}{"Proto":<9}{"Local":<22}Remote']
    interfaces = observation['interfaces']
    for interface in [i for i in interfaces if '.' not in i['port']]:
        port, state = interface['port'], 'up' if interface['up'] else 'down'
        admin = 'down' if port in (node.get('shutdown') or []) else 'up'
        lines.append(f'{name(port):<24}{admin:<6}{state}')
        lines += [f'{name(port) + ".0":<24}{"up":<6}{state:<5}{"inet":<9}{address}' for address in interface['addresses']]
        units = sorted((i for i in interfaces if i['port'].partition('.')[0] == port and '.' in i['port']),
                       key=lambda unit: int(unit['port'].partition('.')[2]))
        for unit in units:
            link = 'up' if unit['up'] else 'down'
            lines += [(f'{name(unit["port"]):<24}{"up":<6}{link:<5}' + (f'{"inet":<9}{address}' if address else '')).rstrip()
                      for address in unit['addresses'] or [None]]
    return '\n'.join(lines)


def _junos_route(node, observation, name):
    entries = []
    for network, address, port in _connected(observation):
        entries += [(network, '*[Direct/0]', f'>  via {_unit(name, port)}'),
                    (f'{address}/32', '*[Local/0]', f'   Local via {_unit(name, port)}')]
    for route in _static(observation):
        entries.append((route['network'], '*[Static/5]', f'>  to {route["gateway"]} via {_unit(name, route["port"])}'))
    for route in _ospf(observation):
        entries.append((route['network'], f'*[OSPF/10] metric {_metric(route)}',
                        f'>  to {route["gateway"]} via {_unit(name, route["port"])}'))
    for route in _bgp(observation):
        entries.append((route['network'], f'*[BGP/170] AS path: {route.get("path") or ""} I',
                        f'>  to {route["gateway"]} via {_unit(name, route["port"])}'))
    entries.sort(key=lambda entry: ipaddress.IPv4Network(entry[0]))
    lines = [f'inet.0: {len(entries)} destinations, {len(entries)} routes ({len(entries)} active, 0 holddown, 0 hidden)',
             '+ = Active Route, - = Last Active, * = Both', '']
    for network, kind, via in entries:
        lines += [f'{network:<19}{kind}', f'{"":<20}{via}']
    return '\n'.join(lines)


def _ros_interfaces(node, observation, name):
    lines = ['Flags: D - dynamic, X - disabled, R - running', f' #     {"NAME":<20}TYPE']
    for index, interface in enumerate(observation['interfaces']):
        kind = 'vlan' if '.' in interface['port'] else 'ether'
        lines.append(f'{index:>2}  {"R" if interface["up"] else " "}  {name(interface["port"]):<20}{kind}')
    return '\n'.join(lines)


def _ros_addresses(node, observation, name):
    lines = ['Flags: X - disabled, I - invalid, D - dynamic', f' #   {"ADDRESS":<19}{"NETWORK":<16}INTERFACE']
    for index, (network, address, port) in enumerate(_connected(observation)):
        prefix = network.split('/')[1]
        lines.append(f'{index:>2}   {address + "/" + prefix:<19}{network.split("/")[0]:<16}{name(port)}')
    return '\n'.join(lines)


def _ros_routes(node, observation, name):
    """« /ip route print »: every active route by destination, the ones OSPF and BGP learned too (ADo, ADb)."""
    lines = ['Flags: X - disabled, A - active, D - dynamic, C - connect, S - static, r - rip, b - bgp, o - ospf, m - mme, '
             'B - blackhole, U - unreachable, P - prohibit',
             f' #      {"DST-ADDRESS":<19}{"PREF-SRC":<16}{"GATEWAY":<19}DISTANCE']
    rows = [('ADC', network, address, name(port), 0) for network, address, port in _connected(observation)]
    rows += [('A S', r['network'], '', r['gateway'], 1) for r in _static(observation)]
    for flags, distance, found in (('ADr', 120, _rip), ('ADo', 110, _ospf), ('ADb', 20, _bgp)):
        rows += [(flags, r['network'], '', r['gateway'], distance) for r in found(observation)]
    for index, (flags, network, source, gateway, distance) in enumerate(_by_network(rows)):
        lines.append(f'{index:>2} {flags:<4} {network:<19}{source:<16}{gateway:<19}{distance:>8}')
    return '\n'.join(lines)


def _eos_brief(node, observation, name):
    lines = [f'{"Interface":<16}{"IP Address":<20}{"Status":<12}{"Protocol":<10}MTU',
             f'{"-" * 15} {"-" * 19} {"-" * 11} {"-" * 9} {"-" * 5}']
    for interface in observation['interfaces']:
        if not interface['addresses']:
            continue
        state = 'up' if interface['up'] else 'down'
        lines.append(f'{name(interface["port"]):<16}{interface["addresses"][0]:<20}{state:<12}{state:<10}1500')
    return '\n'.join(lines)


EOS_CODES = '\n'.join([
    'Codes: C - connected, S - static, K - kernel,',
    '       O - OSPF, IA - OSPF inter area, E1 - OSPF external type 1,',
    '       E2 - OSPF external type 2, N1 - OSPF NSSA external type 1,',
    '       N2 - OSPF NSSA external type2, B - Other BGP Routes,',
    '       B I - iBGP, B E - eBGP, R - RIP, I L1 - IS-IS level 1,',
    '       I L2 - IS-IS level 2, O3 - OSPFv3, A B - BGP Aggregate,',
    '       A O - OSPF Summary, NG - Nexthop Group Static Route,',
    '       V - VXLAN Control Service, M - Martian,',
    '       DH - DHCP client installed default route,',
    '       DP - Dynamic Policy Route, L - VRF Leaked'])


def _eos_route(node, observation, name):
    """« show ip route »: the default route under « Gateway of last resort: », the others by network, as EOS 4.2x."""
    entries = [('S', r['network'], f'[1/0] via {r["gateway"]}, {name(r["port"])}') for r in _static(observation)]
    entries += [('O', r['network'], f'[110/{_metric(r)}] via {r["gateway"]}, {name(r["port"])}') for r in _ospf(observation)]
    entries += [('B E', r['network'], f'[200/0] via {r["gateway"]}, {name(r["port"])}') for r in _bgp(observation)]
    entries += [('C', network, f'is directly connected, {name(port)}') for network, _, port in _connected(observation)]
    rows = [(network, f' {code:<9}{network} {rest}') for code, network, rest in _by_network(entries)]
    default = [row for network, row in rows if network == '0.0.0.0/0']
    lines = ['VRF: default', EOS_CODES, '']
    lines += ['Gateway of last resort:', *default, ''] if default else ['Gateway of last resort is not set', '']
    return '\n'.join(lines + [row for network, row in rows if network != '0.0.0.0/0'])


def _vlan_members(observation, name):
    tagged = {e['port'] for e in observation['vlans'] if not e['untagged']}
    members = {}
    for entry in observation['vlans']:
        if entry['untagged'] and entry['port'] not in tagged:
            members.setdefault(entry['vlan'], []).append(name(entry['port']))
        elif not entry['untagged']:
            members.setdefault(entry['vlan'], [])
    return members, tagged


def _eos_vlan(node, observation, name):
    members, tagged = _vlan_members(observation, name)
    lines = [f'{"VLAN":<5}{"Name":<33}{"Status":<10}Ports', f'{"-" * 4} {"-" * 32} {"-" * 9} {"-" * 24}']
    for vid in sorted(members):
        ports = members[vid] + [name(p) for p in sorted(tagged) if any(e['port'] == p and e['vlan'] == vid for e in observation['vlans'])]
        lines.append(f'{vid:<5}{"default" if vid == 1 else f"VLAN{vid:04d}":<33}{"active":<10}' + ', '.join(ports))
    return '\n'.join(lines)


def _vrp_brief(node, observation, name):
    """With VRP's legend and counts; a port shut by « shutdown » reads *down."""
    up = sum(1 for interface in observation['interfaces'] if interface['up'])
    down = len(observation['interfaces']) - up
    lines = ['*down: administratively down', '^down: standby', '(l): loopback', '(s): spoofing']
    lines += [f'The number of interface that is {state} in {layer} is {count}'
              for layer in ('Physical', 'Protocol') for state, count in (('UP', up), ('DOWN', down))]
    lines += ['', f'{"Interface":<34}{"IP Address/Mask":<21}{"Physical":<11}Protocol']
    for interface in observation['interfaces']:
        address = interface['addresses'][0] if interface['addresses'] else 'unassigned'
        state = 'up' if interface['up'] else 'down'
        physical = '*down' if interface['port'] in (node.get('shutdown') or []) else state
        lines.append(f'{name(interface["port"]):<34}{address:<21}{physical:<11}{state}')
    return '\n'.join(lines)


def _vrp_route(node, observation, name):
    rows = [(network, 'Direct', 0, 0, address, port) for network, address, port in _connected(observation)]
    rows += [(r['network'], 'Static', 60, 0, r['gateway'], r['port']) for r in _static(observation)]
    rows += [(r['network'], 'OSPF', 10, _metric(r), r['gateway'], r['port']) for r in _ospf(observation)]
    rows += [(r['network'], 'RIP', 100, _metric(r), r['gateway'], r['port']) for r in _rip(observation)]
    rows += [(r['network'], 'EBGP', 255, 0, r['gateway'], r['port']) for r in _bgp(observation)]
    rows.sort(key=lambda row: ipaddress.IPv4Network(row[0]))
    lines = ['Route Flags: R - relay, D - download to fib', '-' * 62, 'Routing Tables: Public',
             f'         Destinations : {len(rows)}        Routes : {len(rows)}', '',
             f'{"Destination/Mask":<20}{"Proto":<8}{"Pre":<5}{"Cost":<6}{"Flags":<6}{"NextHop":<16}Interface']
    for network, proto, preference, cost, hop, port in rows:
        flags = 'D' if proto == 'Direct' else 'RD'
        lines.append(f'{network:<20}{proto:<8}{preference:<5}{cost:<6}{flags:<6}{hop:<16}{name(port)}')
    return '\n'.join(lines)


def _vrp_vlan(node, observation, name):
    """As an S-series switch prints it: each VLAN's untagged ports, then its tagged ones, four to a line, (U) or (D) as the
    port is (a trunk's PVID VLAN is untagged on it); display vlan abbreviates the ports: GE0/0/1."""
    name = _names(node, full=False)
    up = {interface['port']: interface['up'] for interface in observation['interfaces']}
    for bond, channel in (node.get('port_channels') or {}).items():  # an Eth-Trunk is up while one of its links is
        up.setdefault(bond, any(up.get(member) for member in channel['members']))
    order = list(node['interfaces']) + sorted(node.get('port_channels') or {}, key=lambda bond: int(bond[4:]))  # Eth-Trunks last
    vlans = {vid: ([], []) for vid in {1, *(node.get('vlans') or [])}}
    for entry in sorted(observation['vlans'], key=lambda entry: order.index(entry['port'])):
        vlans.setdefault(entry['vlan'], ([], []))[0 if entry['untagged'] else 1].append(entry['port'])
    rule = '-' * 80
    lines = [f'The total number of vlans is : {len(vlans)}', rule,
             'U: Up;         D: Down;         TG: Tagged;         UT: Untagged;',
             'MP: Vlan-mapping;               ST: Vlan-stacking;', '#: ProtocolTransparent-vlan;    *: Management-vlan;', rule, '',
             'VID  Type    Ports', rule]
    for vid in sorted(vlans):
        head = f'{vid:<5}{"common":<8}'
        for tag, ports in zip(('UT:', 'TG:'), vlans[vid]):
            cells = [f'{name(port) + ("(U)" if up.get(port) else "(D)"):<16}' for port in ports]
            for start in range(0, len(cells), 4):
                lines.append((head + (tag if start == 0 else '   ') + ''.join(cells[start:start + 4])).rstrip())
                head = ' ' * 13
        if head != ' ' * 13:  # a VLAN without ports
            lines.append(head.rstrip())
    from .vendor_vrp import vlan_descriptions
    described = vlan_descriptions(node)  # « description » in the VLAN's view, VRP's « VLAN 0010 » otherwise
    lines += ['', 'VID  Status  Property      MAC-LRN Statistics Description', rule]
    lines += [f'{vid:<5}{"enable":<8}{"default":<14}{"enable":<8}{"disable":<11}{described.get(vid, f"VLAN {vid:04d}")}'
              for vid in sorted(vlans)]
    return '\n'.join(lines)


def _panos_interfaces(node, observation, name):
    lines = [f'{"name":<20}{"id":<6}{"speed/duplex/state":<24}mac address', '-' * 70]
    for index, interface in enumerate(observation['interfaces'], 16):
        state = 'up' if interface['up'] else 'down'
        lines.append(f'{name(interface["port"]):<20}{index:<6}{"ukn/ukn/" + state:<24}(non observée)')
    lines += ['', f'{"name":<20}{"id":<6}{"vsys":<6}{"zone":<20}address', '-' * 70]
    from .vendor_config import _zone
    for index, interface in enumerate(observation['interfaces'], 16):
        address = interface['addresses'][0] if interface['addresses'] else 'N/A'
        lines.append(f'{name(interface["port"]):<20}{index:<6}{"1":<6}{_zone(name(interface["port"])):<20}{address}')
    return '\n'.join(lines)


def _panos_route(node, observation, name):
    lines = ['flags: A:active, C:connect, S:static', '', 'VIRTUAL ROUTER: default (id 1)', '  ==========',
             f'{"destination":<20}{"nexthop":<17}{"metric":<8}{"flags":<7}interface']
    rows = [(network, address, 0, 'A C', port) for network, address, port in _connected(observation)]
    rows += [(r['network'], r['gateway'], 10, 'A S', r['port']) for r in _static(observation)]
    for network, hop, metric, flags, port in sorted(rows, key=lambda row: ipaddress.IPv4Network(row[0])):
        lines.append(f'{network:<20}{hop:<17}{metric:<8}{flags:<7}{name(port)}')
    lines.append(f'total routes shown: {len(rows)}')
    return '\n'.join(lines)


def _seconds(value):
    whole = int(value)
    return f'{whole // 3600:02d}:{whole % 3600 // 60:02d}:{whole % 60:02d}'


def _ios_neighbors(node, observation, name):
    """Neighbors as the guest's BIRD reports them; a point-to-point link has no DR: « FULL/  - » and priority 0, as IOS
    prints them. Two DROTHERs stay at 2WAY."""
    lines = ['', f'{"Neighbor ID":<16}{"Pri":>3}   {"State":<16}{"Dead Time":<12}{"Address":<16}Interface']
    for row in observation['ospf']['neighbors']:
        role = {'PtP': '-', 'DR': 'DR', 'BDR': 'BDR', 'Other': 'DROTHER'}.get(row['role'], row['role'] or '-')
        state = row['state'].upper().replace('-', '') + ('/  -' if role == '-' else '/' + role)
        priority = 0 if role == '-' else row['priority']
        lines.append(f'{row["router_id"]:<16}{priority:>3}   {state:<16}{_seconds(row["dead"]):<12}{row["address"]:<16}'
                     f'{name(row["port"])}')
    return '\n'.join(lines)


def _ospf_ports(node, observation):
    """Each port OSPF runs on, as (port, address, cost, state, full neighbours, neighbours). The state is P2P, DR, BDR,
    DROTHER, or DOWN when shut; on a broadcast segment the election is the usual one: highest priority, then router ID."""
    from .ospf import enabled_interfaces, routed_addresses
    policy, addresses = node['ospf'], routed_addresses(node)
    down = set(node.get('shutdown') or [])
    for port, value in enabled_interfaces(node).items():
        rows = [] if port in down else [row for row in observation['ospf']['neighbors'] if row['port'] == port]
        full = sum(1 for row in rows if row['state'].lower() == 'full')
        if port in down:
            state = 'DOWN'
        elif value['network_type'] == 'point-to-point':
            state = 'P2P'
        else:
            me = (value['priority'], int(ipaddress.IPv4Address(policy['router_id'])))
            ranked = sorted([me] + [(int(row['priority']), int(ipaddress.IPv4Address(row['router_id']))) for row in rows],
                            reverse=True)
            ranked = [entry for entry in ranked if entry[0] > 0]  # priority 0 never stands
            state = 'DR' if ranked[:1] == [me] else 'BDR' if ranked[1:2] == [me] else 'DROTHER'
        yield port, addresses[port], value['cost'], state, full, len(rows)


def _ios_ospf_brief(node, observation, name):
    """IOS layout: process, area, address, cost, state and full/total neighbours, with short port names."""
    from .vendor_config import ios_short
    lines = [f'{"Interface":<13}{"PID":<6}{"Area":<16}{"IP Address/Mask":<19}{"Cost":<6}{"State":<6}Nbrs F/C']
    for port, address, cost, state, full, total in _ospf_ports(node, observation):
        label = name(port)
        label = 'Vl' + label[4:] if label.startswith('Vlan') else ios_short(label)
        lines.append(f'{label:<13}{node["ospf"]["process_id"]:<6}{"0":<16}{address:<19}{cost:<6}{state:<6}{full}/{total}')
    return '\n'.join(lines)


def _eos_ospf_brief(node, observation, name):
    """EOS layout: instance, VRF, dotted area, address, cost, state and the neighbour count."""
    lines = [f'   {"Interface":<17}{"Instance":<9}{"VRF":<11}{"Area":<16}{"IP Address":<19}{"Cost":<6}{"State":<11}Nbrs']
    for port, address, cost, state, full, total in _ospf_ports(node, observation):
        lines.append(f'   {name(port):<17}{node["ospf"]["process_id"]:<9}{"default":<11}{"0.0.0.0":<16}{address:<19}{cost:<6}'
                     f'{state:<11}{total}')
    return '\n'.join(lines)


def _junos_neighbors(node, observation, name):
    lines = [f'{"Address":<17}{"Interface":<23}{"State":<10}{"ID":<17}{"Pri":>3}  Dead']
    for row in observation['ospf']['neighbors']:
        lines.append(f'{row["address"]:<17}{_unit(name, row["port"]):<23}{row["state"].replace("-", ""):<10}{row["router_id"]:<17}'
                     f'{row["priority"]:>3}'
                     f'{int(row["dead"]):>6}')
    return '\n'.join(lines)


def _vrp_peers(node, observation, name):
    lines = ['', f'\t OSPF Process {node["ospf"]["process_id"]} with Router ID {observation["ospf"]["router_id"]}',
             '\t\t  Peer Statistic Information', ' ' + '-' * 76,
             f' {"Area Id":<17}{"Interface":<33}{"Neighbor id":<17}State']
    for row in observation['ospf']['neighbors']:
        lines.append(f' {"0.0.0.0":<17}{name(row["port"]):<33}{row["router_id"]:<17}{row["state"]}')
    return '\n'.join(lines + [' ' + '-' * 76])


def _ios_access_lists(node, observation, name):
    """The lists the node runs (the guest's forward chain is read back at start and on each change); no hit counters."""
    from .vendor_config import _acl_address
    lines = []
    for list_name, entries in sorted((node.get('acls') or {}).items()):
        bound = [name(p) for p, n in sorted((node.get('acl_ports') or {}).items()) if n == list_name]
        lines.append(f'Extended IP access list {list_name}' + (f'    (in : {", ".join(bound)})' if bound else '    (non appliquée)'))
        for index, entry in enumerate(entries, 1):
            port = f' eq {entry["dport"]}' if 'dport' in entry else ''
            lines.append(f'    {index * 10} {entry["action"]} {entry["protocol"]} {_acl_address(entry["source"])} '
                         f'{_acl_address(entry["destination"])}{port}')
    return '\n'.join(lines) or 'Aucune liste d’accès.'


def _ios_bgp_summary(node, observation, name):
    bgp = observation['bgp']
    lines = [f'BGP router identifier {bgp["router_id"]}, local AS number {bgp["asn"]}', '',
             f'{"Neighbor":<16}{"V":<4}{"AS":>10} {"MsgRcvd":>8} {"MsgSent":>8} {"Up/Down":>9}  State/PfxRcd']
    for peer in bgp['peers']:
        state = str(peer['received']) if peer['state'] == 'Established' else peer['state']
        lines.append(f'{peer["address"]:<16}{"4":<4}{peer["remote_as"]:>10} {peer["msg_in"]:>8} {peer["msg_out"]:>8} '
                     f'{peer["uptime"] or "never":>9}  {state}')
    return '\n'.join(lines)


def _ios_bgp_table(node, observation, name):
    bgp = observation['bgp']
    lines = [f'BGP table version is {len(bgp["paths"])}, local router ID is {bgp["router_id"]}',
             'Status codes: * valid, > best', 'Origin codes: i - IGP, e - EGP, ? - incomplete', '',
             f'     {"Network":<20}{"Next Hop":<20}Path']
    for prefix, best in sorted(bgp['paths'].items(), key=lambda item: ipaddress.IPv4Network(item[0])):
        origin = {'IGP': 'i', 'EGP': 'e'}.get(best['origin'], '?')
        lines.append(f' *>  {prefix:<20}{best["nexthop"]:<20}{(best["path"] + " ") if best["path"] else ""}{origin}')
    return '\n'.join(lines)


def _junos_bgp_summary(node, observation, name):
    bgp = observation['bgp']
    up = sum(1 for p in bgp['peers'] if p['state'] == 'Established')
    lines = [f'Groups: 1 Peers: {len(bgp["peers"])} Down peers: {len(bgp["peers"]) - up}',
             f'{"Peer":<20}{"AS":>10}{"InPkt":>8}{"OutPkt":>8}  {"Last Up/Dwn":<12}State|#Active/Received/Accepted']
    for peer in bgp['peers']:
        state = (f'Establ\n  inet.0: {peer["received"]}/{peer["received"]}/{peer["received"]}' if peer['state'] == 'Established'
                 else peer['state'])
        lines.append(f'{peer["address"]:<20}{peer["remote_as"]:>10}{peer["msg_in"]:>8}{peer["msg_out"]:>8}  {peer["uptime"]:<12}{state}')
    return '\n'.join(lines)


def _vrp_bgp_peer(node, observation, name):
    bgp = observation['bgp']
    up = sum(1 for p in bgp['peers'] if p['state'] == 'Established')
    lines = ['', f' BGP local router ID : {bgp["router_id"]}', f' Local AS number : {bgp["asn"]}',
             f' Total number of peers : {len(bgp["peers"])}\t\t Peers in established state : {up}', '',
             f'  {"Peer":<16}{"V":<4}{"AS":>10}{"MsgRcvd":>9}{"MsgSent":>9}  {"Up/Down":<10}{"State":<13}PrefRcv']
    for peer in bgp['peers']:
        lines.append(f'  {peer["address"]:<16}{"4":<4}{peer["remote_as"]:>10}{peer["msg_in"]:>9}{peer["msg_out"]:>9}  '
                     f'{peer["uptime"]:<10}{peer["state"]:<13}{peer["received"]}')
    return '\n'.join(lines)


def _vrp_bgp_table(node, observation, name):
    bgp = observation['bgp']
    lines = ['', f' BGP Local router ID is {bgp["router_id"]}', ' Status codes: * - valid, > - best', '',
             f' Total Number of Routes: {len(bgp["paths"])}', f'      {"Network":<20}{"NextHop":<18}Path/Ogn']
    for prefix, best in sorted(bgp['paths'].items(), key=lambda item: ipaddress.IPv4Network(item[0])):
        origin = {'IGP': 'i', 'EGP': 'e'}.get(best['origin'], '?')
        lines.append(f' *>   {prefix:<20}{best["nexthop"]:<18}{(best["path"] + " ") if best["path"] else ""}{origin}')
    return '\n'.join(lines)


FORMATS = {
    ('ios', 'show ip bgp summary'): _ios_bgp_summary, ('ios', 'show ip bgp'): _ios_bgp_table,
    ('eos', 'show ip bgp summary'): _ios_bgp_summary, ('eos', 'show ip bgp'): _ios_bgp_table,
    ('junos', 'show bgp summary'): _junos_bgp_summary,
    ('vrp', 'display bgp peer'): _vrp_bgp_peer, ('vrp', 'display bgp routing-table'): _vrp_bgp_table,
    ('ios', 'show access-lists'): _ios_access_lists,
    ('ios', 'show ip ospf neighbor'): _ios_neighbors, ('eos', 'show ip ospf neighbor'): _ios_neighbors,
    ('ios', 'show ip ospf interface brief'): _ios_ospf_brief, ('eos', 'show ip ospf interface brief'): _eos_ospf_brief,
    ('junos', 'show ospf neighbor'): _junos_neighbors, ('vrp', 'display ospf peer brief'): _vrp_peers,
    ('ios', 'show ip interface brief'): _ios_brief, ('ios', 'show ip route'): _ios_route, ('ios', 'show vlan brief'): _ios_vlan,
    ('fortios', 'get system interface'): _forti_interfaces, ('fortios', 'get router info routing-table all'): _forti_routes,
    ('junos', 'show interfaces terse'): _junos_terse, ('junos', 'show route'): _junos_route,
    ('routeros', '/interface print'): _ros_interfaces, ('routeros', '/ip address print'): _ros_addresses,
    ('routeros', '/ip route print'): _ros_routes,
    ('eos', 'show ip interface brief'): _eos_brief, ('eos', 'show ip route'): _eos_route, ('eos', 'show vlan'): _eos_vlan,
    ('vrp', 'display ip interface brief'): _vrp_brief, ('vrp', 'display ip routing-table'): _vrp_route,
    ('vrp', 'display vlan'): _vrp_vlan,
    ('panos', 'show interface all'): _panos_interfaces, ('panos', 'show routing route'): _panos_route,
}


# ---- ping ----

# Each vendor's ping command: its destination, then the options read (a count; Junos' rapid); others are refused.
PING_SYNTAX = {'ios': r'ping (?:ip )?(?P<host>\S+)(?: repeat (?P<count>\d+))?',
               'eos': r'ping (?P<host>\S+)(?: repeat (?P<count>\d+))?',
               'vrp': r'ping (?:-c (?P<count>\d+) )?(?P<host>\S+)',
               'junos': r'ping (?P<host>\S+)(?P<options>(?: count \d+| rapid)*)',
               'fortios': r'execute ping (?P<host>\S+)', 'routeros': r'/ping (?:address=)?(?P<host>\S+?)(?: count=(?P<count>\d+))?',
               'panos': r'ping (?:count (?P<count>\d+) )?host (?P<host>\S+)'}


PING_HELP = {'ios': 'ping A.B.C.D [repeat N]', 'eos': 'ping A.B.C.D [repeat N]', 'vrp': 'ping [-c N] A.B.C.D',
             'junos': 'ping A.B.C.D [count N] [rapid]', 'fortios': 'execute ping A.B.C.D', 'routeros': '/ping A.B.C.D [count=N]',
             'panos': 'ping [count N] host A.B.C.D'}


def ping_request(node, command):
    """(destination, count, rapid) of a vendor ping command; None when the command is not a ping. A count is 1..100."""
    syntax = dialect(node)
    match = re.fullmatch(PING_SYNTAX.get(syntax, r'(?!)'), ' '.join(command.split()), re.IGNORECASE)
    if not match or re.match(r'[A-Za-z_]', match['host']):  # a host name: service_commands translates it first
        return None
    options = match.groupdict().get('options') or ''
    count = match.groupdict().get('count') or (re.findall(r'count (\d+)', options) or [5])[-1]
    if not 1 <= int(count) <= 100:
        raise ValueError('ping : de 1 à 100 échos par commande.')
    return str(ipaddress.IPv4Address(match['host'])), int(count), 'rapid' in options.lower().split()


def ping_destination(node, command):
    """The IPv4 destination of a vendor ping command, None when the command is not a ping."""
    request = ping_request(node, command)
    return request[0] if request else None


def echo_reply(code, output):
    """One probe's outcome from busybox or iputils ping output: answered, TTL and time."""
    match = re.search(r'ttl=(\d+) time=([\d.]+) ms', output)
    if code or not match:
        return {'ok': False, 'ttl': None, 'time_ms': None}
    return {'ok': True, 'ttl': int(match[1]), 'time_ms': float(match[2])}


def _stats(replies):
    times = [r['time_ms'] for r in replies if r['ok']]
    received = len(times)
    return received, times


def ping_text(node, result):
    destination, replies = result['destination'], result['replies']
    received, times = _stats(replies)
    sent, loss = len(replies), round(100 * (len(replies) - received) / len(replies))
    low, mean, high = (min(times), sum(times) / len(times), max(times)) if times else (0, 0, 0)
    syntax = dialect(node)
    if syntax == 'ios':
        marks = ''.join('!' if r['ok'] else '.' for r in replies)
        lines = ['Type escape sequence to abort.', f'Sending {sent}, 64-byte ICMP Echos to {destination}, timeout is 1 seconds:', marks,
                 f'Success rate is {100 - loss} percent ({received}/{sent})'
                 + (f', round-trip min/avg/max = {max(1, round(low))}/{max(1, round(mean))}/{max(1, round(high))} ms' if times else '')]
        return '\n'.join(lines)
    if syntax == 'vrp':
        lines = [f'  PING {destination}: 56  data bytes, press CTRL_C to break']
        for reply in replies:
            lines.append(f'    Reply from {destination}: bytes=56 Sequence={reply["sequence"] + 1} ttl={reply["ttl"]} '
                         f'time={max(1, round(reply["time_ms"]))} ms' if reply['ok'] else '    Request time out')
        lines += ['', f'  --- {destination} ping statistics ---', f'    {sent} packet(s) transmitted', f'    {received} packet(s) received',
                  f'    {loss:.2f}% packet loss']
        if times:
            lines.append(f'    round-trip min/avg/max = {max(1, round(low))}/{max(1, round(mean))}/{max(1, round(high))} ms')
        return '\n'.join(lines)
    if syntax == 'routeros':  # RouterOS 6: whole milliseconds (0ms on a LAN), the status column empty for a reply
        lines = [f'{"SEQ":>5} {"HOST":<40} SIZE TTL TIME  STATUS']
        for reply in replies:
            if reply['ok']:
                lines.append(f'{reply["sequence"]:>5} {destination:<40} {56:>4} {reply["ttl"]:>3} {int(reply["time_ms"])}ms')
            else:
                lines.append(f'{reply["sequence"]:>5} {destination:<40} {"":>4} {"":>3} {"":<5} timeout')
        summary = f'    sent={sent} received={received} packet-loss={loss}%'
        if times:
            summary += f' min-rtt={int(low)}ms avg-rtt={int(mean)}ms max-rtt={int(high)}ms'
        return '\n'.join(lines + [summary])
    deviation = (sum((t - mean) ** 2 for t in times) / len(times)) ** 0.5 if times else 0
    if syntax in ('eos', 'panos'):  # Linux' ping (iputils): sequence from 1, a lost echo prints nothing
        size = 72 if syntax == 'eos' else 56  # EOS sends 72 bytes of data, back to back (its total time stays small)
        elapsed = max(0, sent - 1) if syntax == 'eos' else (sent - 1) * 1000 + round(mean)
        lines = [f'PING {destination} ({destination}) {size}({size + 28}) bytes of data.']
        lines += [f'{size + 8} bytes from {destination}: icmp_seq={r["sequence"] + 1} ttl={r["ttl"]} time={_iputils_time(r["time_ms"])} ms'
                  for r in replies if r['ok']]
        lines += ['', f'--- {destination} ping statistics ---',
                  f'{sent} packets transmitted, {received} received, {loss}% packet loss, time {elapsed}ms']
        if times:
            lines.append(f'rtt min/avg/max/mdev = {low:.3f}/{mean:.3f}/{high:.3f}/{deviation:.3f} ms')
        return '\n'.join(lines)
    # Junos (FreeBSD's ping) and FortiOS: « 56 data bytes », sequence from 0, a lost echo prints nothing (only macOS says
    # « Request timeout »); FortiOS gives times to a tenth; Junos' « rapid » prints one ! or . per echo.
    places = 1 if syntax == 'fortios' else 3
    lines = [f'PING {destination} ({destination}): 56 data bytes']
    if result.get('rapid'):
        lines.append(''.join('!' if r['ok'] else '.' for r in replies))
    else:
        lines += [f'64 bytes from {destination}: icmp_seq={r["sequence"]} ttl={r["ttl"]} time={r["time_ms"]:.{places}f} ms'
                  for r in replies if r['ok']]
        lines.append('')
    lines += [f'--- {destination} ping statistics ---', f'{sent} packets transmitted, {received} packets received, {loss}% packet loss']
    if times and syntax == 'junos':
        lines.append(f'round-trip min/avg/max/stddev = {low:.3f}/{mean:.3f}/{high:.3f}/{deviation:.3f} ms')
    elif times:
        lines.append(f'round-trip min/avg/max = {low:.{places}f}/{mean:.{places}f}/{high:.{places}f} ms')
    return '\n'.join(lines)


def _iputils_time(time_ms):
    """A reply time as iputils' ping prints it, three significant digits: 0.612, 1.00, 17.0, 170."""
    micro = round(time_ms * 1000)
    if micro >= 99950:
        return str((micro + 500) // 1000)
    if micro >= 9995:
        return f'{(micro + 50) // 1000}.{(micro + 50) % 1000 // 100}'
    if micro >= 1000:
        return f'{(micro + 5) // 1000}.{(micro + 5) % 1000 // 10:02d}'
    return f'0.{micro:03d}'


# ---- firewall sessions ----

def parse_sessions(text, limit=100):
    """Tracked IPv4 connections from /proc/net/nf_conntrack or `conntrack -L` lines: the original direction only."""
    sessions = []
    for line in text.splitlines():
        words = [w.strip('[]') for w in line.split()]  # conntrack writes flags as [ASSURED], [UNREPLIED]
        protocol = next((w for w in words if w in ('tcp', 'udp', 'icmp')), None)
        fields, replies = {}, {}
        for word in words:
            key, sign, value = word.partition('=')
            if sign and key not in fields:
                fields[key] = value  # the first src/dst/dport are the original direction
            elif sign and key not in replies:
                replies[key] = value  # the second ones, the reply direction (after NAT)
        if protocol is None or 'src' not in fields or 'dst' not in fields:
            continue
        state = next((w for w in words if w.isupper() and w.isalpha() and w not in ('ASSURED', 'UNREPLIED')), '')
        sessions.append({'protocol': protocol, 'source': fields['src'], 'destination': fields['dst'],
                         'port': fields.get('dport', ''), 'state': state or ('ASSURED' if 'ASSURED' in words else ''),
                         'replied': 'UNREPLIED' not in words, 'assured': 'ASSURED' in words, 'reply_source': replies.get('src', ''),
                         'reply_destination': replies.get('dst', '')})
        if len(sessions) >= limit:
            break
    return sessions
