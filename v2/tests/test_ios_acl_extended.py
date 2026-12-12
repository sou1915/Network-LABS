"""Extended IP access lists on an IOS router: what `?` lists, the entries IOS takes, `show
access-lists` and the running-config, as real routers print them (docs/FIDELITY.md)."""

import unittest

from helpers import Console

from netlabs.lab import Lab


def console(model: str = 'cisco-2911') -> Console:
    lab = Lab()
    lab.add(model, 'R1')
    router = Console(lab, 'R1')
    router.type('enable', 'configure terminal')
    return router


def texts(router: Console, line: str) -> dict[str, str]:
    """Each word `?` lists after LINE, with its help text (the lab's own lines left out)."""
    rows = router.session.help(line).splitlines()
    return dict((row.split(None, 1) + [''])[:2] for row in rows if row.startswith('  '))


class ExtendedAclTest(unittest.TestCase):
    def setUp(self):
        self.r1 = console()
        self.acls = self.r1.system.device.acls

    def test_help_lists_what_a_real_router_lists(self):
        help_ = self.r1.session.help
        self.assertEqual(help_('access-list 101 '), '\n'.join([
            '  deny     Specify packets to reject',
            '  dynamic  Specify a DYNAMIC list of PERMITs or DENYs',
            '  permit   Specify packets to forward',
            '  remark   Access list entry comment']))
        protocols = texts(self.r1, 'access-list 101 permit ')
        self.assertEqual(list(protocols), [
            '<0-255>', 'ahp', 'eigrp', 'esp', 'gre', 'icmp', 'igmp', 'ip', 'ipinip', 'nos',
            'ospf', 'pcp', 'pim', 'tcp', 'udp'])
        self.assertEqual(protocols['ip'], 'Any Internet Protocol')
        self.assertEqual(help_('access-list 101 permit ip '), '\n'.join([
            '  A.B.C.D  Source address',
            '  any      Any source host',
            '  host     A single source host']))
        self.assertEqual(help_('access-list 101 permit ip 10.0.0.0 '),
                         '  A.B.C.D  Source wildcard bits')
        self.assertEqual(help_('access-list 101 permit ip any host '),
                         '  Hostname or A.B.C.D  Destination address')
        self.assertEqual(list(texts(self.r1, 'access-list 101 permit ip any any ')), [
            'dscp', 'fragments', 'log', 'log-input', 'precedence', 'time-range', 'tos', '<cr>'])

    def test_ports_and_icmp_messages_by_name(self):
        after_source = texts(self.r1, 'access-list 101 permit tcp any ')
        self.assertEqual(list(after_source), ['A.B.C.D', 'any', 'eq', 'gt', 'host', 'lt', 'neq',
                                              'range'])
        self.assertEqual(after_source['eq'], 'Match only packets on a given port number')
        tcp = texts(self.r1, 'access-list 101 permit tcp any any eq ')
        self.assertEqual(tcp['<0-65535>'], 'Port number')
        self.assertEqual(tcp['www'], 'World Wide Web (HTTP, 80)')
        self.assertEqual(tcp['drip'], 'Dynamic Routing Information Protocol (3949)')
        udp = texts(self.r1, 'access-list 101 permit udp any any eq ')
        self.assertEqual(udp['domain'], 'Domain Name Service (DNS, 53)')
        self.assertNotIn('www', udp)
        icmp = texts(self.r1, 'access-list 101 permit icmp any any ')
        self.assertEqual(icmp['echo'], 'Echo (ping)')
        self.assertEqual(icmp['unreachable'], 'All unreachables')
        self.assertEqual(texts(self.r1, 'access-list 101 permit tcp any any ')['established'],
                         'Match established connections')

    def test_show_access_lists(self):
        self.r1.type('access-list 101 permit tcp host 192.168.10.3 host 10.2.2.1 eq 22',
                     'access-list 101 permit tcp any any eq 80',
                     'access-list 101 deny icmp 10.30.0.0 0.0.0.255 10.40.0.0 0.0.0.255 echo',
                     'access-list 101 permit udp any eq 53 any range 1024 2000',
                     'access-list 101 permit 89 any any',
                     'access-list 101 permit icmp any any 3 13',
                     'access-list 1 permit any', 'access-list 2000 permit ip any any', 'end')
        self.assertEqual(self.r1.type('show access-lists'), '\n'.join([
            'Standard IP access list 1',
            '    10 permit any',
            'Extended IP access list 101',
            '    10 permit tcp host 192.168.10.3 host 10.2.2.1 eq 22',
            '    20 permit tcp any any eq www',
            '    30 deny icmp 10.30.0.0 0.0.0.255 10.40.0.0 0.0.0.255 echo',
            '    40 permit udp any eq domain any range 1024 2000',
            '    50 permit ospf any any',
            '    60 permit icmp any any 3 13',
            'Extended IP access list 2000',
            '    10 permit ip any any']))
        self.assertEqual(self.r1.type('show access-lists 2000'),
                         'Extended IP access list 2000\n    10 permit ip any any')

    def test_the_running_config_lines(self):
        self.r1.type('access-list 110 remark Web only',
                     'access-list 110 permit tcp any host 10.1.1.77 eq 80',
                     'access-list 110 deny tcp any any eq 515',
                     'access-list 110 deny udp any any eq 515',
                     'access-list 110 deny ip 10.1.1.77 0.0.0.255 any', 'end')
        text = self.r1.system.running_config()
        start = text.index('access-list')
        self.assertEqual(text[start:text.index('line con 0')], '\n'.join([
            'access-list 110 remark Web only',
            'access-list 110 permit tcp any host 10.1.1.77 eq www',
            'access-list 110 deny   tcp any any eq lpd',
            'access-list 110 deny   udp any any eq 515',
            'access-list 110 deny   ip 10.1.1.0 0.0.0.255 any',
            '!', '']))

    def test_the_configuration_reads_back(self):
        self.r1.type('access-list 101 remark Inside',
                     'access-list 101 permit udp 192.168.1.0 0.0.0.255 any eq bootps',
                     'access-list 101 deny icmp any host 10.1.1.1 echo-reply',
                     'access-list 101 permit tcp any gt 1023 any established',
                     'access-list 2600 permit 47 any any', 'end')
        text = self.r1.system.running_config().split('\n', 3)[3]
        other = Lab()
        router = other.add('cisco-2911', 'R1')
        self.assertEqual(Console(other, 'R1').system.boot(text), [])
        self.assertEqual(sorted(router.acls), ['101', '2600'])
        for name in ('101', '2600'):
            self.assertEqual(router.acls[name].entries, self.acls[name].entries)

    def test_the_same_entry_twice_is_kept_once(self):
        self.r1.type('access-list 101 permit ip any any', 'access-list 101 permit ip any any')
        self.assertEqual(len(self.acls['101'].entries), 1)

    def test_no_access_list_deletes_the_whole_list(self):
        self.r1.type('access-list 101 permit ip any any', 'access-list 101 deny tcp any any',
                     'access-list 102 permit ip any any', 'no access-list 101 deny tcp any any')
        self.assertEqual(list(self.acls), ['102'])
        self.r1.type('no access-list 102')
        self.assertEqual(self.acls, {})

    def test_what_the_lab_does_not_take(self):
        self.assertEqual(self.r1.type('access-list 101 permit ip host server any'),
                         'Network LABS : ce labo ne résout pas les noms (« server ») : tapez '
                         'une adresse IP.')
        for line in ('access-list 101 permit ip any any log',
                     'access-list 101 dynamic open permit ip any any',
                     'access-list 101 permit tcp any any eq 80 syn',
                     'access-list 101 permit icmp any any administratively-prohibited',
                     'no access-list 101 remark Old'):
            self.assertTrue(self.r1.type(line).startswith('Network LABS : '), line)
        self.assertEqual(self.acls, {})

    def test_ios_xe_lists_its_own_words(self):
        xe = console('cisco-csr1000v')
        self.assertIn('object-group', texts(xe, 'access-list 101 permit '))
        tcp = texts(xe, 'access-list 101 permit tcp any any eq ')
        self.assertEqual(tcp['msrpc'], 'MS Remote Procedure Call (135)')
        self.assertNotIn('drip', tcp)
        self.assertTrue(xe.type('access-list 101 permit dvmrp any any')
                        .startswith('Network LABS : '))
        self.assertEqual(xe.type('access-list 101 permit tcp any any eq 135'), '')
        self.assertIn('    10 permit tcp any any eq msrpc', xe.type('do show access-lists'))


class AccessGroupTest(unittest.TestCase):
    def test_ip_access_group_as_a_real_router_takes_it(self):
        r1 = console()
        r1.type('interface g0/0')
        self.assertEqual(r1.session.help('ip access-group '), '\n'.join([
            '  <1-199>      IP access list (standard or extended)',
            '  <1300-2699>  IP expanded access list (standard or extended)',
            '  WORD         Access-list name']))
        self.assertEqual(r1.session.help('ip access-group 1 '),
                         '  in   inbound packets\n  out  outbound packets')
        self.assertEqual(list(texts(r1, 'no ip access-group ')),
                         ['<1-199>', '<1300-2699>', 'WORD', 'in', 'out'])
        for line in ('ip access-group 1', 'no ip access-group', 'no ip access-group 1',
                     'no ip access-group NAME'):
            self.assertEqual(r1.type(line), '% Incomplete command.', line)
        r1.type('ip access-group 101 in', 'ip access-group 1 out', 'ip access-group 102 in')
        groups = r1.system.device.access_groups
        self.assertEqual(groups.bound, {('GigabitEthernet0/0', 'in'): '102',
                                        ('GigabitEthernet0/0', 'out'): '1'})
        self.assertEqual(r1.type('no ip access-group out'), '')
        self.assertEqual(groups.bound, {('GigabitEthernet0/0', 'in'): '102'})

    def test_the_binding_goes_with_its_interface(self):
        r1 = console()
        r1.type('interface g0/0.10', 'ip access-group 101 in', 'interface loopback 1',
                'ip access-group 1 out', 'exit')
        groups = r1.system.device.access_groups
        self.assertEqual(len(groups.bound), 2)
        r1.type('no interface g0/0.10', 'no interface loopback 1')
        self.assertEqual(groups.bound, {})
        r1.type('interface g0/1', 'ip access-group 7 in', 'end')
        r1.system.device.factory_reset()
        self.assertEqual(groups.bound, {})


if __name__ == '__main__':
    unittest.main()
