"""DNS questions to the real 8.8.8.8, through the lab's Internet node: what a student sees on a
computer that reaches the Internet. They need the network, so they run only when
NETLABS_REAL_INTERNET is set (the nightly workflow, v2-nightly.yml); the other tests ask a server
of their own on 127.0.0.1 (test_internet_dns.py).

Echo requests still go to the tests' fake Internet: only the names are real here."""

import os
import re
import unittest

from helpers import Cmd, Console, ip, provider
from test_internet_dns import NAT

from netlabs.lab import Lab

REAL = os.environ.get('NETLABS_REAL_INTERNET')
ADDRESS = r'\d+\.\d+\.\d+\.\d+'


@unittest.skipUnless(REAL, 'NETLABS_REAL_INTERNET is not set: these tests ask the real Internet')
class RealDnsTest(unittest.TestCase):
    def setUp(self):
        self.lab = Lab()
        self.node = provider(self.lab, threads=True)
        self.addCleanup(self.node.retire)
        self.r1 = Console(self.lab, 'R1')
        self.r1.type(*NAT, 'ping 203.0.113.1')  # R1 learns the Internet node's MAC
        self.lab.devices['PC1'].dns = ip('8.8.8.8')
        self.pc1 = Cmd(self.lab, 'PC1', 'en')
        self.pc1.type('ping -n 1 192.168.1.1')  # and PC1 R1's

    def test_nslookup_of_a_real_name(self):
        lines = self.pc1.type('nslookup dns.google').split('\n')
        self.assertEqual(lines[:3], ['Server:  dns.google', 'Address:  8.8.8.8', ''], lines)
        self.assertIn('Non-authoritative answer:', lines)
        self.assertIn('Name:    dns.google', lines)
        addresses = {line.split()[-1] for line in lines[3:] if line.startswith((' ', 'Address'))}
        self.assertLessEqual({'8.8.8.8', '8.8.4.4'}, addresses, lines)

    def test_nslookup_of_a_name_that_cannot_exist(self):
        lines = self.pc1.type('nslookup nothing.invalid').split('\n')  # RFC 6761
        self.assertIn("*** dns.google can't find nothing.invalid: Non-existent domain", lines)

    def test_a_pc_pings_google(self):
        text = self.pc1.type('ping -n 1 google.com')
        pattern = rf'^Pinging google\.com \[{ADDRESS}\] with 32 bytes of data:$'
        self.assertRegex(text, re.compile(pattern, re.MULTILINE))

    def test_a_router_pings_a_real_name(self):
        self.r1.type('configure terminal', 'ip name-server 8.8.8.8', 'end')
        text = self.r1.type('ping dns.google')
        self.assertRegex(text, '^\nTranslating "dns.google"...domain server \\(8.8.8.8\\) \\[OK\\]'
                         '\n\nType escape sequence to abort.\n'
                         'Sending 5, 100-byte ICMP Echos to 8\\.8\\.[48]\\.[48], timeout')
        # what R1 learnt, not `show hosts`: a real answer may have a TTL of 0, and leave at once
        self.assertIn('dns.google', self.r1.system.learnt)


if __name__ == '__main__':
    unittest.main()
