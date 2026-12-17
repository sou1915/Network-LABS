"""The Internet node: what reaches it for a public address goes out to the real Internet (here
a fake one, see helpers.FakeInternet), and what comes back reaches the lab after the real
time it took."""

import time
import unittest
from ipaddress import IPv4Interface, IPv4Network

from helpers import Cmd, Console, FakeInternet, closed_port, ip, ping, provider, router_port

from netlabs.devices.apps import Ping
from netlabs.engine.events import Note
from netlabs.lab import Lab
from netlabs.net.packets import ICMP_ECHO_REPLY, PROTO_ICMP, PROTO_UDP, Icmp, Udp
from netlabs.project import NoSystem, Project, ProjectError, from_dict
from netlabs.world.probes import MOST_AT_ONCE, Nowhere, World

ROUTE = ('enable', 'configure terminal', 'ip route 0.0.0.0 0.0.0.0 203.0.113.1')
NAT = ROUTE + ('interface g0/0', 'ip nat inside', 'interface g0/1', 'ip nat outside', 'exit',
               'access-list 1 permit 192.168.1.0 0.0.0.255',
               'ip nat inside source list 1 interface g0/1 overload')
TIMED_OUT = 'Délai d’attente de la demande dépassé.'
PROVIDER = IPv4Network('203.0.113.0/24')


class InternetTest(unittest.TestCase):
    def setUp(self):
        self.lab = Lab()
        self.fake = FakeInternet()
        self.node = provider(self.lab, self.fake)
        self.r1 = Console(self.lab, 'R1')
        self.notes = []
        self.lab.fabric.listeners.append(self._heard)

    def _heard(self, event) -> None:
        if isinstance(event, Note) and event.code.startswith('internet.'):
            self.notes.append((event.code, dict(event.data)))

    def test_a_pc_pings_the_real_internet_through_nat(self):
        self.r1.type(*NAT)
        lines = Cmd(self.lab, 'PC1').type('ping 8.8.8.8').splitlines()
        # R1 drops the first echo while it asks ARP for 203.0.113.1, as IOS does; then the
        # real time of the answer, and its TTL less the two routers of the lab
        self.assertEqual(lines[2:6], [TIMED_OUT] + ['Réponse de 8.8.8.8 : octets=32 '
                                                    'temps=12 ms TTL=115'] * 3)
        # the real probe leaves with what is left of the PC's TTL, and the PC's data
        self.assertEqual(self.fake.sent, [('echo', '8.8.8.8', 126, 32)] * 3)
        self.assertEqual(self.notes[:2], [
            ('internet.out', {'dst': ip('8.8.8.8'), 'ttl': 126}),
            ('internet.back', {'source': ip('8.8.8.8'), 'dst': ip('203.0.113.2'),
                               'rtt': '12,0'})])

    def test_without_nat_a_private_source_is_dropped(self):
        self.r1.type(*ROUTE)
        self.assertEqual(ping(self.lab, self.lab.devices['PC1'], '8.8.8.8'), '....')
        self.assertEqual(self.fake.sent, [])
        self.assertIn(('internet.private-source', {'src': ip('192.168.1.10'),
                                                   'network': PROVIDER}), self.notes)

    def test_a_public_source_from_elsewhere_has_no_way_back(self):
        self.r1.type(*ROUTE)
        router_port(self.lab.devices['R1'], 'GigabitEthernet0/0', '198.51.100.1/24')
        self.lab.devices['PC1'].configure(IPv4Interface('198.51.100.10/24'), ip('198.51.100.1'))
        self.assertEqual(ping(self.lab, self.lab.devices['PC1'], '8.8.8.8'), '....')
        self.assertIn(('internet.no-way-back', {'src': ip('198.51.100.10'),
                                                'network': PROVIDER}), self.notes)

    def test_tracert_shows_the_lab_then_the_real_routers(self):
        self.r1.type(*NAT)
        lines = Cmd(self.lab, 'PC1').type('tracert -d 8.8.8.8').splitlines()
        self.assertEqual(lines[3:9], [
            '  1    <1 ms    <1 ms    <1 ms  192.168.1.1',
            '  2     *       <1 ms    <1 ms  203.0.113.1',  # R1 asked ARP for it first
            '  3     2 ms     2 ms     2 ms  192.168.0.1',
            '  4     8 ms     8 ms     8 ms  10.10.0.1',
            '  5    11 ms    11 ms    11 ms  72.14.215.85',
            '  6    12 ms    12 ms    12 ms  8.8.8.8'])
        self.assertEqual([ttl for _, _, ttl, _ in self.fake.sent], [1] * 3 + [2] * 3 +
                         [3] * 3 + [4] * 3)

    def test_a_real_router_that_does_not_answer_is_a_star(self):
        self.fake.paths = {'8.8.8.8': [('192.168.0.1', 0.002, 64), None,
                                       ('8.8.8.8', 0.012, 117)]}
        self.r1.type(*NAT)
        lines = Cmd(self.lab, 'PC1').type('tracert -d 8.8.8.8').splitlines()
        self.assertEqual(lines[6:8], [f'  4     *        *        *     {TIMED_OUT}',
                                      '  5    12 ms    12 ms    12 ms  8.8.8.8'])
        self.assertIn(('internet.silent', {'dst': ip('8.8.8.8'), 'seconds': '4'}), self.notes)

    def test_ios_traceroute_sends_real_udp_probes(self):
        self.r1.type(*ROUTE, 'do ping 203.0.113.1')
        lines = self.r1.type('do traceroute 8.8.8.8').splitlines()
        self.assertEqual(lines[3:], ['  1 203.0.113.1 0 msec 0 msec 0 msec',
                                     '  2 192.168.0.1 2 msec 2 msec 2 msec',
                                     '  3 10.10.0.1 8 msec 8 msec 8 msec',
                                     '  4 72.14.215.85 11 msec 11 msec 11 msec',
                                     '  5 8.8.8.8 12 msec 12 msec 12 msec'])
        self.assertEqual({kind for kind, *_ in self.fake.sent}, {'udp'})

    def test_where_only_echoes_go_out_a_udp_probe_goes_as_one(self):
        self.node.world = World(FakeInternet(udp=False), threads=False)
        self.r1.type(*ROUTE, 'do ping 203.0.113.1')
        lines = self.r1.type('do traceroute 8.8.8.8').splitlines()
        self.assertEqual(lines[-1], '  5 8.8.8.8 12 msec 12 msec 12 msec')  # port unreachable
        fake = self.node.world.prober
        self.assertEqual({kind for kind, *_ in fake.sent}, {'echo'})
        self.assertIn(('internet.out-as-echo', {'dst': ip('8.8.8.8'), 'ttl': 1}), self.notes)

    def test_other_udp_goes_out_from_a_socket(self):
        """Here the socket goes to a closed port of this computer, not to the Internet."""
        self.node.world.datagrams.redirect[(ip('8.8.8.8'), 53)] = ('127.0.0.1', closed_port())
        self.addCleanup(self.node.retire)
        self.r1.type(*ROUTE, 'do ping 203.0.113.1')
        stack = self.lab.devices['R1'].stack
        stack.send(ip('8.8.8.8'), PROTO_UDP, Udp(50000, 53, 40))  # a DNS query, say
        self.lab.run(1)
        self.assertEqual(self.notes[0], ('internet.datagram', {'dst': ip('8.8.8.8'), 'dport': 53}))
        self.assertEqual(self.fake.sent, [])  # not a probe

    def test_the_provider_answers_for_its_own_address(self):
        self.r1.type(*NAT)
        self.assertEqual(ping(self.lab, self.lab.devices['PC1'], '203.0.113.1'), '.!!!')
        self.assertEqual(self.fake.sent, [])

    def test_a_private_destination_does_not_leave_the_lab(self):
        text = self.r1.type(*ROUTE, 'do ping 10.1.1.1')
        self.assertIn('Success rate is 0 percent (0/5)', text)
        self.assertEqual(self.fake.sent, [])
        self.assertIn(('internet.not-public', {'dst': ip('10.1.1.1')}), self.notes)

    def test_without_a_real_connection_the_lab_says_why(self):
        reason = 'socket ping (Linux) : Operation not permitted'
        self.node.world = World(Nowhere([reason]), threads=False)
        text = self.r1.type(*ROUTE, 'do ping 8.8.8.8')
        self.assertIn('Success rate is 0 percent (0/5)', text)
        self.assertIn(('internet.offline', {'reason': reason}), self.notes)

    def test_only_ping_and_traceroute_go_out(self):
        self.r1.type(*ROUTE, 'do ping 203.0.113.1')
        stack = self.lab.devices['R1'].stack
        stack.send(ip('8.8.8.8'), PROTO_ICMP, Icmp(ICMP_ECHO_REPLY, 0, 7, 1, 8))
        self.lab.run(1)
        self.assertEqual(self.notes, [('internet.not-relayed', {'dst': ip('8.8.8.8')})])
        self.assertEqual(self.fake.sent, [])

    def test_too_many_probes_at_once(self):
        self.node.world.flying = MOST_AT_ONCE
        self.r1.type(*ROUTE, 'do ping 8.8.8.8')
        self.assertIn(('internet.busy', {'dst': ip('8.8.8.8')}), self.notes)

    def test_a_removed_node_leaves_the_clock(self):
        self.assertEqual(self.lab.clock.outside, [self.node])
        self.lab.remove('Internet')
        self.assertEqual(self.lab.clock.outside, [])


class RealTimeTest(unittest.TestCase):
    """The answers come from another thread, after a real delay."""

    def setUp(self):
        self.lab = Lab()
        self.fake = FakeInternet(delay=0.2)
        provider(self.lab, self.fake, threads=True)
        self.r1 = Console(self.lab, 'R1')
        self.r1.type(*ROUTE, 'do ping 203.0.113.1')

    def test_the_clock_waits_for_the_real_answer(self):
        text = self.r1.type('do ping 8.8.8.8')
        self.assertIn('!!!!!\nSuccess rate is 100 percent (5/5)', text)
        self.assertEqual(self.fake.sent, [('echo', '8.8.8.8', 254, 72)] * 5)

    def test_a_simulation_step_does_not_wait(self):
        job = Ping(self.lab.devices['R1'].stack, ip('8.8.8.8'), count=1).start()
        moved = [self.lab.step_frames(wait=False) for _ in range(3)]
        self.assertEqual(moved, [True, None, None])  # R1 → Internet, then the wait
        started = time.monotonic()
        while moved[-1] is None and time.monotonic() - started < 5:
            time.sleep(0.02)
            moved.append(self.lab.step_frames(wait=False))
        self.assertIs(moved[-1], True)  # Internet → R1: the answer
        self.lab.run_while(lambda: not job.done)
        self.assertEqual(job.probes[0].outcome, 'reply')


class SavedTest(unittest.TestCase):
    def project(self) -> Project:
        project = Project()
        project.add('internet', 'Internet', (400, 60))
        project.add('pc', 'PC1', (400, 300))
        return project

    def test_its_address_is_saved(self):
        project = self.project()
        project.devices['Internet'].set_address(IPv4Interface('100.64.0.1/30'))
        data = project.to_dict()
        self.assertEqual(data['devices'][0]['internet'], {'address': '100.64.0.1/30'})
        again = from_dict(data)
        self.assertEqual(again.devices['Internet'].address, IPv4Interface('100.64.0.1/30'))
        self.assertIsInstance(again.systems['Internet'], NoSystem)

    def test_a_bad_address_is_refused(self):
        data = self.project().to_dict()
        for wrong in ('203.0.113.0/24', 'nulle part', 5):
            data['devices'][0]['internet']['address'] = wrong
            with self.assertRaises(ProjectError) as caught:
                from_dict(data)
            self.assertEqual(caught.exception.code, 'bad-internet-address')


if __name__ == '__main__':
    unittest.main()
