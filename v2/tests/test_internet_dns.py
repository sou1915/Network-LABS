"""UDP through the Internet node: a DNS question to 8.8.8.8 leaves this computer from a real
socket. Here the socket reaches a small DNS server of the tests on 127.0.0.1, so the tests
need no network; the nightly workflow asks the real Internet (test_real_dns.py)."""

import socket
import threading
import unittest
from ipaddress import IPv4Address

from helpers import Cmd, Console, closed_port, ip, provider

from netlabs.engine.events import Note
from netlabs.lab import Lab
from netlabs.net import wire_dns
from netlabs.net.dns import (A, PTR, RECURSION_AVAILABLE, RECURSION_DESIRED, RESPONSE, Dns,
                             Record, reversed_address)
from netlabs.net.packets import ICMP_UNREACHABLE, PROTO_UDP, Icmp, Udp

NAT = ('enable', 'configure terminal', 'ip route 0.0.0.0 0.0.0.0 203.0.113.1',
       'interface g0/0', 'ip nat inside', 'interface g0/1', 'ip nat outside', 'exit',
       'access-list 1 permit 192.168.1.0 0.0.0.255',
       'ip nat inside source list 1 interface g0/1 overload', 'end')


class LocalDns:
    """A DNS server on 127.0.0.1 that answers A and PTR questions from ZONE (name: address); a
    name it knows has no other record (NOERROR, no answer), one it does not know is NXDOMAIN."""

    def __init__(self, zone: dict[str, str]) -> None:
        self.zone = zone
        self.asked: list[Dns] = []
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(('127.0.0.1', 0))
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        while True:
            try:
                data, peer = self.sock.recvfrom(2048)
            except OSError:
                return
            message = wire_dns.decode(data)
            if message is None or not message.questions:
                continue
            self.asked.append(message)
            self.sock.sendto(self._answer(message).pack(), peer)

    def _answer(self, message: Dns) -> Dns:
        question = message.questions[0]
        answers = []
        if question.type == A and question.name.lower() in self.zone:
            answers = [Record(question.name, A, 60, IPv4Address(self.zone[question.name]))]
        elif question.type == PTR:
            address = str(reversed_address(question.name))
            answers = [Record(question.name, PTR, 60, name)
                       for name, value in self.zone.items() if value == address]
        known = question.name.lower() in self.zone or answers  # else: no such name
        flags = RESPONSE | RECURSION_DESIRED | RECURSION_AVAILABLE | (0 if known else 3)
        return Dns(message.ident, flags, message.questions, tuple(answers))

    def close(self) -> None:
        self.sock.close()


class InternetDnsTest(unittest.TestCase):
    def setUp(self):
        self.dns = LocalDns({'dns.google': '8.8.8.8', 'site.test': '8.8.8.8'})
        self.addCleanup(self.dns.close)
        self.lab = Lab()
        self.node = provider(self.lab, threads=True, redirect={
            (ip('8.8.8.8'), 53): ('127.0.0.1', self.dns.port),
            (ip('8.8.4.4'), 53): ('127.0.0.1', closed_port())})
        self.addCleanup(self.node.retire)
        self.r1 = Console(self.lab, 'R1')
        self.r1.type(*NAT, 'ping 203.0.113.1')  # R1 learns the Internet node's MAC
        Cmd(self.lab, 'PC1').type('ping -n 1 192.168.1.1')  # and PC1 R1's
        self.notes = []
        self.lab.fabric.listeners.append(self._heard)

    def _heard(self, event) -> None:
        if isinstance(event, Note) and event.code.startswith('internet.'):
            self.notes.append(event.code)

    def test_a_pc_asks_the_real_server_through_nat(self):
        pc1 = self.lab.devices['PC1']
        pc1.dns = ip('8.8.8.8')
        cmd = Cmd(self.lab, 'PC1', 'en')
        self.assertEqual(cmd.type('nslookup dns.google'), '\n'.join([
            'Server:  dns.google', 'Address:  8.8.8.8', '',
            'Non-authoritative answer:', 'Name:    dns.google', 'Address:  8.8.8.8', '']))
        self.assertIn('internet.datagram', self.notes)
        asked = [(m.questions[0].name, m.questions[0].type) for m in self.dns.asked]
        self.assertEqual(asked, [('8.8.8.8.in-addr.arpa', PTR), ('dns.google', A),
                                 ('dns.google', 28)])

    def test_ios_pings_a_name_the_real_server_gives(self):
        self.r1.type('configure terminal', 'ip name-server 8.8.8.8', 'end')
        text = self.r1.type('ping site.test')
        self.assertTrue(text.startswith(
            '\nTranslating "site.test"...domain server (8.8.8.8) [OK]\n\n'
            'Type escape sequence to abort.\n'
            'Sending 5, 100-byte ICMP Echos to 8.8.8.8, timeout is 2 seconds:\n!!!!!'), text)

    def test_a_port_unreachable_comes_back(self):
        stack = self.lab.devices['R1'].stack
        heard = []
        stack.listeners.append(lambda packet, *rest: heard.append(packet))
        query = Dns(7, RECURSION_DESIRED)
        stack.send(ip('8.8.4.4'), PROTO_UDP, Udp(50000, 53, query.size, query))
        self.lab.run(1)
        errors = [p.payload for p in heard if isinstance(p.payload, Icmp)
                  and p.payload.type == ICMP_UNREACHABLE]
        self.assertEqual([(e.code, e.quoted.dst) for e in errors], [(3, ip('8.8.4.4'))])


if __name__ == '__main__':
    unittest.main()
