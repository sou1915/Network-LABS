"""The ARP table on Junos, VRP, RouterOS, FortiOS and PAN-OS: the guest kernel's neighbours in each vendor's layout, on the
ports and on the VLAN subinterfaces of a router-on-a-stick."""
import unittest
from unittest import mock

from network_labs.appliances import guest_console, vendor_arp
from network_labs.appliances.draft_lab import DraftLab
from network_labs.appliances.microvm import router_chain_example, router_on_a_stick_example
from network_labs.appliances.spec import validate

ADDRESSES = ('1: lo: <LOOPBACK,UP,LOWER_UP> mtu 65536\n    link/loopback 00:00:00:00:00:00 brd 00:00:00:00:00:00\n'
             '    inet 127.0.0.1/8 scope host lo\n'
             '2: eth0: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500\n    link/ether 02:00:00:00:01:00 brd ff:ff:ff:ff:ff:ff\n'
             '    inet 192.0.2.1/24 scope global eth0\n'
             '3: eth1: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500\n    link/ether 02:00:00:00:01:01 brd ff:ff:ff:ff:ff:ff\n'
             '    inet 203.0.113.1/30 scope global eth1\n')
# Two resolved neighbours, one static; an unanswered address and an IPv6 neighbour are left out.
NEIGHBORS = ('203.0.113.2 dev eth1 lladdr 02:00:00:00:02:00 REACHABLE\n192.0.2.10 dev eth0 lladdr 02:00:00:00:03:00 STALE\n'
             '192.0.2.99 dev eth0  FAILED\nfe80::1 dev eth0 lladdr 02:00:00:00:03:00 router STALE\n'
             '192.0.2.20 dev eth0 lladdr 02:00:00:00:04:00 PERMANENT\n')


def table(model, syntax, command):
    node = {'name': 'R1', 'model': model, 'role': 'router', 'interfaces': {'eth0': '192.0.2.1/24', 'eth1': '203.0.113.1/30'}}
    return vendor_arp.table(syntax, command, node, ADDRESSES, NEIGHBORS)


class LayoutTest(unittest.TestCase):
    def test_junos_lists_what_it_learned_by_unit(self):
        self.assertEqual(table('juniper-mx204', 'junos', 'show arp'),
                         'MAC Address       Address         Name                      Interface               Flags\n'
                         '02:00:00:00:03:00 192.0.2.10      192.0.2.10                xe-0/0/0.0              none\n'
                         '02:00:00:00:04:00 192.0.2.20      192.0.2.20                xe-0/0/0.0              permanent\n'
                         '02:00:00:00:02:00 203.0.113.2     203.0.113.2               xe-0/0/1.0              none\n'
                         'Total entries: 3')
        self.assertEqual(table('juniper-mx204', 'junos', 'show arp no-resolve').splitlines()[:2],
                         ['MAC Address       Address         Interface               Flags',
                          '02:00:00:00:03:00 192.0.2.10      xe-0/0/0.0              none'])

    def test_vrp_lists_its_own_addresses_too(self):
        self.assertEqual(table('huawei-ar6120', 'vrp', 'display arp'),
                         'IP ADDRESS      MAC ADDRESS     EXPIRE(M) TYPE        INTERFACE      VPN-INSTANCE\n'
                         '                                          VLAN/CEVLAN PVC\n' + '-' * 78 + '\n'
                         '192.0.2.1       0200-0000-0100            I -         GE0/0/0\n'
                         '192.0.2.10      0200-0000-0300  20        D-0         GE0/0/0\n'
                         '192.0.2.20      0200-0000-0400            S--         GE0/0/0\n'
                         '203.0.113.1     0200-0000-0101            I -         GE0/0/1\n'
                         '203.0.113.2     0200-0000-0200  20        D-0         GE0/0/1\n' + '-' * 78 + '\n'
                         'Total:5         Dynamic:2       Static:1     Interface:2')

    def test_routeros_fortios_and_pan_os(self):
        self.assertEqual(table('mikrotik-ccr', 'routeros', '/ip arp print').splitlines()[1:3],
                         [' #    ADDRESS         MAC-ADDRESS       INTERFACE', ' 0 DC 192.0.2.10      02:00:00:00:03:00 ether1'])
        self.assertEqual(table('fortigate', 'fortios', 'get system arp').splitlines()[:2],
                         ['Address           Age(min)   Hardware Addr      Interface',
                          '192.0.2.10        0          02:00:00:00:03:00 port1'])
        pan = table('palo-alto', 'panos', 'show arp all').splitlines()
        self.assertEqual(pan[3:5], ['total ARP entries in table :        3', 'total ARP entries shown :           3'])
        self.assertEqual(pan[-3:-1], ['ethernet1/1       192.0.2.10      02:00:00:00:03:00 ethernet1/1         c      1800',
                                      'ethernet1/1       192.0.2.20      02:00:00:00:04:00 ethernet1/1         s      1800'])

    def test_which_commands(self):
        self.assertEqual(vendor_arp.wanted('vrp', 'dis   arp'), 'display arp')  # VRP abbreviates, as do Junos and RouterOS
        self.assertEqual(vendor_arp.wanted('junos', 'sh arp no-r'), 'show arp no-resolve')
        self.assertEqual(vendor_arp.wanted('routeros', '/ip arp pr'), '/ip arp print')
        self.assertIsNone(vendor_arp.wanted('panos', 'sh arp all'))  # PAN-OS wants whole words
        self.assertIsNone(vendor_arp.wanted('ios', 'show arp'))  # ios_exec answers IOS and EOS
        self.assertEqual(vendor_arp.wanted('panos', 'show arp all'), 'show arp all')


class TerminalTest(unittest.TestCase):
    """Typed in each brand's terminal, the stopped lab: the router chain's R1, neighbours given as a running guest has them."""
    def console(self, model):
        spec = router_chain_example('/k', '/d')
        node = next(n for n in spec['nodes'] if n['name'] == 'R1')
        node['model'] = model
        if model in ('fortigate', 'palo-alto'):
            node.update(role='firewall', firewall={'default': 'accept', 'stateful': True, 'rules': [], 'nat': []})
        box = {'spec': validate(spec)}
        lab = DraftLab(lambda: box['spec'], lambda changed: box.update(spec=validate(changed)))
        return guest_console.Console('chain', 'R1', lambda name: lab)

    def test_each_brand_answers_its_arp_command(self):
        original = DraftLab.query_node

        def query(lab, name, operation):
            learned = '203.0.113.2 dev eth1 lladdr 02:00:00:00:02:00 REACHABLE\n'
            return learned if operation == 'neighbors' else original(lab, name, operation)
        cases = {'juniper-mx204': 'show arp | match 203.0.113.2', 'huawei-ar6120': 'dis arp', 'mikrotik-ccr': 'ip arp print',
                 'fortigate': 'get system arp', 'palo-alto': 'show arp all'}
        with mock.patch.object(DraftLab, 'query_node', query):
            for model, command in cases.items():
                with self.subTest(model=model):
                    shown = self.console(model).line(command)
                    self.assertIn('203.0.113.2', shown)
                    self.assertIn('02:00:00:00:02:00' if model != 'huawei-ar6120' else '0200-0000-0200', shown)
        self.assertEqual(self.console('juniper-mx204').line('show arp').splitlines()[-1], 'Total entries: 0')  # nothing sent yet

    def test_a_router_on_a_stick_lists_what_its_subinterfaces_learned(self):
        cases = {'huawei-ar6120': ('ping 192.0.2.10', 'dis arp', 'GE0/0/0.10'),
                 'juniper-mx204': ('ping 192.0.2.10 count 1', 'show arp', 'xe-0/0/0.10 '),
                 'mikrotik-ccr': ('/ping 192.0.2.10 count=1', '/ip arp print', 'ether1.10')}
        for model, (ping, command, port) in cases.items():
            with self.subTest(model=model):
                spec = router_on_a_stick_example('/k', '/d')
                next(n for n in spec['nodes'] if n['name'] == 'R1')['model'] = model
                box = {'spec': validate(spec)}
                lab = DraftLab(lambda: box['spec'], lambda changed: box.update(spec=validate(changed)), learned={})
                console = guest_console.Console('stick', 'R1', lambda name: lab)
                console.line(ping)
                learned = [line for line in console.line(command).splitlines() if '192.0.2.10 ' in line]
                self.assertEqual(len(learned), 1)
                self.assertIn(port, learned[0])
                if model == 'juniper-mx204':  # a VLAN subinterface is the port's unit: xe-0/0/0.10, not xe-0/0/0.10.0
                    self.assertEqual(console.line('show interfaces terse').splitlines()[1:],
                                     ['xe-0/0/0                up    up', 'xe-0/0/0.10             up    up   inet     192.0.2.1/24',
                                      'xe-0/0/0.20             up    up   inet     198.51.100.1/24'])
                    self.assertIn('>  via xe-0/0/0.10\n', console.line('show route'))


if __name__ == '__main__':
    unittest.main()
