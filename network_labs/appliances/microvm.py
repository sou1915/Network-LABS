"""Reference micro-VM manifest, with a separate VMM and disk copy per node."""
from pathlib import Path
from .spec import validate


def example(kernel,disk,*,memory_mib=128,vcpus=1):
    """Read-only manifest generation; assets and guest boot are checked at start."""
    return validate({'version':1,'name':'microvm-pair','budget_mib':2048,'reserve_mib':512,
        'nodes':[{'name':name,'runtime':'firecracker','role':'host',
                  'kernel':str(Path(kernel).resolve()),'disk':str(Path(disk).resolve()),
                  'memory_mib':memory_mib,'vcpus':vcpus,'interfaces':{'eth0':address}}
                 for name,address in [('VM1','192.0.2.10/24'),('VM2','192.0.2.20/24')]],
        'links':[[['VM1','eth0'],['VM2','eth0']]]})


def multinic_example(kernel, disk):
    """One dual-interface host and two endpoints; no routing/bridging in the guest."""
    spec = example(kernel, disk)
    center = spec['nodes'][0]
    center['interfaces']['eth1'] = '198.51.100.10/24'
    right = dict(spec['nodes'][1])
    right['name'] = 'VM3'
    right['interfaces'] = {'eth0': '198.51.100.20/24'}
    spec['nodes'].append(right)
    spec['links'].append([['VM1', 'eth1'], ['VM3', 'eth0']])
    return validate(spec)


def router_example(kernel, disk):
    """R1 forwards IPv4 between two segments; VM2 and VM3 reach each other only through it."""
    spec = multinic_example(kernel, disk)
    spec['name'] = 'microvm-router'
    router, left, right = spec['nodes']
    router.update(name='R1', role='router', interfaces={'eth0': '192.0.2.1/24', 'eth1': '198.51.100.1/24'})
    left['gateway'] = '192.0.2.1'
    right['gateway'] = '198.51.100.1'
    spec['links'] = [[['R1', 'eth0'], ['VM2', 'eth0']], [['R1', 'eth1'], ['VM3', 'eth0']]]
    return validate(spec)


def router_chain_example(kernel, disk):
    """VM2 - R1 - R2 - VM3: each router holds one declared static route across the transit link."""
    spec = router_example(kernel, disk)
    spec['name'] = 'microvm-router-chain'
    first, left, right = spec['nodes']
    first['interfaces']['eth1'] = '203.0.113.1/30'
    first['guest_network'] = {'addresses': [], 'routes': [{'network': '198.51.100.0/24', 'gateway': '203.0.113.2'}]}
    second = dict(first, name='R2', interfaces={'eth0': '203.0.113.2/30', 'eth1': '198.51.100.1/24'},
                  guest_network={'addresses': [], 'routes': [{'network': '192.0.2.0/24', 'gateway': '203.0.113.1'}]})
    spec['nodes'] = [first, second, left, right]
    spec['links'] = [[['R1', 'eth0'], ['VM2', 'eth0']], [['R1', 'eth1'], ['R2', 'eth0']], [['R2', 'eth1'], ['VM3', 'eth0']]]
    return validate(spec)


def quad_router_example(kernel, disk):
    """R1 uses all four guest ports, eth0..eth3, each the gateway of one endpoint guest."""
    base = {'runtime': 'firecracker', 'kernel': str(Path(kernel).resolve()), 'disk': str(Path(disk).resolve()), 'memory_mib': 128, 'vcpus': 1}
    nets = ['192.0.2', '198.51.100', '203.0.113', '100.64.0']
    nodes = [dict(base, name='R1', role='router', interfaces={f'eth{i}': f'{net}.1/24' for i, net in enumerate(nets)})]
    nodes += [dict(base, name=f'VM{i + 1}', role='host', interfaces={'eth0': f'{net}.10/24'}, gateway=f'{net}.1') for i, net in enumerate(nets)]
    return validate({'version': 1, 'name': 'microvm-router-quad', 'budget_mib': 2048, 'reserve_mib': 512, 'nodes': nodes,
                     'links': [[['R1', f'eth{i}'], [f'VM{i + 1}', 'eth0']] for i in range(4)]})


def firewall_nat_example(kernel, disk):
    """FW1 hides the inside behind its outside address and publishes VM2's ICMP on that address."""
    spec = firewall_example(kernel, disk)
    spec['name'] = 'microvm-firewall-nat'
    policy = spec['nodes'][0]['firewall']
    policy['rules'].append({'name': 'published-ping-in', 'in': 'eth1', 'out': 'eth0', 'destination': '192.0.2.20/32', 'protocol': 'icmp', 'action': 'accept'})
    policy['nat'] = [{'name': 'hide-inside', 'type': 'masquerade', 'out': 'eth1', 'source': '192.0.2.0/24'},
                     {'name': 'publish-vm2', 'type': 'dnat', 'in': 'eth1', 'destination': '198.51.100.1/32', 'protocol': 'icmp', 'to': '192.0.2.20'}]
    return validate(spec)


def dhcp_example(kernel, disk):
    """R1 serves 192.0.2.100-120 on eth0; VM2 takes a lease and reaches VM3 through R1; VM3 stays static."""
    spec = router_example(kernel, disk)
    spec['name'] = 'microvm-dhcp'
    router, left, right = spec['nodes']
    router['dhcp_server'] = {'interface': 'eth0', 'start': '192.0.2.100', 'end': '192.0.2.120', 'router': '192.0.2.1', 'lease_seconds': 600}
    left.update(interfaces={'eth0': ''}, dhcp_clients=['eth0']); left.pop('gateway', None)
    return validate(spec)


def switch_example(kernel, disk):
    """SW1 bridges three endpoint guests into one segment; it holds no address and routes nothing."""
    base = {'runtime': 'firecracker', 'kernel': str(Path(kernel).resolve()), 'disk': str(Path(disk).resolve()), 'memory_mib': 128, 'vcpus': 1}
    nodes = [dict(base, name='SW1', role='switch', interfaces={f'eth{i}': '' for i in range(3)})]
    nodes += [dict(base, name=f'VM{i + 1}', role='host', interfaces={'eth0': f'192.0.2.{11 + i}/24'}) for i in range(3)]
    return validate({'version': 1, 'name': 'microvm-switch', 'budget_mib': 2048, 'reserve_mib': 512, 'nodes': nodes,
                     'links': [[['SW1', f'eth{i}'], [f'VM{i + 1}', 'eth0']] for i in range(3)]})


def switch_vlan_example(kernel, disk):
    """SW1 and SW2 joined by a trunk carrying VLANs 10 and 20; VM3 shares VM1's subnet but sits in VLAN 20.

    VM1 (SW1, VLAN 10) reaches VM2 (SW1, VLAN 10) and VM4 (SW2, VLAN 10, across the trunk), but not
    VM3 (SW1, VLAN 20) although all four use 192.0.2.0/24: only the VLAN separates them.
    """
    base = {'runtime': 'firecracker', 'kernel': str(Path(kernel).resolve()), 'disk': str(Path(disk).resolve()),
            'memory_mib': 128, 'vcpus': 1}
    access = lambda vid: {'mode': 'access', 'vlan': vid}
    trunk = {'mode': 'trunk', 'native_vlan': 1, 'allowed': [10, 20]}
    switches = [dict(base, name='SW1', role='switch', interfaces={f'eth{i}': '' for i in range(4)}, vlans=[1, 10, 20],
                     switchports={'eth0': access(10), 'eth1': access(10), 'eth2': access(20), 'eth3': trunk}),
                dict(base, name='SW2', role='switch', interfaces={'eth0': '', 'eth1': ''}, vlans=[1, 10, 20],
                     switchports={'eth0': trunk, 'eth1': access(10)})]
    hosts = [dict(base, name=f'VM{i}', role='host', interfaces={'eth0': f'192.0.2.{10 + i}/24'}) for i in range(1, 5)]
    links = [[['SW1', 'eth0'], ['VM1', 'eth0']], [['SW1', 'eth1'], ['VM2', 'eth0']], [['SW1', 'eth2'], ['VM3', 'eth0']],
             [['SW1', 'eth3'], ['SW2', 'eth0']], [['SW2', 'eth1'], ['VM4', 'eth0']]]
    return validate({'version': 1, 'name': 'microvm-switch-vlans', 'budget_mib': 2048, 'reserve_mib': 512,
                     'nodes': switches + hosts, 'links': links})


def router_on_a_stick_example(kernel, disk):
    """Inter-VLAN routing: R1 routes between VLAN 10 and VLAN 20 over one trunk port with two 802.1Q subinterfaces.

    VM1 (VLAN 10, 192.0.2.0/24) and VM2 (VLAN 20, 198.51.100.0/24) hang off SW1 access ports; SW1's
    trunk carries both VLANs tagged to R1's unnumbered eth0, which holds eth0.10 and eth0.20.
    """
    base = {'runtime': 'firecracker', 'kernel': str(Path(kernel).resolve()), 'disk': str(Path(disk).resolve()),
            'memory_mib': 128, 'vcpus': 1}
    switch = dict(base, name='SW1', role='switch', interfaces={'eth0': '', 'eth1': '', 'eth2': ''}, vlans=[1, 10, 20],
                  switchports={'eth0': {'mode': 'access', 'vlan': 10}, 'eth1': {'mode': 'access', 'vlan': 20},
                               'eth2': {'mode': 'trunk', 'native_vlan': 1, 'allowed': [10, 20]}})
    router = dict(base, name='R1', role='router', interfaces={'eth0': ''},
                  subinterfaces={'eth0.10': {'parent': 'eth0', 'vlan': 10, 'address': '192.0.2.1/24'},
                                 'eth0.20': {'parent': 'eth0', 'vlan': 20, 'address': '198.51.100.1/24'}})
    hosts = [dict(base, name='VM1', role='host', interfaces={'eth0': '192.0.2.10/24'}, gateway='192.0.2.1'),
             dict(base, name='VM2', role='host', interfaces={'eth0': '198.51.100.10/24'}, gateway='198.51.100.1')]
    links = [[['SW1', 'eth0'], ['VM1', 'eth0']], [['SW1', 'eth1'], ['VM2', 'eth0']], [['SW1', 'eth2'], ['R1', 'eth0']]]
    return validate({'version': 1, 'name': 'microvm-router-on-a-stick', 'budget_mib': 2048, 'reserve_mib': 512,
                     'nodes': [switch, router, *hosts], 'links': links})


def firewall_example(kernel, disk):
    """FW1 lets the inside (VM2) ping out and keeps the outside (VM3) from starting anything inward."""
    spec = router_example(kernel, disk)
    spec['name'] = 'microvm-firewall'
    spec['nodes'][0].update(name='FW1', role='firewall', firewall={
        'default': 'drop', 'stateful': True,
        'rules': [{'name': 'inside-ping-out', 'in': 'eth0', 'out': 'eth1', 'source': '192.0.2.0/24', 'protocol': 'icmp', 'action': 'accept'}],
        'nat': []})
    spec['links'] = [[['FW1', 'eth0'], ['VM2', 'eth0']], [['FW1', 'eth1'], ['VM3', 'eth0']]]
    return validate(spec)


def ospf_example(kernel, disk):
    """VM2 - R1 - R2 - R3 - VM3: three router guests learn every network from each other with OSPF (BIRD in the guest).

    No static route anywhere: the routers' guest images need BIRD (microvm-rootfs --with-routing).
    """
    spec = router_example(kernel, disk)
    spec['name'] = 'microvm-ospf'
    first, left, right = spec['nodes']
    transit = {'eth0': {'cost': 10, 'passive': False}, 'eth1': {'cost': 10, 'passive': False}}
    r1 = dict(first, name='R1', model='cisco-isr4331', interfaces={'eth0': '192.0.2.1/24', 'eth1': '203.0.113.1/30'},
              ospf={'router_id': '1.1.1.1', 'interfaces': dict(transit, eth0={'cost': 10, 'passive': True})})
    r2 = dict(first, name='R2', model='juniper-mx204', interfaces={'eth0': '203.0.113.2/30', 'eth1': '203.0.113.5/30'},
              ospf={'router_id': '2.2.2.2', 'interfaces': transit})
    r3 = dict(first, name='R3', model='huawei-ar6120', interfaces={'eth0': '203.0.113.6/30', 'eth1': '198.51.100.1/24'},
              ospf={'router_id': '3.3.3.3', 'interfaces': dict(transit, eth1={'cost': 10, 'passive': True})})
    spec['nodes'] = [r1, r2, r3, left, right]
    spec['links'] = [[['R1', 'eth0'], ['VM2', 'eth0']], [['R1', 'eth1'], ['R2', 'eth0']], [['R2', 'eth1'], ['R3', 'eth0']],
                     [['R3', 'eth1'], ['VM3', 'eth0']]]
    return validate(spec)


def bgp_example(kernel, disk):
    """VM2 - R1 (AS 65001) - R2 (AS 65002) - R3 (AS 65003) - VM3: three router guests in three ASes exchange their LANs over
    eBGP (FRR in the guest). No static route anywhere: the routers' guest images need FRR (microvm-rootfs --with-routing)."""
    spec = router_example(kernel, disk)
    spec['name'] = 'microvm-bgp'
    first, left, right = spec['nodes']
    r1 = dict(first, name='R1', model='cisco-isr4331', interfaces={'eth0': '192.0.2.1/24', 'eth1': '203.0.113.1/30'},
              bgp={'asn': 65001, 'router_id': '1.1.1.1', 'neighbors': [{'address': '203.0.113.2', 'remote_as': 65002}],
                   'networks': ['192.0.2.0/24']})
    r2 = dict(first, name='R2', model='juniper-mx204', interfaces={'eth0': '203.0.113.2/30', 'eth1': '203.0.113.5/30'},
              bgp={'asn': 65002, 'router_id': '2.2.2.2', 'networks': [],
                   'neighbors': [{'address': '203.0.113.1', 'remote_as': 65001}, {'address': '203.0.113.6', 'remote_as': 65003}]})
    r3 = dict(first, name='R3', model='huawei-ar6120', interfaces={'eth0': '203.0.113.6/30', 'eth1': '198.51.100.1/24'},
              bgp={'asn': 65003, 'router_id': '3.3.3.3', 'neighbors': [{'address': '203.0.113.5', 'remote_as': 65002}],
                   'networks': ['198.51.100.0/24']})
    spec['nodes'] = [r1, r2, r3, left, right]
    spec['links'] = [[['R1', 'eth0'], ['VM2', 'eth0']], [['R1', 'eth1'], ['R2', 'eth0']], [['R2', 'eth1'], ['R3', 'eth0']],
                     [['R3', 'eth1'], ['VM3', 'eth0']]]
    return validate(spec)


def external_example(kernel, disk):
    """The lab's ways out: VM1 reaches the Internet through this computer (NAT, gateway 10.250.0.1); VM2 is on the
    bridge nlbr0 of this computer, where a virt-manager or GNOME Boxes VM joins the lab."""
    base = {'runtime': 'firecracker', 'kernel': str(Path(kernel).resolve()), 'disk': str(Path(disk).resolve()), 'memory_mib': 128,
            'vcpus': 1, 'role': 'host'}
    return validate({'version': 1, 'name': 'microvm-external', 'links': [], 'nodes': [
        {**base, 'name': 'VM1', 'interfaces': {'eth0': '10.250.0.2/24'}, 'gateway': '10.250.0.1'},
        {**base, 'name': 'VM2', 'interfaces': {'eth0': '10.251.0.2/24'}}],
        'external': [{'name': 'Internet', 'node': 'VM1', 'port': 'eth0', 'mode': 'nat', 'address': '10.250.0.1/24'},
                     {'name': 'VMs', 'node': 'VM2', 'port': 'eth0', 'mode': 'bridge', 'bridge': 'nlbr0'}]})
