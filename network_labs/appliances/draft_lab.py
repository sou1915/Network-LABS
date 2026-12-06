"""The project itself as the lab a device's CLI talks to, while the lab is stopped: type at once, as in Packet Tracer.

The node terminal (guest_console.Console) needs a lab: read its spec, observe a node, ping, change a node. A running
lab answers from the micro-VMs. Before ▶ Démarrer, DraftLab answers from the project: configuration lines change the
device in the project (what Démarrer then starts), « show » is computed from the configuration and the network model
(addresses, routes, OSPF and BGP as they would converge, VLANs), and « ping » is the network model's verdict; the ARP
tables keep what the pings and traceroutes resolved on their way. Nothing here touches a micro-VM; the CLI window says so.
"""
import contextlib
import copy
import ipaddress
import re

from . import network_model, vendor_config


def port_mac(node, port):
    """The MAC a node's port answers ARP with, as its micro-VM will have it: the port's own, a subinterface's port's, a
    switch's SVI its lowest port's (the bridge's); None for a node without Ethernet ports."""
    from .runtime import guest_mac
    ports = sorted((p for p in node['interfaces'] if re.fullmatch(r'eth\d+', p)), key=lambda p: int(p[3:]))
    if not ports:
        return None
    parent = port.split('.')[0]
    owner = parent if parent in ports else ports[0]
    return (node.get('interface_macs') or {}).get(owner) or guest_mac(node['name'], owner)  # a container node's is set


def _virtual_mac(node, port, address):
    """The MAC an HSRP or VRRP group answers with for ADDRESS on PORT (00:00:0c:07:ac:01…), None for an own address."""
    from . import hsrp, vrrp
    entry = hsrp.groups(node).get(port) or {'groups': {}}
    found = next((hsrp.virtual_mac(group, entry['version']) for group, settings in entry['groups'].items()
                  if settings['ip'] == address), None)
    found = found or next((vrrp.virtual_mac(group) for group, settings in (vrrp.groups(node).get(port) or {}).items()
                           if settings['ip'] == address), None)
    digits = (found or '').replace('.', '')
    return ':'.join(digits[i:i + 2] for i in range(0, 12, 2)) if found else None


class DraftLab:
    def __init__(self, get_spec, commit, learned=None):
        """LEARNED: {node: {(port, address)}}, the neighbours its pings resolved; the window's terminals share one."""
        self.get_spec, self.commit = get_spec, commit
        self.state = None
        self.learned = {} if learned is None else learned

    # ---- what guest_console.Console uses ----

    @contextlib.contextmanager
    def locked(self):
        yield self

    def read(self):
        return {'spec': self.get_spec(), 'phase': 'draft'}

    def configure_routing(self, name, node):
        spec = copy.deepcopy(self.get_spec())
        spec['nodes'] = [copy.deepcopy(node) if n['name'] == name else n for n in spec['nodes']]
        self.commit(spec)
        return {'configured': name}

    def configure_firewall(self, name, policy):
        spec = copy.deepcopy(self.get_spec())
        for node in spec['nodes']:
            if node['name'] == name:
                node['firewall'] = copy.deepcopy(policy)
        self.commit(spec)
        return {'configured': name}

    def observe_node(self, name):
        spec = self.get_spec()
        model = network_model.Model(spec)
        node = model.nodes[name]
        down = set(node.get('shutdown') or [])
        held = model.held(name)
        interfaces = []
        for port in [*node['interfaces'], *(node.get('subinterfaces') or {})]:
            parent = port.split('.')[0]
            addresses = [str(a) for i, a in held.items() if network_model._port_of(i) == port]
            if parent in down:  # Linux keeps a shut port's address (its link is down), as IOS shows it: administratively down
                configured = node['interfaces'][port] if port in node['interfaces'] else node['subinterfaces'][port].get('address')
                addresses = [str(ipaddress.IPv4Interface(configured))] if configured else []
            interfaces.append({'port': port, 'up': parent not in down, 'addresses': addresses})
        from .svi import management, routed
        svi = management(node)
        running = ({svi['name']} if svi else set()) | {held['name'] for held in routed(node)}
        for name, policy in (node.get('svis') or {}).items():  # a switch's SVIs: up once it runs (a routing switch's all)
            interfaces.append({'port': name, 'up': name in running, 'addresses': [policy['address']] if policy.get('address') else []})
        routes = []
        from .svi import routing
        if node['role'] != 'switch' or routing(node):  # a Layer 3 switch's « ip route » lines too
            for network, gateway in network_model.static_routes(node):
                port = next((network_model._port_of(i) for i, a in held.items() if gateway in a.network), None)
                if port is not None:
                    routes.append({'network': str(network), 'gateway': str(gateway), 'port': port})
            for network, gateway, cost in model.ospf.get(name, []):
                port = next((network_model._port_of(i) for i, a in held.items() if gateway in a.network), None)
                routes.append({'network': str(network), 'gateway': str(gateway), 'port': port, 'protocol': 'ospf', 'metric': cost})
            for network, gateway, hops in model.rip.get(name, []):
                port = next((network_model._port_of(i) for i, a in held.items() if gateway in a.network), None)
                routes.append({'network': str(network), 'gateway': str(gateway), 'port': port, 'protocol': 'rip', 'metric': hops})
            from .ios_routes import port_routes
            for network, port in port_routes(node):  # « ip route NET MASK PORT »
                if port not in down:
                    routes.append({'network': str(network), 'gateway': None, 'port': port})
            from .eigrp import ios_metric
            for network, gateway, hops in model.eigrp.get(name, []):
                port = next((network_model._port_of(i) for i, a in held.items() if gateway in a.network), None)
                gigabit = vendor_config.port_names(node).get(port, '').lower().startswith('gi')
                # FRR's metric on its 100 Mbit/s links: 256 × (100 + 10 per interface on the way), one more than the hops.
                routes.append({'network': str(network), 'gateway': str(gateway), 'port': port, 'protocol': 'eigrp',
                               'metric': ios_metric(256 * (100 + 10 * (hops + 1)), gigabit)})
            for network, gateway in model.bgp.get(name, []):
                port = next((network_model._port_of(i) for i, a in held.items() if gateway in a.network), None)
                routes.append({'network': str(network), 'gateway': str(gateway), 'port': port, 'protocol': 'bgp', 'metric': 0,
                               'path': ''})
        return {'node': name, 'interfaces': interfaces, 'routes': routes, 'vlans': _vlans(node),
                'ospf': _ospf(spec, model, node), 'bgp': _bgp(spec, model, node), 'sessions': None,
                'eigrp': _eigrp(spec, model, node)}

    def ping_node(self, name, destination, count=5):
        model, destination = network_model.Model(self.get_spec()), str(ipaddress.IPv4Address(destination))
        legs = []
        ok, why = model.ping(name, destination, legs=legs)
        self.learn(model, legs)
        found = model.trace(name, destination) if ok else {'reached': False}
        # The reply leaves its sender with a TTL of 64, as the guests' Linux sends it; each router on the way back takes one.
        ttl = 64 - (len(found['hops']) - 1 if found['reached'] else 0)
        replies = [{'ok': ok, 'ttl': ttl if ok else None, 'time_ms': 1.0 if ok else None, 'sequence': i} for i in range(count)]
        return {'node': name, 'destination': destination, 'replies': replies, 'why': why}

    def trace_node(self, name, destination):
        from . import trace
        model, destination = network_model.Model(self.get_spec()), str(ipaddress.IPv4Address(destination))
        legs = []
        model.ping(name, destination, legs=legs)  # the probes resolve the same next hops an echo does
        self.learn(model, legs)
        result = trace.from_model(model, name, destination)
        return dict(result, node=name)

    def learn(self, model, legs):
        """The ARP entries a packet's way leaves, as on the running lab: on each link the sender resolves its next hop,
        and the next hop, asked by ARP, keeps the sender's address too (Linux and IOS do)."""
        for leg in legs:
            gateway = ipaddress.IPv4Address(leg['gateway'])
            self.learned.setdefault(leg['from'], set()).add((leg['egress'], str(gateway)))
            own = [a for i, a in model.held(leg['from']).items() if network_model._port_of(i) == leg['egress']]
            sender = next((a.ip for a in own if gateway in a.network), own[0].ip if own else None)
            if sender is not None:
                self.learned.setdefault(leg['to'], set()).add((leg['ingress'], str(sender)))

    def neighbors(self, name):
        """« ip neigh » for NAME: what its pings and traces (and those through it) resolved, each with the MAC that answers
        for the address now; an address nothing on that link holds any more is left out."""
        spec = self.get_spec()
        model, nodes = network_model.Model(spec), {n['name']: n for n in spec['nodes']}
        lines = []
        for port, address in sorted(self.learned.get(name, ()), key=lambda entry: (ipaddress.IPv4Address(entry[1]), entry[0])):
            wanted = ipaddress.IPv4Address(address)
            owner = model.owners.get((model.seg.get((name, port)), wanted)) or model.proxy_arp(name, port, wanted)
            mac = owner and (_virtual_mac(nodes[owner[0]], owner[1], address) or port_mac(nodes[owner[0]], owner[1]))
            if mac:
                lines.append(f'{address} dev {port} lladdr {mac} REACHABLE')
        return '\n'.join(lines) + ('\n' if lines else '')

    def query_node(self, name, operation):
        """The host shell's « ip addr », « ip route » and « ip neigh », written as BusyBox prints them, from the project."""
        if operation == 'neighbors':
            return self.neighbors(name)  # ARP tables fill with traffic: what this session's pings resolved
        if operation in ('bridge-fdb', 'bridge-stp-show'):
            return ''  # a stopped lab's switches have learned no MAC address; its spanning tree is computed
        observation = self.observe_node(name)
        if operation == 'addresses':
            node = next(n for n in self.get_spec()['nodes'] if n['name'] == name)
            lines = ['1: lo: <LOOPBACK,UP,LOWER_UP> mtu 65536', '    link/loopback 00:00:00:00:00:00 brd 00:00:00:00:00:00',
                     '    inet 127.0.0.1/8 scope host lo']
            for index, interface in enumerate(observation['interfaces'], 2):
                port, flags = interface['port'], 'BROADCAST,MULTICAST,UP,LOWER_UP' if interface['up'] else 'BROADCAST,MULTICAST'
                parent = port.split('.')[0]
                lines.append(f'{index}: {port}' + (f'@{parent}' if parent != port else '') + f': <{flags}> mtu 1500')
                mac = port_mac(node, port)  # the port's own MAC, a subinterface's its port's, a bridge's (switch) its lowest port's
                if mac:
                    lines.append(f'    link/ether {mac} brd ff:ff:ff:ff:ff:ff')
                for address in interface['addresses']:
                    # eth0's address comes from the kernel's ip= option, which sets the broadcast; « ip addr add » sets none.
                    static = port == 'eth0' and address == node['interfaces'].get('eth0')
                    brd = f' brd {ipaddress.IPv4Interface(address).network.broadcast_address}' if static else ''
                    lines.append(f'    inet {address}{brd} scope global {port}')
            return '\n'.join(lines) + '\n'
        lines = []
        for route in observation['routes']:
            network = 'default' if route['network'] == '0.0.0.0/0' else route['network']
            lines.append(f'{network} via {route["gateway"]} dev {route["port"]}' if route['gateway']
                         else f'{network} dev {route["port"]} scope link')
        for interface in observation['interfaces']:
            for address in interface['addresses'] if interface['up'] else []:
                value = ipaddress.IPv4Interface(address)
                lines.append(f'{value.network} dev {interface["port"]} scope link  src {value.ip}')
        return '\n'.join(lines) + ('\n' if lines else '')


def _vlans(node):
    if node['role'] != 'switch':
        return None
    from .guest_startup import vlan_plan
    plan = vlan_plan(node)
    if plan is None:
        return [{'port': port, 'vlan': 1, 'untagged': True} for port in node['interfaces']]
    return [{'port': port, 'vlan': vid, 'untagged': mode == 'pvid'} for port, vid, mode in sorted(plan)]


def _eigrp(spec, model, node):
    """EIGRP neighbours as they would form: another EIGRP router (same AS) on the segment of an EIGRP port."""
    from .eigrp import process
    mine = process(node)
    if not mine:
        return None
    neighbors = []
    for other in spec['nodes']:
        theirs = process(other) if other['name'] != node['name'] else None
        if not theirs or theirs['asn'] != mine['asn']:
            continue
        for port in (p['port'] for p in mine['interfaces']):
            for peer_port in (p['port'] for p in theirs['interfaces']):
                if model.seg.get((node['name'], port)) is not None and model.seg.get((node['name'], port)) == model.seg.get((other['name'],
                                                                                                                             peer_port)):
                    neighbors.append({'address': other['interfaces'][peer_port].split('/')[0], 'port': port, 'hold': '13', 'uptime': '0',
                                      'srtt': '1', 'rto': '100', 'queue': '0', 'seq': '3'})
    return {'asn': mine['asn'], 'metrics': {}, 'neighbors': neighbors}


def _ospf(spec, model, node):
    """OSPF neighbours as they would form: another OSPF router on the same segment, on an enabled interface."""
    if not node.get('ospf'):
        return None
    from .ospf import enabled_interfaces
    mine, held = enabled_interfaces(node), network_model.addresses(node)
    neighbors = []
    for other in spec['nodes']:
        if other['name'] == node['name'] or not other.get('ospf'):
            continue
        theirs, peer_held = enabled_interfaces(other), network_model.addresses(other)
        for port, value in mine.items():
            segment = model.seg.get((node['name'], port))
            if segment is None or port not in held or value.get('passive'):
                continue  # a shut, unnumbered or unplugged port: no hello goes out
            for peer_port, peer_value in theirs.items():
                address = peer_held.get(peer_port)
                if (address is None or peer_value.get('passive') or model.seg.get((other['name'], peer_port)) != segment
                        or address.network != held[port].network or peer_value['network_type'] != value['network_type']
                        or (other['ospf']['hello'], other['ospf']['dead']) != (node['ospf']['hello'], node['ospf']['dead'])):
                    continue  # as ospf_routes: same subnet, network type and timers, or no adjacency
                neighbors.append({'router_id': other['ospf']['router_id'], 'priority': peer_value.get('priority', 1),
                                  'state': 'Full', 'role': '', 'dead': 9.0, 'port': port, 'address': str(address.ip)})
    for port, value in mine.items():
        _elect(node, value, [row for row in neighbors if row['port'] == port])
    return {'router_id': node['ospf']['router_id'], 'neighbors': neighbors, 'metrics': {}}


def _elect(node, value, rows):
    """The neighbours' roles on one port, as BIRD reports them: PtP on a point-to-point link; on a broadcast segment the
    DR and BDR (highest priority, then router ID; priority 0 never stands), Other for the rest, and two Others stay at
    2-Way (only the DR and BDR become Full with everyone)."""
    if value['network_type'] != 'broadcast':
        for row in rows:
            row['role'] = 'PtP'
        return
    rank = lambda priority, router_id: (int(priority), int(ipaddress.IPv4Address(router_id)))
    me = rank(value['priority'], node['ospf']['router_id'])
    standing = sorted([rank(r['priority'], r['router_id']) for r in rows] + [me], reverse=True)
    standing = [entry for entry in standing if entry[0] > 0]
    elected = {entry: role for entry, role in zip(standing, ('DR', 'BDR'))}
    for row in rows:
        row['role'] = elected.get(rank(row['priority'], row['router_id']), 'Other')
        if row['role'] == 'Other' and me not in elected:
            row['state'] = '2-Way'


def _bgp(spec, model, node):
    """BGP peers as they would come up: the neighbour's address is on a shared segment and it names this router back."""
    if not node.get('bgp'):
        return None
    mine = network_model.addresses(node)
    peers = []
    for neighbor in node['bgp']['neighbors']:
        state = 'Active'
        for other in spec['nodes']:
            if other['name'] == node['name'] or not other.get('bgp') or other['bgp']['asn'] != neighbor['remote_as']:
                continue
            theirs = {p: a for p, a in network_model.addresses(other).items() if str(a.ip) == neighbor['address']}
            back = [n for n in other['bgp']['neighbors'] if n['remote_as'] == node['bgp']['asn']
                    and any(str(a.ip) == n['address'] for a in mine.values())]
            if theirs and back:
                state = 'Established'
        received = sum(1 for _ in model.bgp.get(node['name'], [])) if state == 'Established' else 0
        peers.append({'address': neighbor['address'], 'remote_as': neighbor['remote_as'], 'state': state, 'uptime': '00:00:01',
                      'received': received, 'sent': 0, 'msg_in': 0, 'msg_out': 0})
    paths = {str(network): {'path': '', 'nexthop': str(gateway), 'local': False, 'origin': 'IGP'}
             for network, gateway in model.bgp.get(node['name'], [])}
    for network in node['bgp']['networks']:
        paths.setdefault(network, {'path': '', 'nexthop': '0.0.0.0', 'local': True, 'origin': 'IGP'})
    return {'asn': node['bgp']['asn'], 'router_id': node['bgp']['router_id'], 'peers': peers, 'paths': paths}
