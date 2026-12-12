"""Loopback interfaces on IOS routers (a 2911 and a CSR1000V): created by `interface loopback`,
always up unless shut, answering pings, and listed where a real router lists them."""

import unittest

from helpers import Console, cable, pc, ping, router_port

from netlabs.engine.events import Note
from netlabs.lab import Lab

LOG = '*Mar  1 00:00:{:06.3f}: '
CREATED = '%LINEPROTO-5-UPDOWN: Line protocol on Interface Loopback0, changed state to up'


class LoopbackTest(unittest.TestCase):
    model, port = 'cisco-2911', 'GigabitEthernet0/0'

    def setUp(self):
        self.lab = Lab()
        router = self.lab.add(self.model, 'R1')
        pc(self.lab, 'PC1', '192.168.1.10/24', '192.168.1.1')
        cable(self.lab, 'PC1', 'Ethernet', 'R1', self.port)
        router_port(router, self.port, '192.168.1.1/24')
        self.r1 = Console(self.lab, 'R1')
        self.lab.run(3)
        self.r1.log()
        self.r1.type('enable', 'configure terminal', 'interface loopback 0')

    def test_a_loopback_has_its_own_interface_mode(self):
        self.assertEqual(self.r1.prompt(), 'Router(config-if)#')
        self.assertEqual(self.r1.type('ip address 10.1.1.1 255.255.255.255'), '')

    def test_its_line_protocol_comes_up_as_it_is_created(self):
        self.assertEqual(self.r1.log(), [LOG.format(3) + CREATED])

    def test_shut_and_no_shut_log_the_link_then_the_line_protocol(self):
        self.lab.run(2)
        self.r1.type('shutdown')
        self.lab.run(2)
        self.r1.type('no shutdown')
        self.lab.run(2)
        self.assertEqual([line[len(LOG.format(0)):] for line in self.r1.log()], [
            CREATED,
            '%LINK-5-CHANGED: Interface Loopback0, changed state to administratively down',
            '%LINEPROTO-5-UPDOWN: Line protocol on Interface Loopback0, changed state to down',
            '%LINK-3-UPDOWN: Interface Loopback0, changed state to up',
            CREATED,
        ])

    def test_it_is_listed_after_the_ports(self):
        self.r1.type('ip address 10.1.1.1 255.255.255.255', 'end')
        rows = self.r1.type('show ip interface brief').splitlines()
        self.assertTrue(rows[-1].startswith('Loopback0              10.1.1.1        YES manual '
                                            'up                    up'))

    def test_a_host_route_has_no_local_route(self):
        self.r1.type('ip address 10.1.1.1 255.255.255.255', 'end')
        routes = self.r1.type('show ip route | include Loopback0').splitlines()
        self.assertEqual(routes, ['C        10.1.1.1/32 is directly connected, Loopback0'])

    def test_a_subnet_has_its_connected_and_local_routes(self):
        self.r1.type('ip address 172.16.1.1 255.255.255.0', 'end')
        routes = self.r1.type('show ip route | include Loopback0').splitlines()
        self.assertEqual(routes, ['C        172.16.1.0/24 is directly connected, Loopback0',
                                  'L        172.16.1.1/32 is directly connected, Loopback0'])

    def test_it_answers_pings_from_a_pc_and_from_the_router(self):
        self.r1.type('ip address 10.1.1.1 255.255.255.255', 'end')
        self.assertEqual(ping(self.lab, self.lab.devices['PC1'], '10.1.1.1'), '!!!!')
        self.assertIn('!!!!!', self.r1.type('ping 10.1.1.1'))

    def test_another_address_of_its_subnet_goes_nowhere(self):
        self.r1.type('ip address 172.16.1.1 255.255.255.0', 'end')
        notes = []
        self.lab.fabric.listeners.append(
            lambda event: notes.append(event.code) if isinstance(event, Note) else None)
        self.assertEqual(ping(self.lab, self.lab.devices['PC1'], '172.16.1.5'), '....')
        self.assertIn('ip.loopback', notes)

    def test_a_shut_loopback_is_down(self):
        self.r1.type('ip address 10.1.1.1 255.255.255.255', 'shutdown', 'end')
        self.assertIn('Loopback0              10.1.1.1        YES manual administratively down '
                      'down', self.r1.type('show ip interface brief'))
        self.assertEqual(ping(self.lab, self.lab.devices['PC1'], '10.1.1.1'), 'UUUU')

    def test_the_running_config_lists_loopbacks_before_the_ports(self):
        self.r1.type('ip address 10.1.1.1 255.255.255.255', 'interface loopback 1',
                     'description Router ID', 'end')
        text = self.r1.system.running_config()
        self.assertIn('\ninterface Loopback0\n ip address 10.1.1.1 255.255.255.255\n!\n'
                      'interface Loopback1\n description Router ID\n no ip address\n!\n'
                      f'interface {self.port}\n', text)

    def test_no_interface_removes_it(self):
        self.r1.type('ip address 10.1.1.1 255.255.255.255', 'exit', 'no interface loopback 0',
                     'end')
        self.assertNotIn('Loopback0', self.r1.type('show ip interface brief'))
        self.assertNotIn('Loopback0', self.r1.system.running_config())
        self.assertNotIn('Loopback0', self.r1.type('show ip route'))


class XeLoopbackTest(LoopbackTest):
    model, port = 'cisco-csr1000v', 'GigabitEthernet1'


if __name__ == '__main__':
    unittest.main()
