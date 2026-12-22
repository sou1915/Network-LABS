"""TCP between the lab's devices: the handshake as each system makes it, the answers it gets,
and what routers do to a connection (NAT, access lists)."""

from __future__ import annotations

import unittest

from helpers import Console, cable, ip, router_port
from tcp_bench import Bench, Talk

from netlabs.devices.tcp_sender import MODULUS
from netlabs.engine.scheduler import SECOND
from netlabs.net import wire_tcp
from netlabs.net.packets import (IP_DONT_FRAGMENT, TCP_ACK, TCP_RST, TCP_SYN, Icmp, Tcp, Udp)


class HandshakeTest(Bench):
    def test_three_segments_open_and_the_ends_agree(self):
        self.linux.tcp.listen(80, self.server.accept)
        connection = self.connect(self.windows, '192.168.1.20', seconds=1)
        self.assertTrue(self.client.opened and self.server.opened)
        syn, ack = self.sent('PC1')
        answer, = self.sent('LINUX')
        self.assertEqual((syn.flags, answer.flags, ack.flags),
                         (TCP_SYN, TCP_SYN | TCP_ACK, TCP_ACK))
        self.assertEqual((answer.ack, ack.ack), ((syn.seq + 1) % MODULUS,
                                                 (answer.seq + 1) % MODULUS))
        self.assertEqual(ack.seq, answer.ack)
        self.assertIn(connection.port, range(49152, 65536))
        # Linux agrees to what Windows offers, and to nothing else: no timestamps
        self.assertEqual(wire_tcp.read_options(syn.options),
                         wire_tcp.Options(mss=1460, scale=8, sack=True))
        self.assertEqual(wire_tcp.read_options(answer.options),
                         wire_tcp.Options(mss=1460, scale=7, sack=True))
        self.assertEqual(answer.options.hex(), '020405b40101040201030307')

    def test_each_system_has_its_own_syn(self):
        self.connect(self.linux, '192.168.1.1', 81, seconds=0.1)
        syn = self.sent('LINUX')[0]
        self.assertEqual(syn.window, 64240)
        self.assertEqual(syn.options[:8].hex() + syn.options[12:].hex(),
                         '020405b40402080a' '0000000001030307')
        self.connect(self.router, '192.168.1.20', 81, seconds=5)
        self.assertEqual({(s.window, s.options.hex()) for s in self.sent('R1')
                          if s.flags == TCP_SYN}, {(4128, '020405b4')})
        flags = {who: packet.flags for who, packet in self.frames
                 if isinstance(packet.payload, Tcp) and packet.payload.flags == TCP_SYN}
        self.assertEqual((flags['LINUX'], flags['R1']), (IP_DONT_FRAGMENT, 0))

    def test_a_router_offers_536_bytes_beyond_another_router(self):
        far = self.lab.add('cisco-2911', 'R2')
        cable(self.lab, 'R2', 'GigabitEthernet0/0', 'SW2', 'FastEthernet0/3')
        router_port(far, 'GigabitEthernet0/0', '192.168.2.2/24')
        Console(self.lab, 'R2').type('enable', 'configure terminal',
                                     'ip route 0.0.0.0 0.0.0.0 192.168.2.1')
        self.lab.run(40)
        self.connect(far, '192.168.1.20', seconds=5)
        syn = next(s for s in self.sent('R2') if s.flags == TCP_SYN)
        self.assertEqual(wire_tcp.read_options(syn.options).mss, 536)

    def test_a_closed_port_answers_rst(self):
        self.connect(self.linux, '192.168.1.10', 81, seconds=1)
        reset, = self.sent('PC1')
        self.assertEqual((reset.flags, reset.seq, reset.window, reset.options),
                         (TCP_RST | TCP_ACK, 0, 0, b''))
        self.assertEqual(reset.ack, (self.sent('LINUX')[0].seq + 1) % MODULUS)
        self.assertEqual((self.client.why, self.seconds()), ('refused', 0.0))
        self.assertIn(('tcp.closed-port', 'PC1'), self.notes)

    def test_windows_asks_three_times_a_port_that_refuses(self):
        self.connect(self.windows, '192.168.1.20', 81, seconds=5)
        self.assertEqual([s.flags for s in self.sent('PC1')], [TCP_SYN] * 3)
        self.assertEqual((self.client.why, self.seconds()), ('refused', 2.0))

    def test_how_long_each_system_waits_for_an_answer(self):
        self.linux.nic.shutdown = True  # nobody there any more, but the ARP tables know it
        for device, dst, syns, seconds in ((self.windows, '192.168.2.10', 3, 21.0),
                                           (self.router, '192.168.2.10', 4, 30.0)):
            with self.subTest(device.name):
                self.far.stack.protocols.clear()  # PC2 answers ARP, and nothing to TCP
                self.frames.clear()
                self.client = Talk()
                device.stack.send(ip(dst), 17, Udp(1024, 33434))  # the ARP tables on the way
                self.lab.run(3)
                self.connect(device, dst, seconds=60)
                asked = [s for s in self.sent(device.name) if s.flags == TCP_SYN
                         and s.dport == 80]
                self.assertEqual((len({s.seq for s in asked}), self.client.why),
                                 (1, 'timeout'))
                self.assertEqual((len(asked), self.seconds()), (syns, seconds))

    def test_linux_gives_up_after_two_minutes(self):
        self.windows.stack.protocols.clear()
        self.connect(self.linux, '192.168.1.10', seconds=140)
        self.assertEqual(len(self.sent('LINUX')), 11)
        self.assertEqual((self.client.why, self.seconds()), ('timeout', 131.0))

    def test_nobody_at_the_address(self):
        """ARP gets no answer: Linux says so after its three requests, Windows waits on."""
        self.connect(self.linux, '192.168.1.99', seconds=10)
        self.assertEqual((self.client.why, self.seconds()), ('unreachable', 3.0))
        self.client = Talk()
        self.connect(self.windows, '192.168.1.99', seconds=30)
        self.assertEqual((self.client.why, self.seconds()), ('timeout', 21.0))

    def test_no_route(self):
        self.connect(self.linux, '10.9.9.9', seconds=5)  # R1 has none, and says so
        self.assertEqual((self.client.why, self.notes[-1][0]), ('unreachable', 'tcp.end'))
        self.windows.stack.gateway = None
        self.windows.stack.changed()
        self.client = Talk()
        self.connect(self.windows, '10.9.9.9')
        self.assertIsNone(self.client.why)  # told later, never while connect() runs
        self.lab.run(0.1)
        self.assertEqual(self.client.why, 'no-route')
        self.assertEqual(self.windows.tcp.connections, {})

    def test_to_itself(self):
        self.linux.tcp.listen(80, self.server.accept)
        for address in ('127.0.0.1', '192.168.1.20'):
            self.client, self.server.data = Talk(), b''
            connection = self.connect(self.linux, address, seconds=0.1)
            connection.send(b'moi')
            self.lab.run(0.1)
            self.assertEqual(self.server.data, b'moi')
        self.assertEqual(self.sent('LINUX'), [])  # nothing on the cable

    def test_telnet_is_not_simulated_yet(self):
        """A real router listens on port 23: the lab says so, and answers nothing wrong."""
        self.connect(self.linux, '192.168.1.1', 23, seconds=1)
        self.assertEqual(self.sent('R1'), [])
        self.assertIn(('tcp.not-simulated', 'R1'), self.notes)


class RouterTest(Bench):
    def setUp(self) -> None:
        super().setUp()
        self.r1 = Console(self.lab, 'R1')
        self.r1.type('enable', 'configure terminal')
        self.far.tcp.listen(80, self.server.accept)

    def deny(self, *lines: str, port: str = 'g0/0') -> None:
        self.r1.type(*(f'access-list 101 {line}' for line in lines), f'interface {port}',
                     'ip access-group 101 in', 'exit')

    def pat(self) -> None:
        self.r1.type('access-list 1 permit 192.168.1.0 0.0.0.255',
                     'ip nat inside source list 1 interface g0/1 overload',
                     'interface g0/0', 'ip nat inside', 'interface g0/1', 'ip nat outside',
                     'exit')

    def test_an_access_list_denies_one_port(self):
        self.deny('deny tcp any any eq 23', 'permit ip any any')
        self.connect(self.linux, '192.168.2.10', 80, seconds=5)
        self.assertTrue(self.client.opened)
        self.client = Talk()
        connection = self.connect(self.linux, '192.168.2.10', 23, seconds=5)
        self.assertEqual((self.client.why, connection.code), ('unreachable', 13))
        self.assertIn(('acl.deny', 'R1'), self.notes)

    def test_established_lets_only_the_answers_in(self):
        self.linux.tcp.listen(80, self.server.accept)
        self.deny('permit tcp any any established', port='g0/1')
        self.connect(self.linux, '192.168.2.10', seconds=5)
        self.assertTrue(self.client.opened)
        self.client = Talk()
        self.connect(self.far, '192.168.1.20', seconds=30)
        self.assertEqual((self.client.opened, self.client.why), (False, 'timeout'))

    def test_two_hosts_behind_one_address(self):
        self.pat()
        self.linux.tcp.profile = self.windows.tcp.profile
        for device in (self.linux, self.windows):  # the same port: PAT must tell them apart
            device.tcp.random.randint = lambda low, high: 50000
        first, second = Talk(), Talk()
        for device, talk, word in ((self.linux, first, b'linux'),
                                   (self.windows, second, b'windows')):
            self.server.data = b''
            connection = device.tcp.connect(ip('192.168.2.10'), 80, **talk.handlers())
            self.lab.run(5)
            connection.send(word)
            self.lab.run(1)
            self.assertEqual(self.server.data, word)
            self.assertEqual(self.server.connection.peer, ip('192.168.2.1'))
            self.server.connection.send(word.upper())
            self.lab.run(1)
        self.assertEqual((first.data, second.data), (b'LINUX', b'WINDOWS'))
        rows = self.r1.type('do show ip nat translations').splitlines()[1:]
        self.assertEqual(rows, [
            'tcp 192.168.2.1:50000  192.168.1.20:50000 192.168.2.10:80    192.168.2.10:80',
            'tcp 192.168.2.1:1024   192.168.1.10:50000 192.168.2.10:80    192.168.2.10:80'])

    def test_a_translation_goes_a_minute_after_the_end(self):
        self.pat()
        connection = self.connect(self.linux, '192.168.2.10', seconds=5)
        nat = self.router.nat
        entry, = nat.entries()
        self.assertGreater(entry.expires, self.lab.clock.now + 23 * 3600 * SECOND)
        connection.close()
        self.lab.run(1)
        self.assertEqual(self.client.why, 'closed')
        self.assertEqual(len(nat.entries()), 1)
        self.lab.run(61)
        self.assertEqual(nat.entries(), [])

    def test_an_error_about_a_translated_segment_finds_its_host(self):
        """PC2's router refuses the port: its ICMP error quotes R1's address and port."""
        self.pat()
        far = self.lab.add('cisco-2911', 'R2')
        cable(self.lab, 'R2', 'GigabitEthernet0/0', 'SW2', 'FastEthernet0/3')
        router_port(far, 'GigabitEthernet0/0', '192.168.2.2/24')
        Console(self.lab, 'R2').type('enable', 'configure terminal',
                                     'access-list 101 deny tcp any any',
                                     'interface g0/0', 'ip access-group 101 in')
        self.lab.run(40)
        connection = self.connect(self.linux, '192.168.2.2', seconds=5)
        self.assertEqual((self.client.why, connection.code), ('unreachable', 13))
        quoted = [packet.payload.quoted for who, packet in self.frames
                  if who == 'SW1' and isinstance(packet.payload, Icmp)
                  and packet.payload.is_error]
        self.assertEqual({(str(q.src), q.payload.sport) for q in quoted},
                         {('192.168.1.20', connection.port)})


if __name__ == '__main__':
    unittest.main()
