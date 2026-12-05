"""Single-area OSPFv3 on static IPv6 routers and Linux switch SVIs, using BIRD 2."""
import ipaddress
from pathlib import Path

from .spec import integer, keys
from .ospf import read_cli, start_one
from .service_config import observe_config


def validate_node(node):
    policy = node.setdefault('ospfv3', None)
    if policy is None:
        return
    keys(policy, ('router_id', 'interfaces', 'hello', 'dead'), 'OSPFv3')
    routed = node['role'] == 'router' or (node['role'] == 'switch' and
              node.get('switch_backend', 'linux') == 'linux' and bool(node.get('svis')))
    if (node['runtime'] != 'oci' or not routed or not node['ipv6_forwarding'] or
            node.get('ospf') or node.get('subinterfaces') or node['ipv6_routes'] or node['forwarding'] or
            any(node['interfaces'].values()) or node.get('slaac') or node.get('router_advertisements') or
            node.get('dhcpv6_clients') or node.get('dhcpv6_server') or node.get('dhcpv6_relay') or node.get('dhcpv6_remote_server') or node.get('dhcpv6_pd_client') or node.get('dhcpv6_pd_server')):
        raise ValueError('OSPFv3 requires an IPv6-only OCI router or Linux L3 switch with numbered SVIs, without other routing services.')
    value = policy.get('router_id')
    if not isinstance(value, str):
        raise ValueError('OSPFv3 router_id requires usable IPv4 text.')
    router_id = ipaddress.IPv4Address(value)
    if (router_id.is_unspecified or router_id.is_multicast or router_id.is_reserved or
            router_id.is_loopback or int(router_id) == 0xffffffff):
        raise ValueError('OSPFv3 router_id requires usable IPv4 text.')
    integer(policy.setdefault('hello', 1), 1, 60, 'OSPFv3 hello')
    integer(policy.setdefault('dead', 4), 2, 240, 'OSPFv3 dead')
    if policy['dead'] <= policy['hello']:
        raise ValueError('OSPFv3 dead must exceed hello.')
    ports = policy.get('interfaces')
    if not isinstance(ports, dict) or not 1 <= len(ports) <= 16:
        raise ValueError('OSPFv3 requires 1..16 numbered physical router interfaces or switch SVIs.')
    for name, options in ports.items():
        keys(options, ('cost', 'passive'), 'OSPFv3 interface')
        if name not in node['ipv6'] or name in node['shutdown']:
            raise ValueError('OSPFv3 interfaces must be UP and statically numbered with IPv6.')
        integer(options.setdefault('cost', 10), 1, 65535, 'OSPFv3 cost')
        if type(options.setdefault('passive', False)) is not bool:
            raise ValueError('OSPFv3 passive must be boolean.')
    if all(options['passive'] for options in ports.values()):
        raise ValueError('OSPFv3 requires at least one active transit interface.')
    policy['router_id'] = str(router_id)
    policy['interfaces'] = dict(sorted(ports.items()))


def config(node):
    policy = node['ospfv3']
    lines = [f'router id {policy["router_id"]};', 'log stderr all;',
             'protocol device { scan time 1; }',
             'protocol kernel kernel6 { scan time 1; ipv6 { import none; export where source = RTS_OSPF; }; }',
             'protocol ospf v3 ospf6 {',
             '  ipv6 { import where source = RTS_OSPF; export none; };',
             '  ecmp no;', '  area 0.0.0.0 {']
    for name, port in policy['interfaces'].items():
        lines.append(f'    interface "{name}" {{ type ptp; cost {port["cost"]}; '
                     f'stub {"yes" if port["passive"] else "no"}; hello {policy["hello"]}; dead {policy["dead"]}; }};')
    return '\n'.join(lines + ['  };', '}']) + '\n'


def validate_dns_lab(spec):
    """One separate DNS service behind a physical two-router OSPFv3 pair."""
    servers=[n for n in spec['nodes'] if n.get('dns_server')]
    routers=[n for n in spec['nodes'] if n['role']=='router']
    if (len(servers)!=1 or not servers[0]['dns_server'].get('listen_ipv6') or len(routers)!=2 or
            any(not n.get('ospfv3') for n in routers) or
            any(n['role'] not in ('host','router') or any(n.get(k) for k in
                ('svis','subinterfaces','firewall_ipv6','tftp_server','ntp_server')) for n in spec['nodes'])):
        raise ValueError('OSPFv3/DNS requires one separate managed IPv6 DNS server and exactly two physical OSPFv3 routers, without other service/security compositions.')
    active={}
    for node in routers:
        policy=node['ospfv3'];ports=[p for p,v in policy['interfaces'].items() if not v['passive']]
        if set(policy['interfaces'])!=set(node['ipv6']) or not 1<=len(ports)<=2:
            raise ValueError('OSPFv3/DNS routers require every numbered port in OSPF and one or two active physical transits.')
        active[node['name']]=ports
    endpoints={(name,port) for name,ports in active.items() for port in ports}
    links=spec.get('links',[])  # checked before the links themselves: the same message
    if not isinstance(links,list) or any(not isinstance(link,list) or any(not isinstance(end,list) or
                                                                          any(not isinstance(part,str) for part in end) for end in link)
                                         for link in links):
        raise ValueError('links must be an array of [[node, port], [node, port]] pairs.')
    pairs=[tuple(tuple(end) for end in link) for link in links
           if all(tuple(end) in endpoints for end in link)]
    count=len(active[routers[0]['name']])
    if (routers[0]['ospfv3']['router_id']==routers[1]['ospfv3']['router_id'] or
            any(routers[0]['ospfv3'][key]!=routers[1]['ospfv3'][key] for key in ('hello','dead')) or
            len(active[routers[1]['name']])!=count or len(pairs)!=count or
            {end for pair in pairs for end in pair}!=endpoints or any(a[0]==b[0] for a,b in pairs)):
        raise ValueError('OSPFv3/DNS requires directly paired active ports, distinct router IDs and matching hello/dead timers.')
    if count==2:
        policies={n['name']:n['ospfv3']['interfaces'] for n in routers}
        costs=[(policies[a[0]][a[1]]['cost'],policies[b[0]][b[1]]['cost']) for a,b in pairs]
        if any(a!=b for a,b in costs) or len({a for a,_ in costs})!=2:
            raise ValueError('OSPFv3/DNS parallel transits require symmetric per-link costs and a distinct preferred path.')
    server=servers[0];address=str(ipaddress.IPv6Interface(server['ipv6'][server['dns_server']['interface']]).ip)
    if any(n.get('resolvers') and n['resolvers']!=[address] for n in spec['nodes']):
        raise ValueError('OSPFv3/DNS clients must use only the managed IPv6 resolver.')


def prepare_files(bundle, node):
    if node.get('ospfv3') is not None:
        (Path(bundle) / 'files/bird.conf').write_text(config(node))


def start_servers(manager):
    from .ipv6 import wait_addresses
    for index, node in enumerate(manager.state['spec']['nodes']):
        if node.get('ospfv3') is not None:
            wait_addresses(manager, index, node)
            # Same executable, config, socket and process-ownership checks as v2.
            # Validation excludes running v2 and v3 on the same node.
            start_one(manager, node)


def observe(manager, node):
    result = observe_config(manager, node['name'], '/lab/bird.conf', config(node))
    return {**result, 'source': 'BIRD 2 control socket and managed config file',
            'neighbors': read_cli(manager, node['name'], 'show ospf neighbors ospf6'),
            'interfaces': read_cli(manager, node['name'], 'show ospf interface ospf6'),
            'protocol': read_cli(manager, node['name'], 'show protocols all ospf6'),
            'routes': read_cli(manager, node['name'], 'show route protocol ospf6 all'),
            'note': 'Actual OSPFv3 daemon text. Single area 0, point-to-point and passive router ports or switch SVIs. '
                    'File conformity does not prove loaded policy, adjacency or delivery. Kernel routes are observed separately.'}


def dynamic_route(node, route):
    return node.get('ospfv3') is not None and route.get('protocol') in ('bird', 192, '192')
