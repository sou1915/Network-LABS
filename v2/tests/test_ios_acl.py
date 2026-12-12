"""Standard IP access lists on an IOS router: what `?` lists, what IOS refuses, `show
access-lists` and the running-config, as real routers print them."""

import unittest

from helpers import Console, datagram, ip

from netlabs.devices.acl import StandardAcl
from netlabs.lab import Lab

COVERED = ("% Access rule can't be configured at higher sequence num as it is part of the "
           'existing rule at sequence num {}')


class AclTest(unittest.TestCase):
    def setUp(self):
        self.lab = Lab()
        self.lab.add('cisco-2911', 'R1')
        self.r1 = Console(self.lab, 'R1')
        self.r1.type('enable', 'configure terminal')
        self.acls = self.lab.devices['R1'].acls

    def test_help_lists_what_a_real_router_lists(self):
        session = self.r1.session
        rows = [row.split()[0] for row in session.help('access-list ').splitlines()]
        self.assertEqual(rows, ['<1-99>', '<100-199>', '<1100-1199>', '<1300-1999>', '<200-299>',
                                '<2000-2699>', '<700-799>', 'compiled', 'dynamic-extended',
                                'rate-limit'])
        self.assertEqual(session.help('access-list 1 '), '\n'.join([
            '  deny    Specify packets to reject',
            '  permit  Specify packets to forward',
            '  remark  Access list entry comment']))
        self.assertEqual(session.help('access-list 1 permit '), '\n'.join([
            '  A.B.C.D  Address to match',
            '  any      Any source host',
            '  host     A single host address']))
        self.assertEqual(session.help('access-list 1 deny 10.0.0.0 '), '\n'.join([
            '  A.B.C.D  Wildcard bits',
            '  log      Log matches against this entry',
            '  <cr>']))

    def test_show_access_lists(self):
        self.r1.type('access-list 1 permit 192.168.10.0 0.0.0.255',
                     'access-list 1 permit host 10.1.1.1',
                     'access-list 1 deny 172.16.0.0 0.0.255.255',
                     'access-list 1 permit any', 'access-list 1300 deny 10.9.9.9', 'end')
        self.assertEqual(self.r1.type('show access-lists'), '\n'.join([
            'Standard IP access list 1',
            '    10 permit 192.168.10.0, wildcard bits 0.0.0.255',
            '    20 permit 10.1.1.1',
            '    30 deny   172.16.0.0, wildcard bits 0.0.255.255',
            '    40 permit any',
            'Standard IP access list 1300',
            '    10 deny   10.9.9.9']))
        self.assertEqual(self.r1.type('show ip access-lists 1300'),
                         'Standard IP access list 1300\n    10 deny   10.9.9.9')
        self.assertEqual(self.r1.type('show access-lists 2'), '')

    def test_matches_are_counted_and_cleared(self):
        self.r1.type('access-list 1 permit 192.168.1.0 0.0.0.255', 'end')
        acl = self.acls['1']
        self.assertTrue(acl.admits(datagram('192.168.1.10')))
        self.assertFalse(acl.admits(datagram('192.168.2.10')))  # the implicit deny counts nothing
        self.assertIn('wildcard bits 0.0.0.255 (1 match)', self.r1.type('show access-lists'))
        acl.admits(datagram('192.168.1.11'))
        self.assertIn('wildcard bits 0.0.0.255 (2 matches)', self.r1.type('show access-lists'))
        self.r1.type('clear access-list counters 1')
        self.assertTrue(self.r1.type('show access-lists').endswith('wildcard bits 0.0.0.255'))

    def test_the_address_loses_the_bits_the_wildcard_ignores(self):
        self.r1.type('access-list 5 permit 192.168.20.77 0.0.0.255',
                     'access-list 5 permit 10.0.0.0 255.255.255.255')
        self.assertEqual(self.r1.type('do show access-lists'), '\n'.join([
            'Standard IP access list 5',
            '    10 permit 192.168.20.0, wildcard bits 0.0.0.255',
            '    20 permit any']))

    def test_an_entry_that_could_never_match_is_refused(self):
        self.r1.type('access-list 10 deny 10.10.1.0 0.0.0.255',
                     'access-list 10 permit 10.10.0.0 0.0.255.255')
        self.assertEqual(self.r1.type('access-list 10 permit host 10.10.2.20'), COVERED.format(20))
        self.assertEqual(self.r1.type('access-list 10 permit 10.10.1.5'), COVERED.format(10))
        self.assertEqual(self.r1.type('access-list 10 permit 10.0.0.0 0.255.255.255'), '')
        self.assertEqual(len(self.acls['10'].entries), 3)

    def test_no_access_list_deletes_the_whole_list(self):
        self.r1.type('access-list 1 permit 10.0.0.0 0.255.255.255', 'access-list 1 deny any',
                     'access-list 2 permit any', 'no access-list 1 deny any')
        self.assertEqual(list(self.acls), ['2'])
        self.r1.type('no access-list 2')
        self.assertEqual(self.acls, {})

    def test_the_running_config_lines(self):
        self.r1.type('access-list 1 remark Allow R1 LANs A',
                     'access-list 1 remark Allow R1 LANs Access',
                     'access-list 1 permit 192.168.10.0 0.0.0.255',
                     'access-list 1 permit host 10.1.1.1',
                     'access-list 1 deny any', 'access-list 7 remark Not used yet',
                     'ip route 0.0.0.0 0.0.0.0 10.0.0.1', 'end')
        text = self.r1.system.running_config()
        start = text.index('ip route')
        self.assertEqual(text[start:text.index('line con 0')], '\n'.join([
            'ip route 0.0.0.0 0.0.0.0 10.0.0.1',
            '!',
            'access-list 1 remark Allow R1 LANs Access',
            'access-list 1 permit 192.168.10.0 0.0.0.255',
            'access-list 1 permit 10.1.1.1',
            'access-list 1 deny   any',
            'access-list 7 remark Not used yet',
            '!', '']))

    def test_the_configuration_reads_back(self):
        self.r1.type('access-list 1 remark Inside hosts',
                     'access-list 1 permit 192.168.1.0 0.0.0.255',
                     'access-list 1 deny any', 'access-list 1300 permit 10.1.1.1', 'end')
        text = self.r1.system.running_config().split('\n', 3)[3]
        other = Lab()
        other.add('cisco-2911', 'R1')
        copy = Console(other, 'R1')
        self.assertEqual(copy.system.boot(text), [])
        acls = other.devices['R1'].acls
        self.assertEqual(sorted(acls), ['1', '1300'])
        self.assertEqual(acls['1'].entries, self.acls['1'].entries)
        self.assertEqual(acls['1300'].entries, self.acls['1300'].entries)

    def test_what_the_lab_does_not_simulate(self):
        for line in ('access-list 1 permit any log', 'access-list 100 permit ip any any log',
                     'no access-list 1 remark Old'):
            self.assertTrue(self.r1.type(line).startswith('Network LABS : '), line)
        self.assertTrue(self.r1.type('access-list 1 remark ' + 'x' * 101)
                        .startswith('Network LABS : '))
        self.assertEqual(self.acls, {})

    def test_a_factory_reset_forgets_the_lists(self):
        self.r1.type('access-list 1 permit any')
        self.lab.devices['R1'].factory_reset()
        self.assertEqual(self.acls, {})

    def test_a_switch_keeps_the_lab_voice(self):
        self.lab.add('cisco-2960', 'SW1')
        console = Console(self.lab, 'SW1')
        console.type('enable', 'configure terminal')
        self.assertTrue(console.type('access-list 1 permit any').startswith('Network LABS : '))
        self.assertTrue(console.type('do show access-lists').startswith('Network LABS : '))


class StandardAclTest(unittest.TestCase):
    def test_first_match_decides_then_the_implicit_deny(self):
        acl = StandardAcl('1')
        acl.add(False, ip('10.1.1.1'), ip('0.0.0.0'))
        acl.add(True, ip('10.1.1.0'), ip('0.0.0.255'))
        self.assertFalse(acl.admits(datagram('10.1.1.1')))
        self.assertTrue(acl.admits(datagram('10.1.1.2')))
        self.assertFalse(acl.admits(datagram('10.1.2.1')))
        self.assertEqual([entry.matches for entry in acl.entries], [1, 1])

    def test_a_remark_goes_with_the_next_entry(self):
        acl = StandardAcl('1')
        acl.remark = 'first'
        entry = acl.add(True, ip('10.0.0.1'), ip('0.0.0.0'))
        self.assertEqual((entry.remark, acl.remark), ('first', None))


if __name__ == '__main__':
    unittest.main()
