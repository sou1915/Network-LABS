"""TCP and a FortiGate: only a SYN opens a session, how long the table keeps it, services by
port, connections to the FortiGate itself, and what the sniffer and debug flow print."""

from __future__ import annotations

import unittest

from helpers import ip, ping
from tcp_bench import Talk
from test_fortios_cli import INTERFACES, POLICY, ROUTE, Forti, wan

from netlabs.devices.fw_tcp import opens
from netlabs.engine.events import Note
from netlabs.engine.scheduler import SECOND
from netlabs.lab import Lab
from netlabs.net.packets import PROTO_TCP, TCP_ACK, TCP_SYN, Ipv4, Tcp


class FortiTcpTest(unittest.TestCase):
    """PC1 - FGT1 - R1 - PC2: a policy with NAT lets PC1 out."""

    def setUp(self) -> None:
        self.lab = Lab()
        wan(self.lab)
        self.fgt = Forti(self.lab, 'FGT1')
        self.fgt.type(*INTERFACES, *ROUTE, *POLICY)
        self.pc1, self.pc2 = self.lab.devices['PC1'], self.lab.devices['PC2']
        self.firewall = self.lab.devices['FGT1'].firewall
        self.notes = []
        self.lab.fabric.listeners.append(
            lambda event: self.notes.append(event.code) if isinstance(event, Note) else None)
        self.client, self.server = Talk(), Talk()
        self.pc2.tcp.listen(80, self.server.accept)
        self.lab.run(2)

    def connect(self, device, dst: str, port: int = 80, seconds: float = 5):
        connection = device.tcp.connect(ip(dst), port, **self.client.handlers())
        self.lab.run(seconds)
        return connection

    def session(self):
        found, = [s for s in self.firewall.live() if s.proto == 6]
        return found, round((found.expires - self.lab.clock.now) / SECOND)

    def test_the_states_of_a_session(self) -> None:
        connection = self.connect(self.pc1, '10.2.2.10', seconds=4)
        self.assertTrue(self.client.opened)
        self.assertEqual(self.server.connection.peer, ip('203.0.113.2'))
        session, left = self.session()
        self.assertEqual(session.tcp.state, 1)
        self.assertTrue(3590 < left <= 3600, left)  # the session TTL
        self.assertIn('session info: proto=6 proto_state=01 ',
                      self.fgt.type('diagnose sys session list'))
        self.server.connection.on_finish = lambda c: None  # it has more to say
        connection.close()
        self.lab.run(1)
        self.assertEqual((self.session()[0].tcp.state, self.session()[1]), (4, 119))
        self.server.connection.close()
        self.lab.run(0.5)
        self.assertEqual(self.session()[0].tcp.state, 5)
        self.lab.run(1)
        self.assertEqual([s for s in self.firewall.live() if s.proto == 6], [])

    def test_a_connection_nobody_answers_keeps_ten_seconds(self) -> None:
        self.pc2.stack.protocols.clear()
        self.connect(self.pc1, '10.2.2.10', seconds=4)
        session, left = self.session()
        self.assertEqual(session.tcp.state, 2)
        self.assertLessEqual(left, 10)

    def test_a_refusal_closes_the_session(self) -> None:
        self.pc1.tcp.profile = self.lab.devices['R1'].tcp.profile  # it does not ask again
        self.connect(self.pc1, '10.2.2.10', 81, seconds=3)
        self.assertEqual(self.client.why, 'refused')
        self.assertEqual(self.session()[0].tcp.state, 6)
        self.lab.run(5)
        self.assertEqual([s for s in self.firewall.live() if s.proto == 6], [])

    def test_a_segment_without_a_session(self) -> None:
        connection = self.connect(self.pc1, '10.2.2.10')
        self.fgt.type('diagnose sys session clear', 'diagnose debug flow trace start 1',
                      'diagnose debug enable')
        connection.send(b'encore la ?')
        self.lab.run(1)
        self.assertEqual(self.server.data, b'')
        self.assertIn('fw.no-session', self.notes)
        log = self.fgt.session.take_log()
        self.assertRegex(log[0], r'\(proto=6, 192\.168\.1\.10:\d+->10\.2\.2\.10:80\) from port2')
        self.assertIn('msg="no session matched"', log[-1])

    def test_a_service_opens_its_ports_only(self) -> None:
        self.fgt.type('config firewall policy', 'edit 1', 'set service HTTP', 'end')
        self.pc2.tcp.listen(443, self.server.accept)
        self.connect(self.pc1, '10.2.2.10', 443)
        self.assertFalse(self.client.opened)
        self.assertIn('fw.deny', self.notes)
        self.connect(self.pc1, '10.2.2.10', 80)
        self.assertTrue(self.client.opened)

    def test_connections_to_the_fortigate(self) -> None:
        """port2 allows ping alone: SSH gets no answer at all, not even a refusal. Once it is
        allowed, the lab says that it does not have the service."""
        self.connect(self.pc1, '192.168.1.99', 22, seconds=30)
        self.assertEqual(self.client.why, 'timeout')
        self.assertIn('fw.local-deny', self.notes)
        self.assertNotIn('tcp.not-simulated', self.notes)
        self.fgt.type('config system interface', 'edit port2', 'set allowaccess ping ssh', 'end')
        self.notes.clear()
        self.connect(self.pc1, '192.168.1.99', 22, seconds=1)
        self.assertIn('tcp.not-simulated', self.notes)
        self.assertNotIn('fw.local-deny', self.notes)

    def test_connections_of_the_fortigate_itself(self) -> None:
        self.connect(self.lab.devices['FGT1'], '10.2.2.10')
        self.assertTrue(self.client.opened)
        self.server.connection.send(b'bonjour')
        self.lab.run(1)
        self.assertEqual(self.client.data, b'bonjour')

    def test_the_sniffer(self) -> None:
        ping(self.lab, self.pc1, '10.2.2.10')  # R1 drops what waits for ARP
        reply = self.fgt.session.execute("diagnose sniffer packet port2 'tcp and port 80' 4 4")
        connection = self.connect(self.pc1, '10.2.2.10')
        connection.send(b'GET /')
        self.lab.run(1)
        lines = (reply.text + reply.job.take()).strip().splitlines()[2:6]
        there = rf'192\.168\.1\.10\.{connection.port} -> 10\.2\.2\.10\.80'
        back = rf'10\.2\.2\.10\.80 -> 192\.168\.1\.10\.{connection.port}'
        for line, wanted in zip(lines, (rf'port2 in {there}: syn \d+$',
                                        rf'port2 out {back}: syn \d+ ack \d+$',
                                        rf'port2 in {there}: ack \d+$',
                                        rf'port2 in {there}: psh \d+ ack \d+$'), strict=True):
            self.assertRegex(line, wanted)

    def test_a_stray_answer_opens_nothing(self) -> None:
        """A SYN-ACK whose SYN went another way (asymmetric routing)."""
        packet = Ipv4(ip('10.2.2.10'), ip('192.168.1.10'), PROTO_TCP,
                      Tcp(80, 50000, 1, 2, TCP_SYN | TCP_ACK, 100))
        self.assertFalse(opens(packet))


if __name__ == '__main__':
    unittest.main()
