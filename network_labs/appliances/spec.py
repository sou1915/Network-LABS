"""Strict portable manifest. Parsing and planning never modify the host."""
import copy
import hashlib
import ipaddress
import json
import re
from pathlib import Path

MIB = 1024 * 1024


DEFAULT_VCPU_BUDGET = 64


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r'[a-zA-Z][a-zA-Z0-9_-]{0,31}', value):
        raise ValueError('Identifier: letter followed by up to 31 letters, digits, _ or -.')
    return value


def integer(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f'{label}: integer {low}..{high} required.')
    return value


def port_order(name):
    """Ports in their number order (eth2 before eth10); a guest numbers its network devices in this order."""
    return (0, int(name[3:])) if name.startswith('eth') and name[3:].isdigit() else (1, name)


def keys(obj, allowed, label):
    if not isinstance(obj, dict) or set(obj) - set(allowed):
        raise ValueError(f'{label}: object with known fields required ({", ".join(allowed)}).')


def argv(value):
    if not isinstance(value, list) or not value or any(not isinstance(v, str) or not v or '\0' in v for v in value):
        raise ValueError('Command must be a nonempty array of strings, not a shell string.')
    return value


def asset(value):
    if not isinstance(value, str) or not Path(value).is_absolute() or any(c in value for c in ',:\n\0'):
        raise ValueError('Asset requires an absolute path without overlay mount separators.')
    if Path(value).resolve() == Path('/'):
        raise ValueError('The host root cannot be an appliance asset.')
    return value


def validate(data):
    try:
        data = copy.deepcopy(data)
    except RecursionError:  # (a file nested thousands of levels deep: not a project)
        raise ValueError('Projet illisible : données imbriquées trop profondément.') from None
    keys(data, ('version', 'name', 'budget_mib', 'budget_vcpus', 'reserve_mib', 'nodes', 'links', 'layout', 'external'), 'Lab')
    if type(data.get('version')) is not int or data['version'] not in (1, 2):
        raise ValueError('Native manifest version 1 or 2 required.')
    identifier(data.get('name'))
    budget = integer(data.setdefault('budget_mib', 2048), 128, 1048576, 'budget_mib')
    reserve = integer(data.setdefault('reserve_mib', 512), 64, budget, 'reserve_mib')
    if not isinstance(data.get('nodes'), list) or len(data['nodes']) > 256:
        raise ValueError('0..256 nodes required.')  # an empty project is a blank canvas; starting one is refused
    names = set()
    from .guest_startup import validate_profile  # imported here: guest_startup imports this module
    for node_index, original in enumerate(data['nodes']):
        # In-memory callers can reuse the same dict in several nodes. Each node
        # must own its configuration, just as if it had been loaded from JSON.
        node = copy.deepcopy(original)
        data['nodes'][node_index] = node
        from .lan import LAN_FIELDS, addresses, check_hosts, edge, validate_lan
        keys(node, ('name', 'runtime', 'role', 'model', 'rootfs', 'kernel', 'disk', 'memory_mib', 'vcpus', 'guest_network', 'command',
                    'startup', 'interfaces', 'gateway', 'firewall', 'acls', 'acl_ports', 'bgp', 'cli_config', 'services', 'dhcp_extra',
                    *LAN_FIELDS), 'Node')
        name = identifier(node.get('name'))
        if name in names:
            raise ValueError('Duplicate node: ' + name)
        names.add(name)
        runtime = node.get('runtime')
        if runtime not in ('oci', 'firecracker'):
            raise ValueError(f'{runtime}: no native runtime adapter. Wasm uses its existing separate fabric.')
        role = node.setdefault('role', 'host')
        if role not in ('host', 'switch', 'router', 'firewall'):
            raise ValueError('Unknown role: ' + str(role))
        from .native_models import validate as validate_model
        validate_model(node)  # A vendor model is presentation and port layout; the node still runs Linux.
        integer(node.setdefault('memory_mib', 64), 16, budget, 'memory_mib')
        interfaces = node.setdefault('interfaces', {})
        if not isinstance(interfaces, dict) or len(interfaces) > 64:
            raise ValueError('interfaces must be an object with at most 64 entries.')
        for name, address in interfaces.items():
            if not re.fullmatch(r'eth[0-9]{1,2}', name):
                raise ValueError('Native interface names: eth0..eth99.')
            if not isinstance(address, str):
                raise ValueError('Interface address must be a string.')
            if address:
                ipaddress.IPv4Interface(address)
        validate_lan(node)
        from .firewall import validate_firewall
        validate_firewall(node)
        from .firewall_ipv6 import validate_node as validate_firewall_ipv6
        validate_firewall_ipv6(node)
        from .acl import validate as validate_acls
        validate_acls(node)
        from .bgp import validate as validate_bgp
        validate_bgp(node)
        from .ios_store import validate as validate_cli
        validate_cli(node)
        from .rip import validate as validate_rip
        validate_rip(node)
        from .ios_relay import validate as validate_relay
        validate_relay(node)
        from .eigrp import validate as validate_eigrp
        validate_eigrp(node)
        from .dhcp import validate_extra
        validate_extra(node)  # a router micro-VM's other DHCP pools
        from .guest_services import validate as validate_services
        validate_services(node)  # a server micro-VM's DNS, HTTP, NTP and Syslog services
        check_hosts(node)
        if node.get('gateway'):
            gateway = ipaddress.IPv4Address(node['gateway'])
            held = [ipaddress.IPv4Interface(address) for address in addresses(node).values() if address]
            port = next((h for h in held if gateway in h.network), None)
            if port is None:
                networks = ', '.join(str(h.network) for h in held) or 'aucun port n’a d’adresse'
                raise ValueError(f'{node["name"]} : la passerelle {gateway} n’est dans le réseau d’aucun de ses ports ({networks}) : '
                                 'la prendre dans ce réseau, en général l’adresse du routeur.')
            if edge(ipaddress.IPv4Interface(f'{gateway}/{port.network.prefixlen}')) == 'diffusion':
                # Linux refuses a broadcast next hop (« Nexthop has invalid gateway »); its own address or the network's
                # it takes, and a ping then fails as it does there (a routing loop, a gateway that does not answer).
                raise ValueError(f'{node["name"]} : la passerelle {gateway} est l’adresse de diffusion du réseau {port.network} : '
                                 'donner l’adresse du routeur de ce réseau.')
        if runtime == 'oci':
            if 'vcpus' in node:raise ValueError('vcpus is a micro-VM resource; OCI retains its existing CPU quota.')
            asset(node.get('rootfs'))
            if 'kernel' in node or 'disk' in node:
                raise ValueError('OCI node cannot contain VM assets.')
            argv(node.setdefault('command', ['/bin/sleep', '2147483647']))
            startup = node.setdefault('startup', [])
            if not isinstance(startup, list):
                raise ValueError('startup must be a list of argv arrays.')
            for command in startup:
                argv(command)
            if role == 'firewall' and not startup and node.get('firewall') is None and node.get('firewall_ipv6') is None:
                raise ValueError('Firewall requires explicit startup rules; no fake firewall or default pass-through.')
            if role == 'switch' and (any(interfaces.values()) or (node.get('gateway') and not node['svis'])):
                raise ValueError('Switch physical ports remain unnumbered; use SVIs for management/routing.')
        else:
            integer(node.setdefault('vcpus',1),1,32,'vcpus')
            asset(node.get('kernel')); asset(node.get('disk'))
            if 'rootfs' in node or 'command' in node or 'startup' in node:
                raise ValueError('Firecracker uses kernel/disk, not OCI commands.')
            from .native_models import MICROVM_PORTS
            if role not in ('host', 'router', 'firewall', 'switch') or not 1 <= len(interfaces) <= MICROVM_PORTS \
                    or set(interfaces) != {f'eth{i}' for i in range(len(interfaces))}:
                raise ValueError(f'Firecracker host, router, firewall or switch requires contiguous ports eth0..eth{MICROVM_PORTS - 1}.')
            if role == 'switch':
                # Access and trunk ports on the guest bridge; VLANs other than one untagged VLAN 1 need a
                # guest kernel with 802.1Q and bridge VLAN filtering (tools/guest_kernel). No addressing.
                if (len(interfaces) < 2 or any(interfaces.values()) or node.get('gateway') or 'guest_network' in node
                        or len(node['vlans']) > 32):
                    raise ValueError('Firecracker switch: 2..16 unnumbered ports, at most 32 VLANs; no port addresses, '
                                     'gateway or guest_network (management: one SVI, ip default-gateway).')
                for port in node['switchports'].values():  # an allowed VLAN not declared yet is carried once it is
                    if port['mode'] == 'trunk' and port['native_vlan'] not in node['vlans']:
                        raise ValueError('Firecracker switch trunk: the native VLAN must be declared in vlans.')
                if node.get('firewall') is not None:
                    raise ValueError('A firewall policy requires role firewall.')
                node['interfaces'] = dict(sorted(interfaces.items(), key=lambda item: port_order(item[0])))
                validate_profile(node)
                continue
            dynamic = set(node['dhcp_clients'])
            # A port may stay unnumbered, as on a new device: it comes up without an address until one is configured
            # (live, from the node's terminal). DHCP client ports and subinterface parents are unnumbered too.
            if dynamic and role != 'host':
                raise ValueError('A Firecracker DHCP client must be a host; routers and firewalls keep static addresses.')
            from .dhcp import pools
            if any(server['reservations'] for server in pools(node)):
                # a remote (relayed) network is fine
                raise ValueError('Network LABS : les réservations DHCP (baux statiques) ne sont pas encore servies par les micro-VM.')
            subinterfaces = node['subinterfaces']
            if any(sub['vlan'] is None or not sub['address'] for sub in subinterfaces.values()):
                raise ValueError('Firecracker subinterfaces need a VLAN and an IPv4 address.')
            if role in ('router', 'firewall') and len(interfaces) + len(subinterfaces) < 2:
                raise ValueError('Firecracker router or firewall requires at least two interfaces (ports or subinterfaces); '
                                 'a single-port guest is a host.')
            if any(not (interfaces.get(server['interface']) or subinterfaces.get(server['interface'], {}).get('address'))
                   for server in pools(node)):  # a pool per LAN: on a numbered port or a router-on-a-stick subinterface
                raise ValueError('DHCP server: give its port an IPv4 address first.')
            if role == 'firewall' and node.get('firewall') is None:
                raise ValueError('Firecracker firewall requires an explicit firewall policy; no default pass-through.')
            if role != 'firewall' and node.get('firewall') is not None:
                raise ValueError('A firewall policy requires role firewall.')
            interfaces = node['interfaces'] = dict(sorted(interfaces.items(), key=lambda item: port_order(item[0])))
            addresses_declared = [*interfaces.values(), *(sub['address'] for sub in node['subinterfaces'].values())]
            networks = [ipaddress.IPv4Interface(a).network for a in addresses_declared if a]
            if any(a.overlaps(b) for i, a in enumerate(networks) for b in networks[i+1:]):
                raise ValueError(f'{node["name"]} : les réseaux de deux de ses ports se chevauchent ; chaque port a son propre réseau.')
            if node.get('gateway') and (not interfaces['eth0'] or
                                        ipaddress.IPv4Address(node['gateway']) not in ipaddress.IPv4Interface(interfaces['eth0']).network):
                raise ValueError('Firecracker boot gateway must be on eth0.')
        validate_profile(node)
    from .ipv6 import validate_lab as validate_ipv6_lab
    validate_ipv6_lab(data)
    from .ra_guard import validate_lab as validate_ra_guard_lab
    validate_ra_guard_lab(data)
    from .management import validate_lab as validate_management_lab
    validate_management_lab(data)
    from .syslog_server import validate_lab as validate_collector_lab
    validate_collector_lab(data)
    from .ntp_server import validate_lab as validate_ntp_lab
    validate_ntp_lab(data)
    from .dot1x import validate_lab as validate_dot1x_lab
    validate_dot1x_lab(data)
    from .dot1x_supplicant import validate_lab as validate_supplicant_lab
    validate_supplicant_lab(data)
    from .radius_server import validate_lab as validate_radius_lab
    validate_radius_lab(data)
    from .snmp import validate_lab as validate_snmp_lab
    validate_snmp_lab(data)
    from .snmp_notifications import validate_lab as validate_notifications_lab
    validate_notifications_lab(data)
    ospf_ids = [n['ospf']['router_id'] for n in data['nodes'] if n.get('ospf')]
    if len(set(ospf_ids)) != len(ospf_ids):
        raise ValueError('OSPF router IDs must be unique within the lab.')
    v3_ids = [n['ospfv3']['router_id'] for n in data['nodes'] if n.get('ospfv3')]
    if len(set(v3_ids)) != len(v3_ids):
        raise ValueError('OSPFv3 router IDs must be unique within the lab.')
    links = data.setdefault('links', [])
    if not isinstance(links, list) or len(links) > 512:
        raise ValueError('links must be an array with at most 512 entries.')
    ports = {(n['name'], port) for n in data['nodes'] for port in n['interfaces']}
    used = set()
    for link in links:
        if not isinstance(link, list) or len(link) != 2:
            raise ValueError('Link requires exactly two [node, interface] endpoints.')
        for endpoint in link:
            if not isinstance(endpoint, list) or len(endpoint) != 2 or any(not isinstance(x, str) for x in endpoint):
                raise ValueError('Link endpoint must be [node, interface].')
            pair = tuple(endpoint)
            if pair not in ports or pair in used:
                raise ValueError('Unknown or already connected port: ' + str(pair))
            used.add(pair)
        if link[0][0] == link[1][0]:
            raise ValueError('Self links are not supported.')
    from .lacp import validate_links
    from .spanning_tree import validate_components
    validate_components(data, validate_links(data))
    from .external import validate as validate_external
    validate_external(data)  # ports joined to this computer (NAT to the Internet, or a bridge)
    used_mib = sum(n['memory_mib'] for n in data['nodes'])
    if used_mib + reserve > budget:  # (the lab's memory limit on this computer, the workbench's reserve included)
        raise ValueError(f'Mémoire du lab dépassée : {len(data["nodes"])} équipements demandent {used_mib} Mio, plus {reserve} Mio '
                         f'de réserve pour l’interface, au-delà du budget du lab ({budget} Mio). Retirer un équipement, ou '
                         'augmenter « budget_mib » dans l’onglet Équipements · JSON si cet ordinateur a cette mémoire.')
    # Optional key: absent means the default, so existing manifests keep their exact shape.
    vcpu_budget = integer(data.get('budget_vcpus', DEFAULT_VCPU_BUDGET), 1, 1024, 'budget_vcpus')
    if sum(n['vcpus'] for n in data['nodes'] if n['runtime'] == 'firecracker') > vcpu_budget:
        raise ValueError(f'Micro-VM vCPU allocations exceed the lab budget of {vcpu_budget}; lower vcpus or set budget_vcpus.')
    if 'layout' in data:  # where the workbench draws each device; names no longer in the lab are dropped
        layout = data['layout']
        if not isinstance(layout, dict):
            raise ValueError('layout: {device: [x, y]}.')
        kept = {}
        for name, point in layout.items():
            if name not in names:
                continue
            if not isinstance(point, (list, tuple)) or len(point) != 2 or \
                    not all(type(v) in (int, float) and -10000 <= v <= 100000 for v in point):
                raise ValueError(f'layout: {name} needs [x, y] coordinates.')
            kept[name] = [round(float(point[0]), 1), round(float(point[1]), 1)]
        data['layout'] = kept
    return data


def load(path):
    result = validate(json.loads(Path(path).read_text(encoding='utf-8')))
    if any(node.get('radius_server') for node in result['nodes']) and Path(path).stat().st_mode & 0o077:
        raise ValueError('RADIUS manifests contain shared secrets and require private permissions (chmod 600).')
    return result


def prefix(spec):
    return 'nl' + hashlib.sha256(spec['name'].encode()).hexdigest()[:8]


def namespace(spec, index):
    return f'{prefix(spec)}n{index}'


def example(rootfs):
    return validate({'version': 1, 'name': 'micro-lan', 'nodes': [
        {'name': 'PC1', 'runtime': 'oci', 'rootfs': str(Path(rootfs).resolve()), 'interfaces': {'eth0': '192.0.2.10/24'}},
        {'name': 'SW1', 'runtime': 'oci', 'role': 'switch', 'rootfs': str(Path(rootfs).resolve()), 'interfaces': {'eth0': '', 'eth1': ''}},
        {'name': 'PC2', 'runtime': 'oci', 'rootfs': str(Path(rootfs).resolve()), 'interfaces': {'eth0': '192.0.2.20/24'}},
    ], 'links': [[['PC1', 'eth0'], ['SW1', 'eth0']], [['SW1', 'eth1'], ['PC2', 'eth0']]]})
