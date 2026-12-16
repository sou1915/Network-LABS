"""OSPF as the routers run it (RFC 2328): neighbours, the designated router, flooding, the
shortest paths and the routes they give, through what changes in a lab."""

import unittest
from ipaddress import IPv4Address, IPv4Interface, IPv4Network

from helpers import cable, ip, router_port

from netlabs.devices.ospf.config import DefaultRoute, Network
from netlabs.devices.routing import StaticRoute
from netlabs.lab import Lab
from netlabs.net.ospf import Link, Lsa, NetworkBody, RouterBody, STUB, TRANSIT

ANY = Network.make(ip('0.0.0.0'), ip('255.255.255.255'), ip('0.0.0.0'))


def loopback(router, address: str) -> None:
    router.add_loopback('Loopback0')
    router.set_address('Loopback0', IPv4Interface(address))


def ospf(router, *networks: Network, pid: int = 1):
    settings = router.ospf.add(pid)
    settings.networks += networks or [ANY]
    router.ospf.changed()
    return settings


def states(router, pid: int = 1) -> dict:
    """{neighbour router ID: state} of every interface of process PID."""
    process = router.ospf.processes[pid]
    return {str(neighbor.router_id): neighbor.state_name
            for iface in process.interfaces.values() for neighbor in iface.neighbors.values()}


def routes(router) -> list:
    return [(route.detail.code, str(route.network), route.metric, str(route.next_hop))
            for route in router.stack.table if route.source == 'ospf']


class Captured(unittest.TestCase):
    """The checksums and lengths a real IOS XE router printed for its LSAs."""

    def test_router_and_network_lsas_have_the_real_checksums(self):
        transit = RouterBody(0, (Link(ip('10.0.0.2'), ip('10.0.0.1'), TRANSIT, 1),))
        stub = RouterBody(0, (Link(ip('10.0.0.0'), ip('255.255.255.252'), STUB, 1),))
        network = NetworkBody(ip('255.255.255.252'), (ip('192.168.1.221'), ip('10.0.0.1')))
        lsas = [Lsa(1, ip('10.0.0.1'), ip('10.0.0.1'), 0x8000000A, transit, 1471),
                Lsa(1, ip('192.168.1.221'), ip('192.168.1.221'), 0x80000008, stub, 3),
                Lsa(2, ip('10.0.0.2'), ip('192.168.1.221'), 0x80000003, network, 3603)]
        self.assertEqual([(lsa.checksum, lsa.size) for lsa in lsas],
                         [(0xC339, 36), (0x5B38, 36), (0x672C, 32)])


class TwoRouters(unittest.TestCase):
    """R1 Gi0/0 - Gi0/0 R2, each with a loopback."""

    def setUp(self):
        self.lab = Lab()
        self.r1 = self.lab.add('cisco-2911', 'R1')
        self.r2 = self.lab.add('cisco-2911', 'R2')
        cable(self.lab, 'R1', 'GigabitEthernet0/0', 'R2', 'GigabitEthernet0/0')
        router_port(self.r1, 'GigabitEthernet0/0', '10.0.12.1/24')
        router_port(self.r2, 'GigabitEthernet0/0', '10.0.12.2/24')
        loopback(self.r1, '1.1.1.1/32')
        loopback(self.r2, '2.2.2.2/32')
        self.notes = []
        self.lab.fabric.listeners.append(self._note)

    def _note(self, event):
        if getattr(event, 'code', '').startswith('ospf.'):
            self.notes.append(event)

    def changes(self, device: str) -> list:
        return [(note.data['old'], note.data['new'], note.data['reason'])
                for note in self.notes
                if note.code == 'ospf.adjacency' and note.device.name == device]

    def test_the_router_id_is_the_highest_loopback_address(self):
        self.r1.add_loopback('Loopback1')
        self.r1.set_address('Loopback1', IPv4Interface('192.0.2.1/24'))
        ospf(self.r1)
        self.lab.run(1)
        self.assertEqual(self.r1.ospf.processes[1].router_id, ip('192.0.2.1'))

    def test_without_loopback_it_is_the_highest_address_of_an_up_interface(self):
        self.r1.remove_loopback('Loopback0')
        ospf(self.r1)
        self.lab.run(1)
        self.assertEqual(self.r1.ospf.processes[1].router_id, ip('10.0.12.1'))

    def test_a_configured_router_id_comes_first(self):
        ospf(self.r1).router_id = ip('9.9.9.9')
        self.lab.run(1)
        self.assertEqual(self.r1.ospf.processes[1].router_id, ip('9.9.9.9'))

    def test_two_routers_wait_40_seconds_then_elect_and_become_full(self):
        ospf(self.r1)
        ospf(self.r2)
        self.lab.run(39)
        self.assertEqual(states(self.r1), {'2.2.2.2': '2WAY'})
        self.lab.run(2)
        self.assertEqual(states(self.r1), {'2.2.2.2': 'FULL'})
        iface = self.r1.ospf.processes[1].interfaces['GigabitEthernet0/0']
        self.assertEqual((iface.state_name, iface.dr, iface.bdr),
                         ('BDR', ip('10.0.12.2'), ip('10.0.12.1')))
        self.assertEqual(self.changes('R1'), [
            ('DOWN', 'INIT', 'Received Hello'), ('INIT', '2WAY', '2-Way Received'),
            ('2WAY', 'EXSTART', 'AdjOK?'), ('EXSTART', 'EXCHANGE', 'Negotiation Done'),
            ('EXCHANGE', 'LOADING', 'Exchange Done'), ('LOADING', 'FULL', 'Loading Done')])

    def test_the_routes_come_once_spf_has_run(self):
        ospf(self.r1)
        ospf(self.r2)
        self.lab.run(41)
        self.assertEqual(routes(self.r1), [])
        self.lab.run(15)
        self.assertEqual(routes(self.r1), [('O', '2.2.2.2/32', 2, '10.0.12.2')])
        runs = [note.time for note in self.notes
                if note.code == 'ospf.spf' and note.device is self.r1]
        self.assertEqual(runs[0], 5_000_000)  # IOS 15 waits 5 s, then 10 s between runs
        self.assertGreaterEqual(runs[2] - runs[1], 10_000_000)
        detail = next(route for route in self.r1.stack.table if route.source == 'ospf').detail
        self.assertEqual((detail.adv, detail.kind), (ip('2.2.2.2'), 'intra'))

    def test_a_line_going_down_takes_the_neighbour_and_its_routes_away(self):
        ospf(self.r1)
        ospf(self.r2)
        self.lab.run(60)
        self.r2.ports['GigabitEthernet0/0'].shutdown = True
        self.lab.run(1)
        self.assertEqual(self.changes('R1')[-1], ('FULL', 'DOWN', 'Interface down or detached'))
        self.assertEqual(states(self.r1), {})
        self.lab.run(20)
        self.assertEqual(routes(self.r1), [])

    def test_a_silent_neighbour_is_declared_dead_after_40_seconds(self):
        ospf(self.r1)
        ospf(self.r2)
        self.lab.run(60)
        self.r2.ospf.settings[1].passive.add('GigabitEthernet0/0')
        self.r2.ospf.changed()
        self.lab.run(39)
        self.assertEqual(states(self.r1), {'2.2.2.2': 'FULL'})
        self.lab.run(2)
        self.assertEqual(self.changes('R1')[-1], ('FULL', 'DOWN', 'Dead timer expired'))

    def test_different_hello_intervals_keep_them_apart(self):
        ospf(self.r1)
        ospf(self.r2)
        self.r2.ospf.configure('GigabitEthernet0/0').hello = 5
        self.r2.ospf.changed()
        self.lab.run(60)
        self.assertEqual(states(self.r1), {})
        mismatch = next(note for note in self.notes
                        if note.code == 'ospf.mismatch' and note.device is self.r1)
        self.assertEqual((mismatch.data['what'], mismatch.data['theirs'], mismatch.data['mine']),
                         ('hello', 5, 10))

    def test_a_passive_interface_sends_no_hello_but_its_network_is_advertised(self):
        ospf(self.r1).passive.add('GigabitEthernet0/0')
        ospf(self.r2)
        self.lab.run(60)
        self.assertEqual(states(self.r2), {})
        self.assertEqual(routes(self.r2), [])
        process = self.r1.ospf.processes[1]
        self.assertEqual(process.interfaces['GigabitEthernet0/0'].state_name, 'DR')

    def test_point_to_point_needs_no_election(self):
        for router in (self.r1, self.r2):
            router.ospf.configure('GigabitEthernet0/0').network = 'point-to-point'
            ospf(router)
        self.lab.run(1)
        self.assertEqual(states(self.r1), {'2.2.2.2': 'FULL'})
        iface = self.r1.ospf.processes[1].interfaces['GigabitEthernet0/0']
        self.assertEqual(iface.state_name, 'POINT_TO_POINT')

    def test_clear_starts_over_with_the_new_router_id(self):
        ospf(self.r1)
        ospf(self.r2)
        self.lab.run(60)
        self.r1.set_address('Loopback0', IPv4Interface('11.11.11.11/32'))
        self.lab.run(1)
        self.assertEqual(self.r1.ospf.processes[1].router_id, ip('1.1.1.1'))
        self.r1.ospf.clear()
        self.lab.run(10)
        self.assertEqual(self.r1.ospf.processes[1].router_id, ip('11.11.11.11'))
        self.assertEqual(states(self.r2), {'11.11.11.11': 'FULL'})

    def test_lsas_are_refreshed_and_the_dead_routers_age_out(self):
        ospf(self.r1)
        ospf(self.r2)
        self.lab.run(60)
        self.lab.remove('R2')
        self.lab.run(1800)
        process = self.r1.ospf.processes[1]
        area = process.areas[IPv4Address('0.0.0.0')]
        own = area.db.get((1, ip('1.1.1.1'), ip('1.1.1.1')))
        self.assertLess(own.age, 60)  # refreshed at 30 minutes
        self.assertIn((1, ip('2.2.2.2'), ip('2.2.2.2')), area.db)
        self.lab.run(1900)
        self.assertNotIn((1, ip('2.2.2.2'), ip('2.2.2.2')), area.db)


class Areas(unittest.TestCase):
    """R1, R2 and R3 on a LAN in area 0; R2 also reaches R4 in area 1. R1 has a default
    route and originates it."""

    def setUp(self):
        self.lab = Lab()
        routers = {n: self.lab.add('cisco-2911', f'R{n}') for n in (1, 2, 3, 4)}
        self.lab.add('cisco-2960', 'SW1')
        for n, port in ((1, 'GigabitEthernet0/1'), (2, 'GigabitEthernet0/2'),
                        (3, 'FastEthernet0/1')):
            cable(self.lab, f'R{n}', 'GigabitEthernet0/0', 'SW1', port)
            router_port(routers[n], 'GigabitEthernet0/0', f'10.0.0.{n}/24')
        cable(self.lab, 'R2', 'GigabitEthernet0/1', 'R4', 'GigabitEthernet0/0')
        router_port(routers[2], 'GigabitEthernet0/1', '10.0.24.2/24')
        router_port(routers[4], 'GigabitEthernet0/0', '10.0.24.4/24')
        for n, router in routers.items():
            loopback(router, f'{n}.{n}.{n}.{n}/32')
        backbone, one = ip('0.0.0.0'), ip('0.0.0.1')
        for n in (1, 2, 3):
            ospf(routers[n], Network.make(ip('10.0.0.0'), ip('0.0.0.255'), backbone),
                 Network.make(ip(f'{n}.{n}.{n}.{n}'), ip('0.0.0.0'), backbone))
        ospf(routers[2], Network.make(ip('10.0.24.0'), ip('0.0.0.255'), one))
        ospf(routers[4], Network.make(ip('0.0.0.0'), ip('255.255.255.255'), one))
        routers[1].stack.statics.append(StaticRoute(IPv4Network('0.0.0.0/0'), ip('10.0.0.9')))
        routers[1].ospf.settings[1].default_route = DefaultRoute()
        routers[1].ospf.changed()
        self.routers = routers
        self.lab.run(90)

    def test_the_lan_elects_by_router_id(self):
        roles = {n: router.ospf.processes[1].interfaces['GigabitEthernet0/0'].state_name
                 for n, router in self.routers.items() if n != 4}
        self.assertEqual(roles, {1: 'DROTHER', 2: 'BDR', 3: 'DR'})

    def test_an_area_border_router_gives_each_area_the_other_s_routes(self):
        self.assertTrue(self.routers[2].ospf.processes[1].is_abr())
        self.assertEqual(routes(self.routers[4]), [
            ('O E2', '0.0.0.0/0', 1, '10.0.24.2'), ('O IA', '1.1.1.1/32', 3, '10.0.24.2'),
            ('O IA', '2.2.2.2/32', 2, '10.0.24.2'), ('O IA', '3.3.3.3/32', 3, '10.0.24.2'),
            ('O IA', '10.0.0.0/24', 2, '10.0.24.2')])
        self.assertEqual(routes(self.routers[3])[-2:], [
            ('O IA', '4.4.4.4/32', 3, '10.0.0.2'), ('O IA', '10.0.24.0/24', 2, '10.0.0.2')])

    def test_the_default_route_needs_one_in_the_table_unless_always(self):
        r1 = self.routers[1]
        r1.stack.statics.clear()
        r1.stack.changed()
        self.lab.run(30)
        self.assertEqual(routes(self.routers[3])[0][:2], ('O', '1.1.1.1/32'))
        r1.ospf.settings[1].default_route = DefaultRoute(always=True, metric=20,
                                                         metric_type=1)
        r1.ospf.changed()
        self.lab.run(30)
        self.assertEqual(routes(self.routers[3])[0], ('O E1', '0.0.0.0/0', 21, '10.0.0.1'))


if __name__ == '__main__':
    unittest.main()
