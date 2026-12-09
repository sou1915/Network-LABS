"""MikroTik RouterOS on the lab's routers: the menus it keeps as typed (DHCP server and relay, NAT, RIP, users and
services) and the structured ones (OSPF), exported and read back unchanged, what they drive, their prints, each line's
RouterOS reply, and Telnet and SSH into and out of a MikroTik router."""
import unittest

from network_labs.appliances import (dhcp, guest_console, ios_nat, ios_relay, microvm, remote_login, rip, routeros_show,
                                     topology_edit, vendor_config)
from network_labs.appliances.draft_lab import DraftLab
from network_labs.appliances.spec import validate
from network_labs.appliances.ui_quick import blank_project

SERVICES = '''/ip pool
add name=lan ranges=192.0.2.100-192.0.2.199
/ip dhcp-server
add address-pool=lan disabled=no interface=ether1 lease-time=1h name=dhcp-lan
/ip dhcp-server network
add address=192.0.2.0/24 dns-server=192.0.2.53 gateway=192.0.2.1
/ip firewall nat
add action=masquerade chain=srcnat out-interface=ether2
add action=dst-nat chain=dstnat comment="web server" dst-port=8080 in-interface=ether2 protocol=tcp to-addresses=192.0.2.20 \
to-ports=80
/ip service
set telnet disabled=yes
set ssh address=192.0.2.0/24
/routing rip interface
add interface=ether1 passive=yes
/routing rip network
add network=192.0.2.0/24
add network=203.0.113.0/30'''.replace(' \\\n', ' ')


def node(spec, name):
    return next(n for n in spec['nodes'] if n['name'] == name)


def mikrotik_routers():
    spec = microvm.router_chain_example('/k', '/d')
    for found in spec['nodes']:
        if found['name'] in ('R1', 'R2'):
            found['model'] = 'mikrotik-ccr'
    return validate(spec)


class RouterOsConfigurationTest(unittest.TestCase):
    """The menus as /export writes them: read, written back unchanged, and what the lab's mechanisms take from them."""

    def applied(self, spec, name, text):
        changed = vendor_config.apply(spec, name, text)
        self.assertEqual(vendor_config.apply(changed, name, vendor_config.render(changed, name)), changed)  # read back whole
        return changed, node(changed, name)

    def test_services_are_exported_as_typed_and_drive_the_mechanisms(self):
        spec, r1 = self.applied(mikrotik_routers(), 'R1', SERVICES)
        exported = vendor_config.render(spec, 'R1')
        for block in SERVICES.split('\n/'):
            self.assertIn(block.lstrip('/'), exported)
        self.assertLess(exported.index('/ip pool'), exported.index('/ip address'))  # RouterOS's own order of the menus
        self.assertTrue(exported.endswith('/system identity\nset name=R1\n'))
        self.assertEqual(dhcp.pools(r1), [{'interface': 'eth0', 'start': '192.0.2.100', 'end': '192.0.2.199', 'router': '192.0.2.1',
                                          'dns': ['192.0.2.53'], 'lease_seconds': 3600, 'name': 'dhcp-lan', 'reservations': []}])
        self.assertEqual(ios_nat.entries(r1), [
            {'type': 'masquerade', 'protocol': 'any', 'name': 'ros-nat-0-eth1', 'out': 'eth1'},
            {'type': 'dnat', 'protocol': 'tcp', 'dport': 8080, 'to': '192.0.2.20', 'to_port': 80, 'name': 'ros-nat-1-eth1', 'in': 'eth1'}])
        self.assertEqual(rip.process(r1), {'router_id': '203.0.113.1', 'version': 2, 'interfaces': [
            {'port': 'eth0', 'passive': True}, {'port': 'eth1', 'passive': False}]})
        self.assertEqual(remote_login.opening('telnet', r1, '192.0.2.20'), remote_login.REFUSED)  # disabled
        self.assertIsNone(remote_login.opening('ssh', r1, '192.0.2.20'))
        self.assertEqual(remote_login.opening('ssh', r1, '203.0.113.2'), remote_login.REFUSED)  # not from its address list

    def test_a_dhcp_server_is_added_disabled_and_serves_once_enabled(self):
        lines = ['/ip pool add name=lan ranges=192.0.2.10-192.0.2.20', '/ip dhcp-server add address-pool=lan interface=ether1',
                 '/ip dhcp-server network add address=192.0.2.0/24 gateway=192.0.2.1']
        spec, r1 = self.applied(mikrotik_routers(), 'R1', '\n'.join(lines))
        self.assertEqual(dhcp.pools(r1), [])  # as on RouterOS: « add » leaves it disabled
        self.assertIn('add address-pool=lan interface=ether1 name=dhcp1', vendor_config.render(spec, 'R1'))  # RouterOS names it
        spec, r1 = self.applied(spec, 'R1', '/ip dhcp-server enable dhcp1')
        self.assertEqual([(p['start'], p['end'], p['lease_seconds'], p['name']) for p in dhcp.pools(r1)],
                         [('192.0.2.10', '192.0.2.20', 600, 'dhcp1')])  # ten minutes, RouterOS's default lease

    def test_a_pool_made_in_the_gui_is_exported_as_the_lines_that_serve_it(self):
        spec = mikrotik_routers()
        node(spec, 'R1')['dhcp_server'] = {'interface': 'eth0', 'start': '192.0.2.50', 'end': '192.0.2.60', 'router': '192.0.2.1',
                                           'dns': ['192.0.2.53'], 'lease_seconds': 86400}
        spec = validate(spec)
        exported = vendor_config.render(spec, 'R1')
        for line in ('/ip pool\nadd name=LAN ranges=192.0.2.50-192.0.2.60',
                     '/ip dhcp-server\nadd address-pool=LAN disabled=no interface=ether1 lease-time=1d name=LAN',
                     '/ip dhcp-server network\nadd address=192.0.2.0/24 dns-server=192.0.2.53 gateway=192.0.2.1'):
            self.assertIn(line, exported)
        self.assertEqual(vendor_config.apply(spec, 'R1', exported), spec)  # nothing kept beyond what the GUI's pool says
        changed, r1 = self.applied(spec, 'R1', '/ip dhcp-server set LAN lease-time=2h')
        self.assertEqual(dhcp.pools(r1)[0]['lease_seconds'], 7200)

    def test_a_relay_relays_once_enabled(self):
        spec, r1 = self.applied(mikrotik_routers(), 'R1', '/ip dhcp-relay add dhcp-server=203.0.113.2 interface=ether1')
        self.assertEqual(ios_relay.helpers(r1), {})
        self.assertIn('add dhcp-server=203.0.113.2 interface=ether1 name=relay1', vendor_config.render(spec, 'R1'))
        _, r1 = self.applied(spec, 'R1', '/ip dhcp-relay set relay1 disabled=no')
        self.assertEqual(ios_relay.helpers(r1), {'eth0': '203.0.113.2'})

    def test_a_nat_rule_without_an_interface_matches_on_every_port(self):
        _, r1 = self.applied(mikrotik_routers(), 'R1', '/ip firewall nat add action=src-nat chain=srcnat src-address=192.0.2.0/24 '
                                                       'to-addresses=203.0.113.1')
        self.assertEqual([(e['out'], e['to'], e['source']) for e in ios_nat.entries(r1)],
                         [('eth0', '203.0.113.1', '192.0.2.0/24'), ('eth1', '203.0.113.1', '192.0.2.0/24')])
        _, r1 = self.applied(node_spec(r1), 'R1', '/ip firewall nat disable 0')
        self.assertEqual(ios_nat.entries(r1), [])

    def test_ospf_from_its_menus(self):
        lines = ['/routing ospf instance set [ find default=yes ] router-id=1.1.1.1',  # kept until OSPF runs
                 '/routing ospf network add area=backbone network=203.0.113.0/30',
                 '/routing ospf interface add cost=50 interface=ether2 network-type=broadcast priority=10']
        spec, r1 = self.applied(mikrotik_routers(), 'R1', '\n'.join(lines))
        self.assertEqual((r1['ospf']['router_id'], r1['ospf']['networks']), ('1.1.1.1', ['203.0.113.0/30']))
        self.assertEqual(r1['ospf']['interfaces']['eth1'], {'cost': 50, 'passive': False, 'network_type': 'broadcast', 'priority': 10})
        exported = vendor_config.render(spec, 'R1')
        for line in ('/routing ospf instance\nset [ find default=yes ] router-id=1.1.1.1',
                     '/routing ospf interface\nadd cost=50 interface=ether2 network-type=broadcast priority=10',
                     '/routing ospf network\nadd area=backbone network=203.0.113.0/30'):
            self.assertIn(line, exported)
        _, r1 = self.applied(spec, 'R1', '/routing ospf network remove 0')
        self.assertIsNone(r1['ospf'])  # no network left: OSPF runs nowhere
        with self.assertRaisesRegex(ValueError, 'backbone'):
            vendor_config.apply(spec, 'R1', '/routing ospf network add area=area1 network=192.0.2.0/24')
        with self.assertRaisesRegex(ValueError, 'RIP et OSPF'):
            vendor_config.apply(spec, 'R1', '/routing rip network add network=192.0.2.0/24')

    def test_each_refusal_as_routeros_words_it(self):
        spec = mikrotik_routers()
        for line, reply in (('/ip dhcp-server add interface=ether9', 'input does not match any value of interface'),
                            ('/ip pool add ranges=192.0.2.9-192.0.2.1', 'invalid value for argument ranges'),
                            ('/ip pool set 3 ranges=192.0.2.1', 'no such item'),
                            ('/ip firewall nat add action=dst-nat chain=dstnat out-interface=ether2 to-addresses=192.0.2.9',
                             'failure: outgoing interface matching not possible in input and prerouting chains'),
                            ('/ip dhcp-server add address-pool=nowhere interface=ether1', 'input does not match any value of address-pool'),
                            ('/ip dhcp-server lease add address=192.0.2.9 mac-address=zz', 'invalid value for argument mac-address')):
            with self.subTest(line=line):
                with self.assertRaises(ValueError) as caught:
                    vendor_config.apply(spec, 'R1', line)
                self.assertEqual(str(caught.exception).split('\n')[-1], reply)
        self.assertEqual(guest_console.routeros_error('Ligne 1 : /ip pool set 3\nno such item'), 'no such item')
        self.assertEqual(guest_console.routeros_error('R1 : deux ports'), '% R1 : deux ports')  # the lab's own reasons keep « % »

    def test_the_catalogue_prints_are_answered(self):
        for command in ('/ip pool print', '/ip dhcp-server lease print', '/routing ospf neighbor print', '/ip service print'):
            self.assertTrue(routeros_show.known(command))
        self.assertFalse(routeros_show.known('/ip pool print detail'))


def node_spec(changed):
    """The lab a node was taken from (the tests chain their changes on R1 alone)."""
    spec = mikrotik_routers()
    spec['nodes'] = [changed if n['name'] == changed['name'] else n for n in spec['nodes']]
    return validate(spec)


def two_mikrotik_routers():
    """PC1 (DHCP) — R1 — R2 — PC2, both routers MikroTik CCRs, in a stopped lab."""
    spec = blank_project()
    for name in ('R1', 'R2'):
        spec = topology_edit.add_microvm_node(spec, name=name, role='router', kernel='/k', disk='/d', ports=2, model='mikrotik-ccr')
    spec = topology_edit.add_microvm_node(spec, name='PC1', role='host', kernel='/k', disk='/d', ports=1, addresses='dhcp')
    spec = topology_edit.add_microvm_node(spec, name='PC2', role='host', kernel='/k', disk='/d', ports=1, addresses='198.51.100.10/24')
    spec = topology_edit.connect(spec, ('PC1', 'eth0'), ('R1', 'eth0'))
    spec = topology_edit.connect(spec, ('R1', 'eth1'), ('R2', 'eth0'))
    spec = topology_edit.connect(spec, ('PC2', 'eth0'), ('R2', 'eth1'))
    return validate(spec)


R1_LINES = ['/ip address add address=192.168.1.1/24 interface=ether1', '/ip address add address=10.0.0.1/30 interface=ether2',
            '/ip pool add name=lan ranges=192.168.1.10-192.168.1.20',
            '/ip dhcp-server add address-pool=lan disabled=no interface=ether1 name=dhcp1',
            '/ip dhcp-server network add address=192.168.1.0/24 dns-server=198.51.100.53 gateway=192.168.1.1',
            '/ip firewall nat add action=masquerade chain=srcnat out-interface=ether2',
            '/routing rip network add network=192.168.1.0/24', '/routing rip network add network=10.0.0.0/30',
            '/routing rip interface add interface=ether1 passive=yes']
R2_LINES = ['/ip address add address=10.0.0.2/30 interface=ether1', '/ip address add address=198.51.100.1/24 interface=ether2',
            '/routing rip network add network=10.0.0.0/30', '/routing rip network add network=198.51.100.0/24']


class RouterOsConsoleTest(unittest.TestCase):
    def setUp(self):
        self.box = {'spec': two_mikrotik_routers()}
        self.draft = DraftLab(lambda: self.box['spec'], lambda spec: self.box.update(spec=validate(spec)))
        self.consoles = {}

    def console(self, name):
        return self.consoles.setdefault(name, guest_console.Console('mon-lab', name, lambda lab: self.draft))

    def type(self, name, *lines):
        return [self.console(name).line(line) for line in lines]

    def test_a_lease_rip_and_masquerade_on_the_way_and_their_prints(self):
        self.type('R1', *R1_LINES)
        self.type('R2', *R2_LINES)
        self.type('PC2', 'ip route add default via 198.51.100.1')
        self.assertIn('4 packets received', self.type('PC1', 'ping 198.51.100.10')[-1])
        from network_labs.appliances.draft_lab import port_mac
        mac = port_mac(node(self.box['spec'], 'PC1'), 'eth0').upper()
        leases, used, routes = self.type('R1', '/ip dhcp-server lease print', '/ip pool used print', '/routing rip route print')
        self.assertEqual(leases.splitlines()[2].split(), ['0', 'D', '192.168.1.10', mac, 'dhcp1', 'bound'])
        self.assertEqual(used.splitlines()[1].split(), ['lan', '192.168.1.10', 'DHCP', mac])
        self.assertEqual([line.split() for line in routes.splitlines()[2:]],
                         [['0', 'C', '10.0.0.0/30', '1'], ['1', 'C', '192.168.1.0/24', '1'],
                          ['2', 'R', '198.51.100.0/24', '10.0.0.2', '2', '10.0.0.2']])  # a neighbour's network counts 2
        self.assertEqual(self.type('R1', '/ip dhcp-server print')[0].splitlines()[2].split(), ['0', 'dhcp1', 'ether1', 'lan', '10m'])
        nat = self.type('R1', '/ip firewall nat print')[0]
        self.assertEqual(nat, 'Flags: X - disabled, I - invalid, D - dynamic\n'
                              ' 0    chain=srcnat action=masquerade out-interface=ether2 log=no log-prefix=""')
        self.assertIn('interface=ether1 passive=yes receive=v1-2 send=v2', self.type('R1', '/routing rip interface print')[0])

    def test_a_menu_takes_its_lines_and_refuses_what_it_does_not_have(self):
        console = self.console('R1')
        self.assertEqual([console.line('/ip pool'), console.prompt()], ['', '[admin@R1] /ip pool> '])
        console.line('add ranges=192.168.1.50-192.168.1.60')  # RouterOS names it pool1
        self.assertEqual(console.line('print').splitlines()[1].split(), ['0', 'pool1', '192.168.1.50-192.168.1.60'])
        self.assertEqual(console.line('add name=x foo=bar'), 'expected end of command (line 1 column 12)')  # under foo
        self.assertEqual(console.line('/ip pool add name=x foo=bar'), 'expected end of command (line 1 column 21)')
        self.assertEqual(console.line('set pool9 ranges=192.168.1.1'), 'no such item')
        console.line('remove [find name=pool1]')
        self.assertEqual(console.line('print'), ' # NAME                 RANGES')
        self.assertEqual(console.line('/ip dhcp-server add interface=ether7'), 'input does not match any value of interface')

    def test_users_and_services_for_telnet_and_ssh_in_and_out(self):
        self.type('R1', '/ip address add address=10.0.0.1/30 interface=ether2', '/user add group=full name=bob password=Lab123')
        r2 = self.console('R2')
        r2.line('/ip address add address=10.0.0.2/30 interface=ether1')
        opened = r2.line('/system telnet 10.0.0.1')
        self.assertEqual(opened.splitlines()[:3], ['Trying 10.0.0.1...', 'Connected to 10.0.0.1.', "Escape character is '^]'."])
        self.assertIn('MikroTik v6.49.10 (long-term)', opened)
        self.assertEqual(r2.prompt(), 'Login: ')
        r2.line('bob')
        self.assertEqual(r2.line('wrong'), 'Login failed, incorrect username or password\n')
        r2.line('bob')
        r2.line('Lab123')
        self.assertEqual(r2.prompt(), '[bob@R1] > ')
        self.assertIn('bob', r2.line('/user print'))
        r2.line('/quit')
        self.assertEqual(r2.prompt(), '[admin@R2] > ')
        self.assertEqual(r2.line('/system ssh 10.0.0.1 user=bob'), '')  # SSH: the password only
        self.assertEqual(r2.prompt(), 'Password: ')
        r2.line('Lab123')
        self.assertEqual(r2.prompt(), '[bob@R1] > ')
        r2.line('/quit')
        self.type('R1', '/ip service disable telnet')
        self.assertEqual(r2.line('/system telnet 10.0.0.1').splitlines()[-1], remote_login.REFUSED)
        services = self.type('R1', '/ip service print')[0].splitlines()
        self.assertEqual(services[2].split(), ['0', 'X', 'telnet', '23'])
        self.assertEqual(services[6].split(), ['4', 'XI', 'www-ssl', '443', 'none'])  # no certificate in the lab

    def test_ospf_prints(self):
        self.type('R1', '/ip address add address=10.0.0.1/30 interface=ether2',
                  '/routing ospf network add area=backbone network=10.0.0.0/30', '/routing ospf interface add cost=50 interface=ether2')
        instance, networks, interfaces = self.type('R1', '/routing ospf instance print', '/routing ospf network print',
                                                   '/routing ospf interface print')
        self.assertEqual(instance.splitlines()[1], ' 0  * name="default" router-id=10.0.0.1 distribute-default=never')
        self.assertEqual(networks.splitlines()[2].split(), ['0', '10.0.0.0/30', 'backbone'])
        self.assertEqual(interfaces.splitlines()[2].split(), ['0', 'ether2', '50', '1', 'point-to-point', 'none'])


if __name__ == '__main__':
    unittest.main()
