"""IOS names: ip host, ip name-server, ip domain name, show hosts, and names in ping,
traceroute and mistyped commands, asked to a DNS server in the lab."""

import unittest

from dns_server import DnsServer
from helpers import Console, two_lans

from netlabs.engine.scheduler import SECOND
from netlabs.lab import Lab
from netlabs.vendors.ios.text import lab_line

UNKNOWN_HOST = '% Unrecognized host or address, or protocol not running.'


class IosNamesTest(unittest.TestCase):
    def setUp(self):
        self.lab = Lab()
        two_lans(self.lab)
        self.server = DnsServer(self.lab.devices['PC2'], {
            'web.lab.local': '192.168.2.10', 'www.example.com': 'alias:web.lab.local'})
        self.r1 = Console(self.lab, 'R1')
        self.r1.type('enable')

    def configure(self, *lines):
        self.r1.type('configure terminal', *lines, 'end')

    def test_the_running_config_keeps_the_names(self):
        self.configure('no ip domain-lookup', 'ip domain-name lab.local',
                       'ip host SRV 192.168.2.10', 'ip host SRV additional 192.168.2.11',
                       'ip host pc1 192.168.1.10', 'ip name-server 192.168.2.10 8.8.8.8')
        text = self.r1.type('show running-config')
        self.assertIn('\n'.join(['!', 'no ip domain lookup', 'ip domain name lab.local',
                                 'ip host SRV 192.168.2.10 192.168.2.11',
                                 'ip host pc1 192.168.1.10', 'ip name-server 192.168.2.10',
                                 'ip name-server 8.8.8.8', '!']), text)
        system = self.r1.system
        settings = system.settings
        system.boot(text.split('\n', 3)[3])
        self.assertEqual((system.settings.hosts, system.settings.name_servers,
                          system.settings.domain_name),
                         (settings.hosts, settings.name_servers, settings.domain_name))

    def test_no_forms_take_the_names_away(self):
        self.configure('ip domain name lab.local', 'ip host SRV 192.168.2.10',
                       'ip name-server 192.168.2.10 8.8.8.8', 'no ip host srv',
                       'no ip name-server 192.168.2.10', 'no ip domain name')
        settings = self.r1.system.settings
        self.assertEqual((settings.hosts, [str(s) for s in settings.name_servers],
                          settings.domain_name), ({}, ['8.8.8.8'], None))

    def test_at_most_six_name_servers(self):
        self.configure('ip name-server 1.1.1.1 1.0.0.1 8.8.8.8 8.8.4.4 9.9.9.9 4.2.2.2')
        self.r1.type('configure terminal')
        self.assertEqual(self.r1.type('ip name-server 4.2.2.1'),
                         lab_line('name_servers', most=6))

    def test_question_mark_after_a_host_name(self):
        self.r1.type('configure terminal')
        self.assertEqual(self.r1.session.help('ip host R1 '), '\n'.join([
            '  <0-65535>   Default telnet port number',
            '  A.B.C.D     Host IP address',
            '  additional  Append addresses',
            '  mx          Configure a MX record',
            '  ns          Configure an NS record',
        ]))

    def test_show_hosts_with_static_names(self):
        self.configure('no ip domain lookup', 'ip domain name lab.local',
                       'ip host b 10.0.0.2 10.1.0.2')
        self.assertEqual(self.r1.type('show hosts'), '\n'.join([
            'Default domain is lab.local',
            'Name/address lookup uses static mappings',
            '',
            'Codes: UN - unknown, EX - expired, OK - OK, ?? - revalidate',
            '       temp - temporary, perm - permanent',
            '       NA - Not Applicable None - Not defined',
            '',
            'Host                      Port  Flags      Age Type   Address(es)',
            'b                         None  (perm, OK)  0   IP    10.0.0.2',
            '                                                      10.1.0.2',
        ]))

    def test_show_hosts_names_the_servers(self):
        text = self.r1.type('show hosts')
        self.assertTrue(text.startswith('Default domain is not set\n'
                                        'Name/address lookup uses domain service\n'
                                        'Name servers are 255.255.255.255\n'))
        self.configure('ip name-server 192.168.2.10 8.8.8.8')
        self.assertIn('Name servers are 192.168.2.10, 8.8.8.8\n', self.r1.type('show hosts'))

    def test_a_host_table_name_is_not_translated(self):
        self.configure('ip host PC2 192.168.2.10')
        text = self.r1.type('ping pc2')
        self.assertTrue(text.startswith('Type escape sequence to abort.\n'
                                        'Sending 5, 100-byte ICMP Echos to 192.168.2.10,'))
        self.assertEqual(self.server.asked, [])

    def test_ping_a_name_the_server_knows(self):
        self.configure('ip domain name lab.local', 'ip name-server 192.168.2.10')
        self.r1.type('ping 192.168.2.10')  # the router knows the server's MAC address
        started = self.lab.clock.now
        text = self.r1.type('ping web')
        self.assertTrue(text.startswith('\n'.join([
            '',
            'Translating "web"...domain server (192.168.2.10) [OK]',
            '',
            'Type escape sequence to abort.',
            'Sending 5, 100-byte ICMP Echos to 192.168.2.10, timeout is 2 seconds:',
            '!!!!!',
        ])), text)
        asked = self.server.asked
        self.assertEqual([m.questions[0].name for m in asked], ['web.lab.local'])
        self.assertLess(self.lab.clock.now - started, SECOND)
        self.assertTrue(self.r1.type('ping web').startswith('Type escape'))  # kept
        self.assertIn('\nweb.lab.local             None  (temp, OK)  0   IP    192.168.2.10',
                      self.r1.type('show hosts'))

    def test_the_first_question_waits_for_arp(self):
        """IOS drops the first packet while ARP resolves: the question is asked again."""
        self.configure('ip name-server 192.168.2.10')
        started = self.lab.clock.now
        self.assertIn('[OK]', self.r1.type('ping www.example.com'))
        self.assertGreaterEqual(self.lab.clock.now - started, 3 * SECOND)

    def test_a_name_the_server_does_not_know(self):
        self.configure('ip name-server 192.168.2.10')
        self.assertEqual(self.r1.type('ping nothing.lab.local'), '\n'.join([
            '', 'Translating "nothing.lab.local"...domain server (192.168.2.10)', UNKNOWN_HOST]))
        self.assertEqual(len(self.server.asked), 1)  # NXDOMAIN: no other server is asked

    def test_a_name_dns_cannot_carry(self):
        self.configure('ip name-server 192.168.2.10')
        for name in ('شو', 'é', 'x' * 64, 'x' * 300, 'a..b'):
            for command in ('ping', 'traceroute'):
                self.assertEqual(self.r1.type(f'{command} {name}'),
                                 lab_line('dns_name', name=name))
            self.assertEqual(self.r1.type(name), lab_line('dns_word', word=name))
        self.assertEqual(self.server.asked, [])
        self.assertIn('[OK]', self.r1.type('ping web.lab.local'))  # the console still works

    def test_an_answer_with_no_ttl_serves_once(self):
        """A TTL of 0 is for the question under way only (RFC 1035, 3.2.1)."""
        self.server.ttl = 0
        self.configure('ip name-server 192.168.2.10')
        self.assertIn('Success rate is 100 percent', self.r1.type('ping web.lab.local'))
        self.assertNotIn('web.lab.local', self.r1.type('show hosts'))

    def test_a_silent_server_then_the_next(self):
        self.configure('ip name-server 192.168.2.99 192.168.2.10')
        text = self.r1.type('ping web.lab.local')
        self.assertTrue(text.startswith(
            '\nTranslating "web.lab.local"...domain server (192.168.2.99) (192.168.2.10) [OK]'))

    def test_traceroute_to_a_name(self):
        self.configure('ip name-server 192.168.2.10')
        text = self.r1.type('traceroute web.lab.local')
        self.assertIn('\n\nType escape sequence to abort.\n'
                      'Tracing the route to web.lab.local (192.168.2.10)\n', text)

    def test_a_mistyped_command_that_is_a_name(self):
        self.configure('ip domain name lab.local', 'ip name-server 192.168.2.10')
        self.assertEqual(self.r1.type('web'), '\n'.join([
            'Translating "web"...domain server (192.168.2.10) [OK]',
            'Trying web.lab.local (192.168.2.10)... ',
            lab_line('telnet', name='web.lab.local'),
        ]))
        self.assertEqual(self.r1.type('wbe'), '\n'.join([
            'Translating "wbe"...domain server (192.168.2.10)',
            '% Unknown command or computer name, or unable to find computer address',
        ]))

    def test_the_escape_sequence_stops_the_lookup(self):
        self.server.silent = True
        self.configure('ip name-server 192.168.2.10')
        reply = self.r1.session.execute('ping web.lab.local')
        self.lab.run(1)
        reply.job.abort()
        self.assertTrue(reply.job.done)
        self.assertTrue(reply.job.take().endswith('(192.168.2.10) % Name lookup aborted'))


if __name__ == '__main__':
    unittest.main()
