"""DHCP: an IOS router's server and a Windows PC's client, on the wire."""

import unittest
from ipaddress import IPv4Interface, IPv4Network

from helpers import cable, ip, pc, ping, router_port

from netlabs.engine.events import Hop, Note
from netlabs.engine.scheduler import SECOND
from netlabs.lab import Lab
from netlabs.net.dhcp import ACK, DISCOVER, NAK, OFFER, RELEASE, REQUEST, Dhcp, client_id
from netlabs.net.mac import Mac
from netlabs.net.packets import protocol_name


class Wire:
    """What crosses the cables, and what the devices decide."""

    def __init__(self, lab: Lab) -> None:
        self.hops: list[Hop] = []
        self.notes: list[Note] = []
        lab.fabric.listeners.append(self._hear)

    def _hear(self, event) -> None:
        (self.hops if isinstance(event, Hop) else self.notes).append(event)

    def dhcp(self, kind: int | None = None) -> list[Hop]:
        """The DHCP frames sent (each once: a switch repeats them on other cables)."""
        seen, found = set(), []
        for hop in self.hops:
            message = getattr(getattr(hop.frame.payload, 'payload', None), 'payload', None)
            if isinstance(message, Dhcp) and (kind is None or message.kind == kind):
                if id(hop.frame.payload) not in seen:
                    seen.add(id(hop.frame.payload))
                    found.append(hop)
        return found

    def codes(self) -> list[str]:
        return [note.code for note in self.notes]


def message(hop: Hop) -> Dhcp:
    return hop.frame.payload.payload.payload


class DhcpTest(unittest.TestCase):
    """PC1, PC2 - SW1 - R1 on 192.168.1.0/24; R1 gives addresses from .11 up."""

    def setUp(self):
        lab = self.lab = Lab()
        self.router = lab.add('cisco-2911', 'R1')
        lab.add('cisco-2960', 'SW1')
        self.pc1 = lab.add('pc', 'PC1')
        self.pc2 = lab.add('pc', 'PC2')
        cable(lab, 'R1', 'GigabitEthernet0/0', 'SW1', 'GigabitEthernet0/1')
        cable(lab, 'PC1', 'Ethernet', 'SW1', 'FastEthernet0/1')
        cable(lab, 'PC2', 'Ethernet', 'SW1', 'FastEthernet0/2')
        router_port(self.router, 'GigabitEthernet0/0', '192.168.1.1/24')
        server = self.server = self.router.dhcp
        self.pool = server.pool('LAN')
        server.set_network(self.pool, IPv4Network('192.168.1.0/24'))
        self.pool.options['default-router'] = [ip('192.168.1.1')]
        self.pool.options['dns-server'] = [ip('192.168.1.5'), ip('8.8.8.8')]
        server.exclude(ip('192.168.1.1'), ip('192.168.1.10'))
        self.lab.run(1)  # the switch's ports come up
        self.wire = Wire(lab)

    def obtain(self, host, seconds: float = 10) -> None:
        host.use_dhcp()
        self.lab.run(seconds)

    def test_a_pc_gets_an_address_a_gateway_and_a_dns_server(self):
        self.obtain(self.pc1)
        self.assertEqual(self.pc1.address, IPv4Interface('192.168.1.11/24'))
        self.assertEqual(self.pc1.gateway, ip('192.168.1.1'))
        self.assertEqual(self.pc1.dns, ip('192.168.1.5'))  # the first DNS server given
        self.assertEqual(self.pc1.dhcp.lease.dns, (ip('192.168.1.5'), ip('8.8.8.8')))
        self.assertEqual(self.pc1.dhcp.lease.seconds, 86400)  # a day, IOS's default
        binding = self.server.bindings[ip('192.168.1.11')]
        self.assertEqual(binding.mac, self.pc1.nic.mac)
        self.assertEqual(ping(self.lab, self.pc1, '192.168.1.1'), '!!!!')

    def test_the_four_messages_and_the_two_seconds_the_server_takes(self):
        self.obtain(self.pc1)
        kinds = [message(hop).kind for hop in self.wire.dhcp()]
        self.assertEqual(kinds, [DISCOVER, OFFER, REQUEST, ACK])
        discover, offer, request, ack = self.wire.dhcp()
        # IOS pings the address twice (500 ms each) and waits for its ARP request to run
        # out: about two seconds, as a real router's debug shows.
        self.assertAlmostEqual((offer.sent - discover.sent) / SECOND, 2.0, delta=0.01)
        self.assertLess(ack.sent - request.sent, 10_000)
        self.assertEqual(protocol_name(discover.frame), 'DHCP')
        self.assertEqual(message(request).server_id, ip('192.168.1.1'))
        self.assertEqual(message(request).requested, ip('192.168.1.11'))

    def test_the_first_attempt_gets_unicast_answers(self):
        self.obtain(self.pc1)
        discover, offer, _, ack = self.wire.dhcp()
        self.assertEqual(discover.frame.payload.src, ip('0.0.0.0'))
        self.assertEqual(discover.frame.payload.dst, ip('255.255.255.255'))
        self.assertFalse(message(discover).broadcast)
        for answer in (offer, ack):
            self.assertEqual(answer.frame.dst, self.pc1.nic.mac)
            self.assertEqual(answer.frame.payload.dst, ip('192.168.1.11'))

    def test_two_pcs_get_the_next_free_addresses(self):
        self.obtain(self.pc1)
        self.obtain(self.pc2)
        self.assertEqual(self.pc2.address.ip, ip('192.168.1.12'))
        self.assertEqual(self.pool.current, ip('192.168.1.13'))
        self.assertEqual(self.server.leased(self.pool), 2)

    def test_an_address_in_use_is_a_conflict_and_skipped(self):
        pc(self.lab, 'PC3', '192.168.1.11/24')
        cable(self.lab, 'PC3', 'Ethernet', 'SW1', 'FastEthernet0/3')
        self.lab.run(1)
        self.obtain(self.pc1)
        self.assertEqual(self.pc1.address.ip, ip('192.168.1.12'))
        self.assertIn(ip('192.168.1.11'), self.server.conflicts)
        conflicts = [n.data['ip'] for n in self.wire.notes if n.code == 'dhcp.conflict']
        self.assertEqual(conflicts, [ip('192.168.1.11')])

    def test_the_address_asked_for_is_given_when_free(self):
        self.obtain(self.pc1)
        done = []
        self.pc1.dhcp.release(lambda: done.append(True))
        self.lab.run(2)
        self.assertEqual(done, [True])
        self.pc1.dhcp.renew(done.append)
        self.lab.run(10)
        self.assertEqual(self.pc1.address.ip, ip('192.168.1.11'))
        self.assertEqual(message(self.wire.dhcp(DISCOVER)[-1]).requested, ip('192.168.1.11'))

    def test_release_frees_the_binding(self):
        self.obtain(self.pc1)
        done = []
        self.pc1.dhcp.release(lambda: done.append(True))
        self.lab.run(2)
        self.assertEqual(done, [True])
        self.assertIsNone(self.pc1.address)
        self.assertEqual(self.server.bindings, {})
        release = message(self.wire.dhcp(RELEASE)[0])
        self.assertEqual(release.ciaddr, ip('192.168.1.11'))
        self.lab.run(600)
        self.assertEqual(self.wire.dhcp(DISCOVER)[1:], [])  # released: it asks no more

    def test_without_an_address_the_pc_ignores_the_servers_ping(self):
        self.obtain(self.pc1)
        self.pc1.dhcp.release(lambda: None)
        self.lab.run(2)
        self.pc1.dhcp.renew(lambda answered: None)  # R1 still knows PC1's MAC address
        self.lab.run(5)
        ignored = [note for note in self.wire.notes if note.code == 'ip.no-address']
        self.assertEqual([(note.device.name, note.data) for note in ignored],
                         [('PC1', {'dst': ip('192.168.1.11'), 'interface': 'Ethernet'})] * 2)
        self.assertEqual(self.pc1.address.ip, ip('192.168.1.11'))  # nobody answered the ping

    def test_renew_with_a_lease_asks_its_server(self):
        self.obtain(self.pc1)
        answers = []
        self.pc1.dhcp.renew(answers.append)
        self.lab.run(1)
        self.assertEqual(answers, [True])
        request = self.wire.dhcp(REQUEST)[-1]
        self.assertEqual(request.frame.payload.dst, ip('192.168.1.1'))  # unicast
        self.assertEqual(message(request).ciaddr, ip('192.168.1.11'))
        self.assertEqual(self.pc1.address.ip, ip('192.168.1.11'))

    def test_the_lease_is_renewed_at_half_its_time(self):
        self.pool.lease = (0, 0, 2)
        self.obtain(self.pc1)
        obtained = self.pc1.dhcp.lease.obtained
        self.lab.run(61)
        renewal = self.wire.dhcp(REQUEST)[-1]
        self.assertAlmostEqual((renewal.sent - obtained) / SECOND, 60, delta=0.01)
        self.assertGreater(self.pc1.dhcp.lease.obtained, obtained)
        expires = self.server.bindings[ip('192.168.1.11')].expires
        self.assertAlmostEqual(expires, self.pc1.dhcp.lease.expires, delta=1000)

    def test_without_its_server_the_lease_runs_out(self):
        self.pool.lease = (0, 0, 4)
        self.obtain(self.pc1)
        self.router.ports['GigabitEthernet0/0'].shutdown = True
        lease = self.pc1.dhcp.lease
        self.lab.clock.run_until(lease.at(0.6))
        self.assertEqual(self.pc1.dhcp.state, 'renewing')
        self.lab.clock.run_until(lease.at(0.99))
        self.assertEqual(self.pc1.dhcp.state, 'rebinding')
        self.assertEqual(self.pc1.address.ip, ip('192.168.1.11'))
        self.lab.clock.run_until(lease.expires + 1)
        self.assertIsNone(self.pc1.address)
        self.assertIn('dhcp.lease-ended', self.wire.codes())
        self.assertEqual(self.pc1.dhcp.state, 'selecting')

    def test_no_server_renew_fails_after_a_minute_then_tries_every_five(self):
        self.router.ports['GigabitEthernet0/0'].shutdown = True
        answers = []
        self.pc1.use_dhcp()
        self.pc1.dhcp.renew(answers.append)
        self.lab.run(55)
        self.assertEqual(answers, [])
        self.lab.run(10)
        self.assertEqual(answers, [False])
        times = [hop.sent / SECOND for hop in self.wire.dhcp(DISCOVER)]
        self.assertEqual(len(times), 4)
        for got, expected in zip(times, (0, 4, 12, 28)):
            self.assertAlmostEqual(got - times[0], expected, delta=3)
        self.lab.run(300)
        later = self.wire.dhcp(DISCOVER)[4:]
        self.assertTrue(later)
        self.assertTrue(message(later[0]).broadcast)  # the second attempt: broadcast answers

    def test_a_pc_moved_to_another_network_is_refused_and_starts_again(self):
        self.obtain(self.pc1)
        lab = self.lab
        router_port(self.router, 'GigabitEthernet0/1', '10.0.0.1/24')
        other = self.server.pool('OTHER')
        self.server.set_network(other, IPv4Network('10.0.0.0/24'))
        lab.add('cisco-2960', 'SW2')
        cable(lab, 'R1', 'GigabitEthernet0/1', 'SW2', 'GigabitEthernet0/1')
        lab.unplug(self.pc1.nic.link)
        cable(lab, 'PC1', 'Ethernet', 'SW2', 'FastEthernet0/1')
        lab.run(10)
        self.assertEqual(message(self.wire.dhcp(NAK)[0]).server_id, ip('10.0.0.1'))
        self.assertEqual(self.pc1.address, IPv4Interface('10.0.0.2/24'))

    def test_a_pc_back_on_its_network_keeps_its_address(self):
        self.obtain(self.pc1)
        link = self.pc1.nic.link
        self.lab.unplug(link)
        cable(self.lab, 'PC1', 'Ethernet', 'SW1', 'FastEthernet0/1')
        self.lab.run(5)
        request = message(self.wire.dhcp(REQUEST)[-1])
        self.assertEqual(request.requested, ip('192.168.1.11'))
        self.assertIsNone(request.server_id)
        self.assertEqual(self.pc1.dhcp.state, 'bound')
        self.assertEqual(self.wire.dhcp(DISCOVER)[1:], [])

    def test_a_fixed_address_stops_dhcp(self):
        self.obtain(self.pc1)
        self.pc1.configure(IPv4Interface('192.168.1.50/24'))
        self.assertFalse(self.pc1.dhcp.enabled)
        self.assertIsNone(self.pc1.dhcp.lease)
        self.lab.run(86400)
        self.assertEqual(self.pc1.address, IPv4Interface('192.168.1.50/24'))

    def test_an_empty_pool_gives_nothing(self):
        self.server.exclude(ip('192.168.1.11'), ip('192.168.1.254'))
        self.obtain(self.pc1)
        self.assertIsNone(self.pc1.address)
        self.assertIn('dhcp.exhausted', self.wire.codes())
        self.assertEqual(self.wire.dhcp(OFFER), [])

    def test_no_pool_for_the_interface_network(self):
        self.server.set_network(self.pool, IPv4Network('172.16.0.0/16'))
        self.obtain(self.pc1)
        self.assertIsNone(self.pc1.address)
        self.assertIn('dhcp.no-pool', self.wire.codes())

    def test_an_infinite_lease_never_ends(self):
        self.pool.lease = None
        self.obtain(self.pc1)
        self.assertIsNone(self.pc1.dhcp.lease.expires)
        self.assertIsNone(self.server.bindings[ip('192.168.1.11')].expires)
        self.lab.run(10 * 86400)
        self.assertEqual(self.wire.dhcp(REQUEST)[1:], [])


class ClientIdTest(unittest.TestCase):
    def test_option_61_as_ios_prints_it(self):
        self.assertEqual(client_id(Mac.parse('08:00:27:69:db:5b')), '0108.0027.69db.5b')


if __name__ == '__main__':
    unittest.main()
