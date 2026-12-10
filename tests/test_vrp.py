"""Huawei VRP on the lab's routers and switches: its configuration read and written back, what it drives (ACL, NAT,
DHCP and relay, VRRP, RIP, STP, Eth-Trunk, port security, Vlanif), its views and their prompts, each line checked as it
is typed, its displays and their filters, telnet and stelnet into it."""
import unittest

from network_labs.appliances import (acl, dhcp, guest_console, ios_nat, ios_relay, microvm, port_guard, remote_login, rip,
                                     svi, topology_edit, vendor_config)
from network_labs.appliances.draft_lab import DraftLab
from network_labs.appliances.spec import validate
from network_labs.appliances.ui_quick import blank_project

ROUTER = '''system-view
acl number 3000
 rule 5 deny tcp destination-port eq www
 rule permit ip
quit
acl 2000
 rule permit source 10.0.0.0 0.255.255.255
quit
acl name WEB advance
 rule deny icmp source 192.0.2.0 0.0.255.255 destination any
quit
dhcp enable
ip pool LAN
 gateway-list 192.0.2.1
 network 192.0.2.0 mask 255.255.255.0
 excluded-ip-address 192.0.2.2 192.0.2.99
 dns-list 192.0.2.53
 lease day 2 hour 0 minute 0
quit
nat address-group 1 203.0.113.1 203.0.113.1
interface GigabitEthernet0/0/0
 traffic-filter inbound acl 3000
 dhcp select global
 vrrp vrid 1 virtual-ip 192.0.2.254
 vrrp vrid 1 priority 120
 vrrp vrid 1 preempt-mode disable
quit
interface GigabitEthernet0/0/1
 nat outbound 2000
 nat static global 203.0.113.2 inside 192.0.2.20
quit
user-interface vty 0 4
 authentication-mode aaa
 protocol inbound ssh
quit
aaa
 local-user admin password irreversible-cipher Huawei@123
 local-user admin privilege level 15
 local-user admin service-type ssh telnet
quit
stelnet server enable
return'''

SWITCH = '''system-view
vlan batch 10 20
vlan 10
 description users
quit
stp mode stp
stp root primary
stp bpdu-protection
interface Eth-Trunk1
 mode lacp
 port link-type trunk
 port trunk allow-pass vlan 10 20
quit
interface GigabitEthernet0/0/3
 undo port default vlan
 eth-trunk 1
quit
interface GigabitEthernet0/0/4
 undo port link-type
 eth-trunk 1
quit
interface GigabitEthernet0/0/1
 port link-type access
 port default vlan 10
 stp edged-port enable
 port-security enable
 port-security max-mac-num 2
 port-security protect-action shutdown
 port-security mac-address sticky
quit
interface GigabitEthernet0/0/2
 stp cost 30000
 stp port priority 64
quit
interface Vlanif10
 ip address 10.10.0.1 255.255.255.0
quit
interface Vlanif20
 ip address 10.20.0.1 255.255.255.0
quit
ip route-static 0.0.0.0 0.0.0.0 10.10.0.254
return'''


def node(spec, name):
    return next(n for n in spec['nodes'] if n['name'] == name)


def huawei_routers():
    spec = microvm.router_chain_example('/k', '/d')
    for found in spec['nodes']:
        if found['name'] in ('R1', 'R2'):
            found['model'] = 'huawei-ar6120'
    return validate(spec)


def huawei_switch():
    spec = microvm.switch_vlan_example('/k', '/d')
    node(spec, 'SW1')['model'] = 'huawei-s5700'
    return validate(spec)


def packet(port, **fields):
    return {'source': '192.0.2.5', 'destination': '8.8.8.8', 'protocol': 'tcp', **fields}


class VrpConfigurationTest(unittest.TestCase):
    """The configuration as VRP writes it: read, written back unchanged, and what the lab's mechanisms take from it."""

    def applied(self, spec, name, text):
        changed = vendor_config.apply(spec, name, text)
        self.assertEqual(vendor_config.apply(changed, name, vendor_config.render(changed, name)), changed)  # read back whole
        return changed, node(changed, name)

    def test_router_services_round_trip_and_drive_the_mechanisms(self):
        spec, r1 = self.applied(huawei_routers(), 'R1', ROUTER)
        rendered = vendor_config.render(spec, 'R1')
        for line in ('acl number 3000\n rule 5 deny tcp destination-port eq www\n rule 10 permit ip\n#',  # VRP numbers by 5
                     'acl name WEB 3999\n',  # a named list takes a number from 3999 down
                     ' nat static global 203.0.113.2 inside 192.0.2.20 netmask 255.255.255.255\n nat outbound 2000\n',
                     '#\n stelnet server enable\n#', 'user-interface vty 0 4\n authentication-mode aaa\n protocol inbound ssh\n'):
            self.assertIn(line, rendered)
        self.assertEqual(acl.evaluate(r1, 'eth0', packet('eth0', dport=80)), 'deny')
        self.assertEqual(acl.evaluate(r1, 'eth0', packet('eth0', dport=22)), 'permit')
        self.assertEqual([entry['type'] for entry in ios_nat.entries(r1)], ['dnat', 'snat', 'masquerade'])  # static, then easy IP
        self.assertEqual(dhcp.pools(r1), [{'interface': 'eth0', 'start': '192.0.2.100', 'end': '192.0.2.254',
                                          'router': '192.0.2.1', 'dns': ['192.0.2.53'], 'lease_seconds': 172800,
                                          'reservations': []}])
        self.assertEqual((remote_login.transports(r1), remote_login.login(r1)), ({'ssh'}, 'local'))
        self.assertTrue(remote_login.user_ok(r1, 'admin', 'Huawei@123', 'ssh'))
        self.assertFalse(remote_login.user_ok(r1, 'admin', 'huawei@123', 'ssh'))

    def test_a_packet_no_rule_matches_passes_a_vrp_acl(self):
        _, r1 = self.applied(huawei_routers(), 'R1', 'system-view\nacl number 3001\n rule 5 deny tcp destination-port eq www\n'
                                                     'quit\ninterface GE0/0/0\n traffic-filter inbound acl 3001\nreturn')
        self.assertEqual(acl.evaluate(r1, 'eth0', packet('eth0', dport=80)), 'deny')
        self.assertEqual(acl.evaluate(r1, 'eth0', packet('eth0', dport=443)), 'permit')  # VRP permits what no rule matches

    def test_relay_rip_and_an_interface_pool(self):
        _, r1 = self.applied(huawei_routers(), 'R1', '''system-view
dhcp enable
interface GigabitEthernet0/0/0
 dhcp select relay
 dhcp relay server-ip 203.0.113.2
quit
rip 1
 version 2
 network 192.0.2.0
 network 203.0.113.0
 silent-interface GigabitEthernet0/0/0
quit
return''')
        self.assertEqual(ios_relay.helpers(r1), {'eth0': '203.0.113.2'})
        self.assertEqual(rip.process(r1), {'router_id': '203.0.113.1', 'version': 2, 'interfaces': [
            {'port': 'eth0', 'passive': True}, {'port': 'eth1', 'passive': False}]})
        _, r1 = self.applied(huawei_routers(), 'R1', '''system-view
dhcp enable
interface GigabitEthernet0/0/0
 dhcp select interface
 dhcp server lease day 0 hour 12 minute 0
 dhcp server dns-list 192.0.2.53 192.0.2.54
 dhcp server excluded-ip-address 192.0.2.2 192.0.2.9
quit
return''')
        pool, = dhcp.pools(r1)
        self.assertEqual((pool['start'], pool['end'], pool['router'], pool['dns'], pool['lease_seconds']),
                         ('192.0.2.10', '192.0.2.254', '192.0.2.1', ['192.0.2.53', '192.0.2.54'], 43200))

    def test_a_pool_needs_dhcp_enable_and_a_rip_network_its_class(self):
        for text, said in (('interface GE0/0/0\ndhcp select global', 'Error: Please enable DHCP in the system view first.'),
                           ('rip 1\nnetwork 10.1.2.3', 'network prend le réseau par classe')):
            with self.assertRaisesRegex(ValueError, said):
                vendor_config.apply(huawei_routers(), 'R1', f'system-view\n{text}\nreturn')

    def test_a_shut_port_keeps_its_pool_and_undo_dhcp_enable_takes_the_ports_dhcp_lines(self):
        text = 'system-view\ndhcp enable\ninterface GE0/0/0\ndhcp select interface\ndhcp server lease day 3\nquit\n' \
               'ip pool LAN\ngateway-list 192.0.2.1\nnetwork 192.0.2.0 mask 255.255.255.0\nquit\nreturn'
        spec, r1 = self.applied(huawei_routers(), 'R1', text)
        self.assertEqual((r1['dhcp_server']['name'], r1['dhcp_server']['lease_seconds']), ('GE0.0.0', 3 * 86400))
        # Shut down later, the port keeps its interface pool (display ip pool lists it): the lab says the same, read back.
        spec, r1 = self.applied(spec, 'R1', 'system-view\ninterface GE0/0/0\nshutdown\nreturn')
        self.assertEqual(r1['dhcp_server']['name'], 'GE0.0.0')
        # « undo dhcp enable » deletes the DHCP configuration (Huawei): the ports' dhcp lines, which need DHCP enabled, go
        # with it, so the configuration still reads back. The global pool stays (the lab takes it without dhcp enable).
        spec, r1 = self.applied(spec, 'R1', 'system-view\nundo dhcp enable\nreturn')
        self.assertIsNone(r1['dhcp_server'])
        self.assertEqual([line for line in r1['cli_config']['interfaces'].get('eth0', []) if line.startswith('dhcp ')], [])
        self.assertIn('ip pool LAN\n gateway-list 192.0.2.1', vendor_config.render(spec, 'R1'))

    def test_switch_stp_eth_trunk_port_security_and_vlanif(self):
        _, sw = self.applied(huawei_switch(), 'SW1', SWITCH)
        self.assertEqual(port_guard.policy(sw), {'eth0': {'secure': True, 'maximum': 2, 'violation': 'shutdown',
                                                          'bpduguard': True, 'macs': [], 'sticky': True}})  # edged + protection
        tree = sw['spanning_tree']
        self.assertEqual((tree['priority'], tree['ports']['eth0']['cost'], tree['ports']['bond1']['cost']), (0, 20000, 10000))
        self.assertEqual((tree['ports']['eth1']['cost'], tree['ports']['eth1']['priority']), (30000, 64))
        self.assertEqual(sw['port_channels'], {'bond1': {'members': ['eth2', 'eth3'], 'mode': 'active', 'min_links': 1}})
        self.assertEqual([(found['vlan'], found['address']) for found in svi.routed(sw)], [(10, '10.10.0.1/24'), (20, '10.20.0.1/24')])
        self.assertEqual([str(route[1]) for route in svi.static_routes(sw)], ['10.10.0.254'])

    def test_eth_trunk_rules(self):
        trunk = 'system-view\ninterface Eth-Trunk1\nmode lacp\nquit\ninterface GE0/0/3\n'
        with self.assertRaisesRegex(ValueError, 'The port has VLAN settings of its own'):  # GE0/0/3 is in VLAN 20
            vendor_config.apply(huawei_switch(), 'SW1', trunk + 'eth-trunk 1\nreturn')
        _, sw = self.applied(huawei_switch(), 'SW1', trunk + 'undo port default vlan\neth-trunk 1\nundo eth-trunk\nreturn')
        self.assertEqual((sw['port_channels']['bond1']['members'], sw['switchports']['eth2']), ([], {'mode': 'access', 'vlan': 1}))
        for line, said in (('least active-linknumber 2', 'least active-linknumber 1 seulement'),
                           ('mode manual load-balance', 'le mode manuel n’est pas pris en charge')):
            with self.assertRaisesRegex(ValueError, said):
                vendor_config.apply(huawei_switch(), 'SW1', f'system-view\ninterface Eth-Trunk1\n{line}\nreturn')

    def test_vlan_batch_bounds_and_the_default_vlan(self):
        for typed in ('vlan batch 1 to 99999999', 'vlan batch 30 to 20', 'vlan batch 4095'):
            with self.assertRaisesRegex(ValueError, "Error: Wrong parameter found at '\\^' position."):
                vendor_config.apply(huawei_switch(), 'SW1', f'system-view\n{typed}\nreturn')
        for typed in ('undo vlan 1', 'undo vlan batch 1 to 3'):
            with self.assertRaisesRegex(ValueError, 'le VLAN 1 \\(VLAN par défaut\\) ne se supprime pas'):
                vendor_config.apply(huawei_switch(), 'SW1', f'system-view\n{typed}\nreturn')
        _, sw = self.applied(huawei_switch(), 'SW1', 'system-view\nvlan batch 1002 1003\nundo vlan 1002\nreturn')
        self.assertEqual(sw['vlans'], [1, 10, 20, 1003])  # 1002 to 1005 are VLANs as any other on VRP

    def test_trunk_allow_pass_adds_to_the_list(self):
        _, sw = self.applied(huawei_switch(), 'SW1', 'system-view\ninterface GE0/0/4\nport trunk allow-pass vlan 30\nreturn')
        self.assertEqual(sw['switchports']['eth3']['allowed'], [10, 20, 30])  # VRP adds, where IOS « allowed vlan » replaces
        _, sw = self.applied(huawei_switch(), 'SW1', 'system-view\ninterface GE0/0/4\nundo port trunk allow-pass vlan 10\nreturn')
        self.assertEqual(sw['switchports']['eth3']['allowed'], [20])


def two_huawei_routers():
    """PC1 (DHCP) — R1 — R2 — PC2, every router a Huawei AR6120, in a stopped lab."""
    spec = blank_project()
    for name in ('R1', 'R2'):
        spec = topology_edit.add_microvm_node(spec, name=name, role='router', kernel='/k', disk='/d', ports=2, model='huawei-ar6120')
    spec = topology_edit.add_microvm_node(spec, name='PC1', role='host', kernel='/k', disk='/d', ports=1, addresses='dhcp')
    spec = topology_edit.add_microvm_node(spec, name='PC2', role='host', kernel='/k', disk='/d', ports=1, addresses='198.51.100.10/24')
    spec = topology_edit.connect(spec, ('PC1', 'eth0'), ('R1', 'eth0'))
    spec = topology_edit.connect(spec, ('R1', 'eth1'), ('R2', 'eth0'))
    spec = topology_edit.connect(spec, ('PC2', 'eth0'), ('R2', 'eth1'))
    return validate(spec)


R1_LINES = ['system-view', 'dhcp enable', 'interface GE0/0/0', 'ip address 192.168.1.1 255.255.255.0', 'undo shutdown',
            'dhcp select global', 'vrrp vrid 1 virtual-ip 192.168.1.254', 'vrrp vrid 1 priority 120', 'quit',
            'interface GE0/0/1', 'ip address 10.0.0.1 255.255.255.252', 'undo shutdown', 'nat outbound 2000', 'quit',
            'acl number 2000', 'rule 5 permit source 192.168.1.0 0.0.0.255', 'quit',
            'ip pool LAN', 'gateway-list 192.168.1.1', 'network 192.168.1.0 mask 255.255.255.0',
            'excluded-ip-address 192.168.1.101 192.168.1.253', 'dns-list 198.51.100.53', 'lease day 2 hour 12', 'quit',
            'rip 1', 'version 2', 'network 192.168.1.0', 'network 10.0.0.0', 'silent-interface GE0/0/0', 'quit', 'return']
R2_LINES = ['system-view', 'interface GE0/0/0', 'ip address 10.0.0.2 255.255.255.252', 'undo shutdown', 'quit',
            'interface GE0/0/1', 'ip address 198.51.100.1 255.255.255.0', 'undo shutdown', 'quit',
            'rip 1', 'version 2', 'network 10.0.0.0', 'network 198.51.100.0', 'quit', 'return']


class StoppedLabTest(unittest.TestCase):
    def setUp(self):
        self.box = {'spec': self.lab()}
        self.draft = DraftLab(lambda: self.box['spec'], lambda spec: self.box.update(spec=validate(spec)))
        self.consoles = {}

    def lab(self):
        return two_huawei_routers()

    def console(self, name):
        return self.consoles.setdefault(name, guest_console.Console('mon-lab', name, lambda lab: self.draft))

    def type(self, name, *lines):
        return [self.console(name).line(line) for line in lines]

    def node(self, name):
        return node(self.box['spec'], name)


class VrpConsoleTest(StoppedLabTest):
    def test_each_view_has_its_prompt_and_display_this(self):
        console = self.console('R1')
        for typed, prompt in (('system-view', '[R1]'), ('acl number 3000', '[R1-acl-adv-3000]'), ('quit', '[R1]'),
                              ('acl name WEB advance', '[R1-acl-adv-WEB]'), ('quit', '[R1]'), ('acl 2000', '[R1-acl-basic-2000]'),
                              ('dhcp enable', '[R1]'),  # a system-view command leaves the view, as on VRP
                              ('ip pool LAN', '[R1-ip-pool-LAN]'), ('network 192.168.1.0 mask 255.255.255.0', '[R1-ip-pool-LAN]'),
                              ('rip 1', '[R1-rip-1]'), ('user-interface vty 0 4', '[R1-ui-vty0-4]'),
                              ('user-interface console 0', '[R1-ui-console0]'), ('aaa', '[R1-aaa]'),
                              ('interface GE0/0/1', '[R1-GigabitEthernet0/0/1]')):
            console.line(typed)
            self.assertEqual(console.prompt(), prompt, typed)
        console.line('ip pool LAN')
        self.assertEqual(console.line('display this'), '#\nip pool LAN\n network 192.168.1.0 mask 255.255.255.0\n#\nreturn')
        reply = console.line('dis ip ?')  # the words that may follow, abbreviations read as VRP reads them
        for word in ('pool', 'routing-table', 'interface'):
            self.assertIn(word, reply)

    def test_a_refused_line_is_said_at_once_and_the_view_keeps_the_others(self):
        console = self.console('R1')
        replies = [console.line(line) for line in ('system-view', 'interface GE0/0/0', 'ip address 192.168.1.1 255.255.255.0',
                                                   'dhcp select global', 'vrrp vrid 1 virtual-ip 192.168.1.254')]
        self.assertEqual(replies[3], 'Error: Please enable DHCP in the system view first.')
        self.assertEqual(console.prompt(), '[R1-GigabitEthernet0/0/0]')  # still in the view
        self.assertEqual(console.line('foo bar'), ' ' * 25 + "^\nError: Unrecognized command found at '^' position.")
        self.assertEqual(console.line('ip address 1.2.3 255.255.255.0'),
                         ' ' * 36 + "^\nError: Wrong parameter found at '^' position.")  # under 1.2.3
        console.line('quit')
        self.assertEqual(self.node('R1')['interfaces']['eth0'], '192.168.1.1/24')  # the view's other lines are kept
        self.assertIn(' vrrp vrid 1 virtual-ip 192.168.1.254', vendor_config.render(self.box['spec'], 'R1'))
        self.assertEqual(console.line('ip route-static 10.9.0.0 16'), ' ' * 31 + "^\nError: Incomplete command found at '^' position.")

    def test_displays_and_their_filters(self):
        self.type('R1', *R1_LINES)
        self.type('R2', *R2_LINES)
        self.type('PC2', 'ip route add default via 198.51.100.1')
        self.assertIn('4 packets received', self.type('PC1', 'ping 198.51.100.10')[-1])  # a lease, RIP and easy IP on the way
        pool = self.type('R1', 'display ip pool name LAN used')[0]
        self.assertIn('Network LABS : le serveur DHCP de la micro-VM distribue 192.168.1.2 - 192.168.1.100.', pool)
        self.assertRegex(pool, r'\n +1 +192\.168\.1\.2 +\S* +Used')
        self.assertRegex(self.type('R1', 'display ip pool')[0], r'Used +:1 +Idle +:98')
        self.assertRegex(self.type('R1', 'display vrrp brief')[0], r'1 +Master +GE0/0/0 +Normal +192\.168\.1\.254')
        routes = self.type('R1', 'display rip 1 route')[0]
        self.assertIn('Peer 10.0.0.2  on GigabitEthernet0/0/1', routes)
        self.assertRegex(routes, r'198\.51\.100\.0/24 +10\.0\.0\.2 +1 +0 +RA')
        self.assertRegex(self.type('R1', 'dis ip routing-table')[0], r'198\.51\.100\.0/24 +RIP +100 +1 +RD +10\.0\.0\.2')
        self.assertRegex(self.type('R1', 'display nat outbound')[0], r'GigabitEthernet0/0/1 +2000 +10\.0\.0\.1 +easyip')
        self.assertIn('Basic ACL 2000, 1 rule\nAcl\'s step is 5\n rule 5 permit source 192.168.1.0 0.0.0.255',
                      self.type('R1', 'display acl all')[0])
        self.assertEqual(self.type('R1', 'dis cur | inc sysname'), [' sysname R1'])
        self.assertEqual(self.type('R1', 'display current-configuration | include ^rip|^acl'), ['acl number 2000\nrip 1'])
        self.assertEqual(self.type('R1', 'display current-configuration interface GE0/0/1')[0],
                         '#\ninterface GigabitEthernet0/0/1\n ip address 10.0.0.1 255.255.255.252\n nat outbound 2000\n#\nreturn')
        self.assertIn("Error: Wrong parameter found at '^' position.",
                      self.type('R1', 'display current-configuration interface GE0/0/7')[0])
        self.assertIn("Error: Unrecognized command found at '^' position.", self.type('R1', 'display stp')[0])  # a router's

    def test_a_typed_sysname_is_the_prompt_and_the_configurations(self):
        self.type('R1', 'system-view', 'sysname EDGE')
        self.assertEqual(self.console('R1').prompt(), '[EDGE]')
        self.type('R1', 'return')
        self.assertEqual(self.type('R1', 'display current-configuration | include sysname'), [' sysname EDGE'])
        text = vendor_config.render(self.box['spec'], 'R1')
        self.assertEqual(vendor_config.apply(self.box['spec'], 'R1', text), self.box['spec'])  # it reads back as it is

    def test_a_pool_without_a_gateway_list_is_counted_and_says_whether_it_serves(self):
        self.type('R1', 'system-view', 'ip pool LAN', 'network 192.168.1.0 mask 255.255.255.0', 'return')
        self.assertIn('ce pool ne distribue rien : DHCP n’est pas activé', self.type('R1', 'display ip pool name LAN')[0])
        self.type('R1', 'system-view', 'dhcp enable', 'return')
        self.assertRegex(self.type('R1', 'display ip pool')[0], r'Gateway-0 +: -\n[\s\S]*Total +:254\n +Used +:0 +Idle +:254')
        self.assertIn('il faut « dhcp select global » sur le port de son réseau', self.type('R1', 'display ip pool name LAN')[0])
        self.type('R1', 'system-view', 'interface GE0/0/0', 'ip address 192.168.1.1 255.255.255.0', 'dhcp select global', 'return')
        pool = self.type('R1', 'display ip pool name LAN')[0]
        self.assertRegex(pool, r'192\.168\.1\.1 +192\.168\.1\.254 +254 +\d+ +\d+ +1\n')  # the router's own address: not handed out
        self.assertIn('le serveur DHCP de la micro-VM distribue 192.168.1.2 - 192.168.1.254.', pool)

    def test_telnet_and_stelnet_into_a_huawei_router_with_aaa(self):
        self.type('R1', 'system-view', 'interface GE0/0/0', 'ip address 192.168.1.1 255.255.255.0', 'quit',
                  'interface GE0/0/1', 'ip address 10.0.0.1 255.255.255.252', 'quit', 'user-interface vty 0 4',
                  'authentication-mode aaa', 'quit', 'aaa', 'local-user admin password irreversible-cipher Lab@1234',
                  'local-user admin service-type telnet', 'quit', 'return')
        self.type('R2', 'system-view', 'interface GE0/0/0', 'ip address 10.0.0.2 255.255.255.252', 'quit', 'return')
        r2 = self.console('R2')
        self.assertIn('Login authentication', r2.line('telnet 10.0.0.1'))
        self.assertEqual(r2.prompt(), 'Username: ')
        r2.line('admin')
        self.assertEqual(r2.line('wrong'), 'Error: Local authentication is rejected.\n')
        r2.line('admin')
        r2.line('Lab@1234')
        self.assertEqual(r2.prompt(), '<R1>')
        self.assertIn('closed by foreign host', r2.line('quit'))
        self.assertIn('Connection refused', r2.line('stelnet 10.0.0.1'))  # no stelnet server, no ssh user yet
        self.type('R1', 'system-view', 'stelnet server enable', 'aaa', 'local-user admin service-type telnet ssh', 'return')
        self.assertIn('Connected to 10.0.0.1', r2.line('stelnet 10.0.0.1'))
        r2.line('admin')
        r2.line('Lab@1234')
        self.assertEqual(r2.prompt(), '<R1>')


class VrpSwitchConsoleTest(StoppedLabTest):
    def lab(self):
        """PC1 — SW1 ═ SW2 — PC2: two S5700, an Eth-Trunk of two links and one more link between them."""
        spec = blank_project()
        for name in ('SW1', 'SW2'):
            spec = topology_edit.add_microvm_node(spec, name=name, role='switch', kernel='/k', disk='/d', ports=6, model='huawei-s5700')
        for index, name in enumerate(('PC1', 'PC2')):
            spec = topology_edit.add_microvm_node(spec, name=name, role='host', kernel='/k', disk='/d', ports=1,
                                                  addresses=f'10.0.0.{index + 1}/24')
        spec = topology_edit.connect(spec, ('PC1', 'eth0'), ('SW1', 'eth0'))
        spec = topology_edit.connect(spec, ('PC2', 'eth0'), ('SW2', 'eth0'))
        for port in ('eth1', 'eth2', 'eth3'):
            spec = topology_edit.connect(spec, ('SW1', port), ('SW2', port))
        return validate(spec)

    def test_switch_views_and_displays(self):
        for name in ('SW1', 'SW2'):
            self.type(name, 'system-view', 'interface Eth-Trunk1', 'mode lacp', 'quit', 'interface GE0/0/2', 'eth-trunk 1', 'quit',
                      'interface GE0/0/3', 'eth-trunk 1', 'quit', 'return')
        sw1 = self.console('SW1')
        for typed, prompt in (('system-view', '[SW1]'), ('stp root primary', '[SW1]'), ('vlan 10', '[SW1-vlan10]'),
                              ('description Ventes', '[SW1-vlan10]'), ('interface Eth-Trunk1', '[SW1-Eth-Trunk1]'),
                              ('interface Vlanif10', '[SW1-Vlanif10]'), ('interface GE0/0/1', '[SW1-GigabitEthernet0/0/1]')):
            sw1.line(typed)
            self.assertEqual(sw1.prompt(), prompt, typed)
        self.type('SW1', 'stp edged-port enable', 'port-security enable', 'port-security mac-address sticky', 'quit',
                  'stp bpdu-protection', 'return')
        self.assertIn('4 packets received', self.type('PC1', 'ping 10.0.0.2')[-1])
        brief = self.type('SW2', 'display stp brief')[0]  # SW1 is the root: SW2 blocks its single link, the trunk forwards
        self.assertRegex(brief, r'0 +GigabitEthernet0/0/4 +ALTE +DISCARDING +NONE')
        self.assertRegex(brief, r'0 +Eth-Trunk1 +ROOT +FORWARDING +NONE')
        self.assertIn('BPDU-Protection     :Enabled', self.type('SW1', 'display stp')[0])
        trunk = self.type('SW1', 'display eth-trunk 1')[0]
        self.assertIn('Operate status: up          Number Of Up Port In Trunk: 2', trunk)
        self.assertRegex(trunk, r'GigabitEthernet0/0/2 +Selected +1GE\nGigabitEthernet0/0/3 +Selected +1GE')
        self.assertRegex(self.type('SW1', 'display mac-address sticky')[0], r'\S{4}-\S{4}-\S{4} 1 +- +- +GE0/0/1 +sticky')
        self.assertRegex(self.type('SW1', 'display interface brief')[0],
                         r'Eth-Trunk1 +up +up\n  GigabitEthernet0/0/2 +up +up\n  GigabitEthernet0/0/3 +up +up\n')
        vlans = self.type('SW1', 'display vlan')[0]
        self.assertIn('Eth-Trunk1(U)', vlans)
        self.assertRegex(vlans, r'10 +enable +default +enable +disable +Ventes')
        self.assertIn('Eth-Trunk1', self.type('SW1', 'display vlan | include Eth-Trunk')[0])


if __name__ == '__main__':
    unittest.main()
