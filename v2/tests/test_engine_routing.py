"""Layer 3: routing, ARP behaviour of each system, ICMP errors, traceroute, subinterfaces."""

import unittest
from ipaddress import IPv4Interface, IPv4Network

from helpers import cable, ip, pc, ping, router_port, trace, two_lans

from netlabs.devices.routing import StaticRoute
from netlabs.lab import Lab


class RoutingTest(unittest.TestCase):
    def setUp(self):
        self.lab = Lab()
        self.router = two_lans(self.lab)
        self.pc1 = self.lab.devices['PC1']

    def test_a_pc_reaches_the_other_lan_through_the_router(self):
        # The router drops the first echo while it resolves PC2 by ARP, as IOS does.
        self.assertEqual(ping(self.lab, self.pc1, '192.168.2.10', count=4), '.!!!')

    def test_the_router_loses_its_first_echo_to_arp(self):
        self.assertEqual(ping(self.lab, self.router, '192.168.1.10'), '.!!!!')
        self.assertEqual(ping(self.lab, self.router, '192.168.1.10'), '!!!!!')

    def test_connected_and_local_routes(self):
        routes = {(str(r.network), r.source) for r in self.router.stack.table}
        self.assertIn(('192.168.1.0/24', 'connected'), routes)
        self.assertIn(('192.168.1.1/32', 'local'), routes)

    def test_a_port_shut_down_takes_its_routes_away(self):
        self.router.ports['GigabitEthernet0/1'].shutdown = True
        networks = {str(r.network) for r in self.router.stack.table}
        self.assertNotIn('192.168.2.0/24', networks)

    def test_traceroute_from_a_pc_names_each_hop(self):
        hops = trace(self.lab, self.pc1, '192.168.2.10', method='icmp', timeout=4_000_000)
        self.assertEqual(hops[-2:], ['192.168.1.1', '192.168.2.10'])

    def test_a_pc_without_gateway_cannot_leave_its_lan(self):
        self.pc1.configure(IPv4Interface('192.168.1.10/24'))
        self.assertEqual(ping(self.lab, self.pc1, '192.168.2.10', count=2), '..')

    def test_proxy_arp_lets_a_wide_mask_reach_the_other_lan(self):
        self.pc1.configure(IPv4Interface('192.168.1.10/16'))
        self.assertEqual(ping(self.lab, self.pc1, '192.168.2.10', count=3)[-2:], '!!')

    def test_an_address_nobody_holds_on_the_lan_is_host_unreachable(self):
        self.assertEqual(ping(self.lab, self.pc1, '192.168.1.99', count=2), 'HH')


class StaticRouteTest(unittest.TestCase):
    """PC1 - R1 - R2 - PC2: 10.1.0.0/24, 10.12.0.0/30, 10.2.0.0/24."""

    def setUp(self):
        lab = self.lab = Lab()
        self.r1 = lab.add('cisco-2911', 'R1')
        self.r2 = lab.add('cisco-2911', 'R2')
        self.pc1 = pc(lab, 'PC1', '10.1.0.10/24', '10.1.0.1')
        pc(lab, 'PC2', '10.2.0.10/24', '10.2.0.1')
        cable(lab, 'PC1', 'Ethernet', 'R1', 'GigabitEthernet0/0')
        cable(lab, 'R1', 'GigabitEthernet0/1', 'R2', 'GigabitEthernet0/1')
        cable(lab, 'PC2', 'Ethernet', 'R2', 'GigabitEthernet0/0')
        router_port(self.r1, 'GigabitEthernet0/0', '10.1.0.1/24')
        router_port(self.r1, 'GigabitEthernet0/1', '10.12.0.1/30')
        router_port(self.r2, 'GigabitEthernet0/1', '10.12.0.2/30')
        router_port(self.r2, 'GigabitEthernet0/0', '10.2.0.1/24')

    def add_routes(self):
        self.r1.stack.statics.append(StaticRoute(IPv4Network('10.2.0.0/24'), ip('10.12.0.2')))
        self.r2.stack.statics.append(StaticRoute(IPv4Network('0.0.0.0/0'), ip('10.12.0.1')))
        self.r1.stack.changed()
        self.r2.stack.changed()

    def test_without_a_route_the_router_answers_unreachable(self):
        self.assertEqual(ping(self.lab, self.pc1, '10.2.0.10', count=2), 'UU')

    def test_ios_limits_unreachables_to_one_every_500_ms(self):
        self.r1.stack.statics.append(StaticRoute(IPv4Network('10.2.0.0/24'), ip('10.12.0.2')))
        self.r1.stack.changed()
        # One echo lost at each router while ARP resolves: R1 for R2, then R2 for PC2.
        self.assertEqual(ping(self.lab, self.r1, '10.2.0.10'), '..!!!')
        self.r1.stack.statics.append(StaticRoute(IPv4Network('10.99.0.0/16'), ip('10.12.0.2')))
        self.r1.stack.changed()
        self.assertEqual(ping(self.lab, self.r1, '10.99.0.1'), 'U.U.U')

    def test_static_routes_carry_traffic_both_ways(self):
        self.add_routes()
        self.assertEqual(ping(self.lab, self.pc1, '10.2.0.10', count=4), '..!!')
        self.assertEqual(ping(self.lab, self.pc1, '10.2.0.10', count=4), '!!!!')

    def test_a_static_route_whose_next_hop_is_unreachable_is_not_installed(self):
        self.r1.stack.statics.append(StaticRoute(IPv4Network('10.5.0.0/16'), ip('10.77.0.1')))
        self.r1.stack.changed()
        self.assertNotIn('10.5.0.0/16', {str(r.network) for r in self.r1.stack.table})

    def test_a_recursive_static_route_resolves_through_another(self):
        self.r1.stack.statics.append(StaticRoute(IPv4Network('10.8.0.0/16'), ip('10.2.0.1')))
        self.r1.stack.statics.append(StaticRoute(IPv4Network('10.2.0.0/24'), ip('10.12.0.2')))
        self.r1.stack.changed()
        route = self.r1.stack.table.lookup(ip('10.8.1.1'))
        self.assertEqual(route.interface, 'GigabitEthernet0/1')
        self.assertEqual(str(route.next_hop), '10.12.0.2')

    def test_traceroute_from_a_router_uses_udp_and_lists_each_hop(self):
        self.add_routes()
        self.assertEqual(trace(self.lab, self.r1, '10.2.0.10'), ['10.12.0.2', '10.2.0.10'])

    def test_ttl_expires_on_the_way(self):
        self.add_routes()
        self.assertEqual(ping(self.lab, self.pc1, '10.2.0.10', count=2, ttl=1), '&&')


class RouterOnAStickTest(unittest.TestCase):
    """PC10 (VLAN 10) and PC20 (VLAN 20) on SW1, trunk to R1's subinterfaces."""

    def test_vlans_are_routed_through_subinterfaces(self):
        lab = Lab()
        switch = lab.add('cisco-2960', 'SW1')
        router = lab.add('cisco-2911', 'R1')
        pc10 = pc(lab, 'PC10', '10.0.10.5/24', '10.0.10.1')
        pc(lab, 'PC20', '10.0.20.5/24', '10.0.20.1')
        cable(lab, 'PC10', 'Ethernet', 'SW1', 'FastEthernet0/1')
        cable(lab, 'PC20', 'Ethernet', 'SW1', 'FastEthernet0/2')
        cable(lab, 'R1', 'GigabitEthernet0/0', 'SW1', 'GigabitEthernet0/1')
        for vlan, port in ((10, 'FastEthernet0/1'), (20, 'FastEthernet0/2')):
            switch.add_vlan(vlan)
            switch.set_switchport(port, mode='access', access_vlan=vlan)
            name = f'GigabitEthernet0/0.{vlan}'
            router.add_subinterface(name)
            router.set_encapsulation(name, vlan)
            router.set_address(name, IPv4Interface(f'10.0.{vlan}.1/24'))
        switch.set_switchport('GigabitEthernet0/1', mode='trunk')
        router.ports['GigabitEthernet0/0'].shutdown = False
        self.assertEqual(ping(lab, pc10, '10.0.20.5', count=3)[-2:], '!!')


if __name__ == '__main__':
    unittest.main()
