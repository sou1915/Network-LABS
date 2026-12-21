"""Names on a Windows PC: ping and tracert to a name, the DNS cache, and nslookup, asked to a
DNS server in the lab."""

import unittest
from ipaddress import IPv4Address, IPv4Interface

from dns_server import DnsServer
from helpers import Cmd, two_lans

from netlabs.engine.scheduler import SECOND
from netlabs.lab import Lab
from netlabs.vendors.windows.names import asked_name
from netlabs.vendors.windows.text import lab_line

TIMED_OUT = 'DNS request timed out.\n    timeout was 2 seconds.'


class WindowsNamesTest(unittest.TestCase):
    def setUp(self):
        self.lab = Lab()
        two_lans(self.lab)
        self.pc1 = self.lab.devices['PC1']
        self.pc1.configure(IPv4Interface('192.168.1.10/24'), IPv4Address('192.168.1.1'),
                           IPv4Address('192.168.2.10'))
        self.server = DnsServer(self.lab.devices['PC2'], {
            'web.lab.local': '192.168.2.10', 'www.example.com': 'alias:web.lab.local'})
        self.en = Cmd(self.lab, 'PC1', 'en')
        self.fr = Cmd(self.lab, 'PC1')
        self.en.type('ping 192.168.2.10')  # the router knows both PCs

    def test_ping_a_name_shows_its_canonical_name(self):
        self.assertTrue(self.en.type('ping www.example.com').startswith(
            '\nPinging web.lab.local [192.168.2.10] with 32 bytes of data:\n'
            'Reply from 192.168.2.10: bytes=32 time<1ms TTL=127\n'))
        text = self.fr.type('ping www.example.com')
        self.assertTrue(text.startswith(
            '\nEnvoi d’une requête \'ping\' sur web.lab.local [192.168.2.10] avec 32 octets '
            'de données :\n'), text)
        self.assertIn('\nStatistiques Ping pour 192.168.2.10:\n', text)

    def test_the_dns_cache_keeps_an_answer(self):
        self.en.type('ping web.lab.local')
        self.en.type('ping web.lab.local')
        self.assertEqual(len(self.server.asked), 1)

    def test_a_name_the_server_does_not_know(self):
        self.assertEqual(self.en.type('ping nothing.lab.local'),
                         'Ping request could not find host nothing.lab.local. Please check the '
                         'name and try again.\n')
        self.assertEqual(self.fr.type('ping nothing.lab.local'),
                         lab_line('ping_not_found', name='nothing.lab.local') + '\n')
        self.assertEqual(self.en.type('tracert nothing.lab.local'),
                         'Unable to resolve target system name nothing.lab.local.\n')

    def test_a_silent_server_is_asked_five_times(self):
        self.server.silent = True
        reply = self.en.session.execute('ping web.lab.local')
        started = self.lab.clock.now
        self.lab.run_while(lambda: not reply.job.done)
        self.assertEqual(self.lab.clock.now - started, 10 * SECOND)
        self.assertEqual(len(self.server.asked), 5)
        idents = {message.ident for message in self.server.asked}
        self.assertEqual(len(idents), 1)  # the same question each time

    def test_tracert_to_a_name(self):
        self.assertTrue(self.fr.type('tracert www.example.com').startswith(
            '\nDétermination de l’itinéraire vers web.lab.local [192.168.2.10]\n'
            'avec un maximum de 30 sauts :\n\n'
            '  1    <1 ms    <1 ms    <1 ms  192.168.1.1\n'))
        self.assertTrue(self.en.type('tracert -d www.example.com').startswith(
            '\nTracing route to web.lab.local [192.168.2.10]\nover a maximum of 30 hops:\n\n'))

    def test_names_the_lab_does_not_look_up(self):
        self.assertEqual(self.en.type('ping localhost'),
                         lab_line('names_local', name='localhost') + '\n')
        self.assertEqual(self.en.type('ping web'), lab_line('single_label', name='web') + '\n')
        self.assertEqual(self.server.asked, [])

    def test_a_name_dns_cannot_carry(self):
        for name in ('شو.com', 'é.com', 'x' * 64 + '.com', 'a..b'):
            for command in ('ping', 'tracert', 'nslookup'):
                self.assertEqual(self.en.type(f'{command} {name}'),
                                 lab_line('dns_name', name=name) + '\n')
        self.assertEqual(self.en.type('nslookup شو'), lab_line('dns_name', name='شو') + '\n')
        self.assertEqual(self.server.asked, [])

    def test_a_number_is_made_of_0_to_9(self):
        for word in ('²', '٣'):
            self.assertEqual(self.en.type(f'ping -n {word} 192.168.2.10'),
                             lab_line('option_number', option='n') + '\n')

    def test_a_name_with_no_dot_takes_the_suffix(self):
        self.assertIsNone(asked_name(self.pc1, 'web'))
        self.assertEqual(asked_name(self.pc1, 'web.lab.local.'), 'web.lab.local')

    def test_nslookup_a_name(self):
        self.assertEqual(self.fr.type('nslookup www.example.com'), '\n'.join([
            'Serveur :   web.lab.local',
            'Address:  192.168.2.10',
            '',
            'Réponse ne faisant pas autorité :',
            'Nom :    web.lab.local',
            'Address:  192.168.2.10',
            'Aliases:  www.example.com',
            '',
        ]))
        kinds = [message.questions[0].type for message in self.server.asked]
        self.assertEqual(kinds, [12, 1, 28])  # PTR of the server, then A and AAAA

    def test_an_authoritative_answer(self):
        self.server.authority = True
        self.assertEqual(self.en.type('nslookup web.lab.local'), '\n'.join([
            'Server:  web.lab.local', 'Address:  192.168.2.10', '',
            'Name:    web.lab.local', 'Address:  192.168.2.10', '']))

    def test_nslookup_an_address(self):
        self.assertEqual(self.en.type('nslookup 192.168.2.10'), '\n'.join([
            'Server:  web.lab.local', 'Address:  192.168.2.10', '',
            'Name:    web.lab.local', 'Address:  192.168.2.10', '']))
        self.assertEqual(self.fr.type('nslookup 192.168.1.10'), '\n'.join([
            'Serveur :   web.lab.local', 'Address:  192.168.2.10', '',
            '*** web.lab.local ne parvient pas à trouver 192.168.1.10 : Non-existent domain',
            '']))

    def test_nslookup_with_a_server_that_does_not_answer(self):
        self.server.silent = True
        self.assertEqual(self.fr.type('nslookup web.lab.local'), '\n'.join([
            TIMED_OUT, 'Serveur :   UnKnown', 'Address:  192.168.2.10', '',
            TIMED_OUT, TIMED_OUT, TIMED_OUT, TIMED_OUT,
            '*** Le délai de la requête sur UnKnown est dépassé.', '']))
        self.assertEqual(self.en.type('nslookup 192.168.1.10'), '\n'.join([
            TIMED_OUT, 'Server:  UnKnown', 'Address:  192.168.2.10', '',
            TIMED_OUT, '*** Request to UnKnown timed-out', '']))

    def test_nslookup_options_are_not_simulated(self):
        self.assertEqual(self.en.type('nslookup'), lab_line('nslookup') + '\n')
        self.assertEqual(self.en.type('nslookup -type=mx example.com'),
                         lab_line('nslookup') + '\n')
        self.pc1.configure(IPv4Interface('192.168.1.10/24'), IPv4Address('192.168.1.1'))
        self.assertEqual(self.en.type('nslookup example.com'),
                         lab_line('nslookup_no_server') + '\n')


if __name__ == '__main__':
    unittest.main()
