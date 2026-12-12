"""NAT on an IOS router: inside hosts reach the Internet through PAT, a pool or a static rule,
and `show ip nat translations`, the questions and the messages are a real router's."""

import unittest

from helpers import Console, cable, ip, pc, ping, router_port, trace

from netlabs.devices.nat import Translation
from netlabs.engine.events import Note
from netlabs.lab import Lab
from netlabs.net.packets import PROTO_ICMP, PROTO_UDP, Ipv4, Udp

HEADER = 'Pro Inside global      Inside local       Outside local      Outside global'
SETUP = ('interface g0/0', 'ip nat inside', 'interface g0/1', 'ip nat outside', 'exit',
         'access-list 1 permit 192.168.1.0 0.0.0.255')
PAT = 'ip nat inside source list 1 interface g0/1 overload'
FLOW = r'^icmp {global_}:(\d+) +{local}:\1 +8\.8\.8\.8:\1 +8\.8\.8\.8:\1$'
DYNAMIC_IN_USE = '\nDynamic mapping in use, do you want to delete all entries? [no]: '
STATIC_IN_USE = 'Static entry in use, do you want to delete child entries? [no]: '


def internet(lab: Lab) -> None:
    """PC1 and PC2 - SW1 - R1 - ISP - SRV. R1's LAN is private: the ISP has no route to it."""
    pc(lab, 'PC1', '192.168.1.10/24', '192.168.1.1')
    pc(lab, 'PC2', '192.168.1.11/24', '192.168.1.1')
    pc(lab, 'SRV', '8.8.8.8/24', '8.8.8.1')
    lab.add('cisco-2960', 'SW1')
    r1 = lab.add('cisco-2911', 'R1')
    isp = lab.add('cisco-2911', 'ISP')
    cable(lab, 'PC1', 'Ethernet', 'SW1', 'FastEthernet0/1')
    cable(lab, 'PC2', 'Ethernet', 'SW1', 'FastEthernet0/2')
    cable(lab, 'R1', 'GigabitEthernet0/0', 'SW1', 'GigabitEthernet0/1')
    cable(lab, 'R1', 'GigabitEthernet0/1', 'ISP', 'GigabitEthernet0/0')
    cable(lab, 'ISP', 'GigabitEthernet0/1', 'SRV', 'Ethernet')
    router_port(r1, 'GigabitEthernet0/0', '192.168.1.1/24')
    router_port(r1, 'GigabitEthernet0/1', '209.165.200.226/29')
    router_port(isp, 'GigabitEthernet0/0', '209.165.200.225/29')
    router_port(isp, 'GigabitEthernet0/1', '8.8.8.1/24')


class NatTest(unittest.TestCase):
    def setUp(self):
        self.lab = Lab()
        internet(self.lab)
        self.r1 = Console(self.lab, 'R1')
        self.r1.type('enable', 'configure terminal', 'ip route 0.0.0.0 0.0.0.0 209.165.200.225')
        self.nat = self.lab.devices['R1'].nat
        self.notes = []
        self.lab.fabric.listeners.append(
            lambda event: self.notes.append(event.code) if isinstance(event, Note) else None)

    def reach(self, name: str, dst: str = '8.8.8.8') -> str:
        """A first ping fills the ARP tables on the way (IOS drops the packet that waits for
        ARP); what the second one gets."""
        ping(self.lab, self.lab.devices[name], dst)
        return ping(self.lab, self.lab.devices[name], dst)

    def rows(self) -> list[str]:
        return self.r1.type('do show ip nat translations').splitlines()

    def test_without_nat_the_replies_find_no_way_back(self):
        self.assertEqual(self.reach('PC1'), '....')
        self.assertEqual(self.rows(), [])  # an empty table prints nothing at all

    def test_pat_on_the_outside_interface(self):
        self.r1.type(*SETUP, PAT)
        self.assertEqual(self.reach('PC1'), '!!!!')
        self.assertEqual(self.reach('PC2'), '!!!!')
        rows = self.rows()
        self.assertEqual(rows[0], HEADER)
        self.assertEqual(len(rows), 5)  # two pings each, one flow each: no `---` entry
        for row, local in zip(rows[1:], ('10', '10', '11', '11')):
            self.assertRegex(row, FLOW.format(global_=r'209\.165\.200\.226',
                                              local=r'192\.168\.1\.' + local))
        self.assertIn('nat.out', self.notes)
        self.assertIn('nat.in', self.notes)

    def test_pat_keeps_a_free_port_and_moves_a_taken_one_within_its_group(self):
        self.r1.type(*SETUP, PAT)
        stack = self.lab.devices['R1'].stack
        inside = stack.interfaces['GigabitEthernet0/0']
        outside = stack.interfaces['GigabitEthernet0/1']

        def port(source: str, sport: int) -> int:
            packet = Ipv4(ip(source), ip('8.8.8.8'), PROTO_UDP, Udp(sport, 53), 64)
            return self.nat.outbound(packet, inside, outside).payload.sport

        self.assertEqual(port('192.168.1.10', 1100), 1100)
        self.assertEqual(port('192.168.1.11', 1100), 1024)
        self.assertEqual(port('192.168.1.10', 1100), 1100)  # the same flow: the same port
        self.assertEqual(port('192.168.1.11', 600), 600)
        self.assertEqual(port('192.168.1.12', 600), 512)

    def test_the_table_is_laid_out_as_a_real_router_prints_it(self):
        self.nat.table += [
            Translation(ip('192.168.30.30'), ip('209.165.200.5')),
            Translation(ip('192.168.10.6'), ip('209.165.200.4'), PROTO_ICMP, 18, 1024,
                        ip('209.165.201.10'), 1024),
            Translation(ip('192.168.30.30'), ip('209.165.200.4'), PROTO_ICMP, 4, 1025,
                        ip('209.165.201.10'), 1025),
            Translation(ip('10.20.30.120'), ip('192.168.1.120'), PROTO_UDP, 39717, 39717,
                        ip('192.168.1.71'), 53),
        ]
        self.assertEqual(self.rows(), [
            HEADER,
            'icmp 209.165.200.4:1024 192.168.10.6:18   209.165.201.10:18  209.165.201.10:1024',
            'icmp 209.165.200.4:1025 192.168.30.30:4   209.165.201.10:4   209.165.201.10:1025',
            'udp 192.168.1.120:39717 10.20.30.120:39717 192.168.1.71:53   192.168.1.71:53',
            '--- 209.165.200.5      192.168.30.30      ---                ---'])

    def test_a_static_rule_lets_the_outside_reach_an_inside_host(self):
        self.r1.type(*SETUP, 'ip nat inside source static 192.168.1.10 209.165.200.230')
        static = '--- 209.165.200.230    192.168.1.10       ---                ---'
        self.assertEqual(self.rows(), [HEADER, static])
        # the ISP asks who has 209.165.200.230: R1 answers for it
        self.assertEqual(self.reach('SRV', '209.165.200.230'), '!!!!')
        rows = self.rows()
        self.assertEqual(rows[-1], static)
        flow = FLOW.format(global_=r'209\.165\.200\.230', local=r'192\.168\.1\.10')
        for row in rows[1:-1]:
            self.assertRegex(row, flow)
        self.assertEqual(self.reach('PC1'), '!!!!')  # PC1 goes out as 209.165.200.230
        self.assertEqual(self.reach('PC2'), '....')  # no rule for PC2: it goes out untranslated

    def test_a_pool_lends_each_host_an_address(self):
        self.r1.type(*SETUP,
                     'ip nat pool PUBLIC 209.165.200.228 209.165.200.228 netmask 255.255.255.248',
                     'ip nat inside source list 1 pool PUBLIC')
        self.assertEqual(self.reach('PC1'), '!!!!')
        self.assertEqual(self.rows()[-1],
                         '--- 209.165.200.228    192.168.1.10       ---                ---')
        self.assertEqual(self.reach('PC2'), '....')  # the pool's one address is lent to PC1
        self.assertIn('nat.exhausted', self.notes)
        self.r1.type('do clear ip nat translation *')
        self.assertEqual(self.rows(), [])
        self.assertEqual(self.reach('PC2'), '!!!!')
        self.assertEqual(self.rows()[-1],
                         '--- 209.165.200.228    192.168.1.11       ---                ---')

    def test_an_overloaded_pool_is_shared(self):
        self.r1.type(*SETUP,
                     'ip nat pool PUBLIC 209.165.200.228 209.165.200.228 prefix-length 29',
                     'ip nat inside source list 1 pool PUBLIC overload')
        self.assertEqual(self.reach('PC1'), '!!!!')
        self.assertEqual(self.reach('PC2'), '!!!!')
        self.assertEqual({entry.inside_global for entry in self.nat.table},
                         {ip('209.165.200.228')})

    def test_a_missing_pool_drops_the_packets(self):
        self.r1.type(*SETUP, 'ip nat inside source list 1 pool NOWHERE')
        self.assertEqual(self.reach('PC1'), '....')
        self.assertIn('nat.no-pool', self.notes)

    def test_traceroute_errors_are_translated_back(self):
        self.r1.type(*SETUP, PAT)
        self.reach('PC1')
        pc1 = self.lab.devices['PC1']
        path = ['192.168.1.1', '209.165.200.225', '8.8.8.8']
        self.assertEqual(trace(self.lab, pc1, '8.8.8.8'), path)
        self.assertEqual(trace(self.lab, pc1, '8.8.8.8', method='udp'), path)
        self.assertIn('udp 209.165.200.226:', self.r1.type('do show ip nat translations'))

    def test_entries_time_out(self):
        self.r1.type(*SETUP, PAT)
        self.reach('PC1')
        self.lab.run(59)  # ICMP: 60 seconds after the last echo; the first ping's has gone
        self.assertEqual(len(self.rows()), 2)
        self.lab.run(2)
        self.assertEqual(self.rows(), [])
        self.r1.type('no ' + PAT, 'ip nat pool P 209.165.200.228 209.165.200.229 prefix-length 29',
                     'ip nat inside source list 1 pool P',
                     'ip nat inside source static 192.168.1.11 209.165.200.230')
        self.reach('PC1')
        self.lab.run(23 * 3600)
        self.assertEqual(self.rows()[1:], [
            '--- 209.165.200.230    192.168.1.11       ---                ---',
            '--- 209.165.200.228    192.168.1.10       ---                ---'])
        self.lab.run(3600)  # a lent address: 24 hours; a static rule's entry stays
        self.assertEqual(self.rows()[1:],
                         ['--- 209.165.200.230    192.168.1.11       ---                ---'])

    def test_a_rule_in_use_asks_before_it_goes(self):
        self.r1.type(*SETUP, PAT)
        self.reach('PC1')
        self.assertEqual(self.r1.type('ip nat inside source list 1 pool OTHER'),
                         '%Dynamic mapping in use, cannot change')
        self.assertEqual(self.r1.type('no ' + PAT), '')
        self.assertEqual(self.r1.prompt(), DYNAMIC_IN_USE)
        self.r1.type('')  # the default answer is no
        self.assertEqual(len(self.nat.rules), 1)
        self.assertEqual(self.r1.prompt(), 'Router(config)#')
        self.r1.type('no ip nat inside source list 1 pool ANY', 'yes')  # the list names it
        self.assertEqual(self.nat.rules, [])
        self.assertEqual(self.rows(), [])

    def test_a_static_rule_in_use_asks_before_it_goes(self):
        self.assertEqual(self.r1.type('no ip nat inside source static 192.168.1.10 '
                                      '209.165.200.230'), '%Translation not found')
        self.r1.type(*SETUP, 'ip nat inside source static 192.168.1.10 209.165.200.230')
        self.reach('PC1')
        self.r1.type('no ip nat inside source static 192.168.1.10 209.165.200.230')
        self.assertEqual(self.r1.prompt(), STATIC_IN_USE)
        self.r1.type('n')
        self.assertEqual(len(self.nat.statics), 1)
        self.r1.type('no ip nat inside source static 192.168.1.10 209.165.200.230', 'y')
        self.assertEqual((self.nat.statics, self.rows()), ([], []))
        self.r1.type('ip nat inside source static 192.168.1.10 209.165.200.230',
                     'no ip nat inside source static 192.168.1.10 209.165.200.230')
        self.assertEqual(self.r1.prompt(), 'Router(config)#')  # its own entry only: no question
        self.assertEqual(self.nat.statics, [])

    def test_a_pool_in_use_cannot_change(self):
        self.r1.type('ip nat pool P 10.0.0.1 10.0.0.2 prefix-length 24',
                     'ip nat inside source list 1 pool P')
        self.assertEqual(self.r1.type('no ip nat pool NOPE'), '%Pool NOPE not found')
        self.nat.table.append(Translation(ip('192.168.1.10'), ip('10.0.0.1'),
                                          rule=self.nat.rules[0], expires=10**12))
        self.assertEqual(self.r1.type('ip nat pool P 10.0.0.1 10.0.0.3 prefix-length 24'),
                         '%Pool P in use, cannot redefine')
        self.assertEqual(self.r1.type('no ip nat pool P'), '%Pool P in use, cannot destroy')
        self.r1.type('do clear ip nat translation *', 'no ip nat pool P')
        self.assertEqual(self.nat.pools, {})

    def test_the_lab_says_what_it_does_not_take(self):
        for line in ('ip nat pool P 10.0.0.9 10.0.0.1 netmask 255.255.255.0',
                     'ip nat pool P 10.0.0.1 10.0.1.1 netmask 255.255.255.0',
                     'ip nat pool P 10.0.0.1 10.0.0.2 netmask 255.0.255.0',
                     'no ip nat inside source list 1 pool P',
                     'ip nat outside source static 1.1.1.1 2.2.2.2',
                     'ip nat inside source static tcp 192.168.1.10 80 209.165.200.230 80',
                     'ip nat inside destination list 1 pool P',
                     'do show ip nat statistics'):
            self.assertTrue(self.r1.type(line).startswith('Network LABS : '), line)
        self.r1.type('ip nat inside source static 192.168.1.10 209.165.200.230')
        self.assertEqual(self.r1.type('ip nat inside source static 192.168.1.10 '
                                      '209.165.200.230'), '')  # the same rule again
        self.assertTrue(self.r1.type('ip nat inside source static 192.168.1.10 '
                                     '209.165.200.231').startswith('Network LABS : '))
        self.assertEqual(self.nat.pools, {})

    def test_the_running_config_lines(self):
        self.r1.type(*SETUP,
                     'ip nat pool PUBLIC 209.165.200.228 209.165.200.229 netmask 255.255.255.248',
                     'ip nat pool SMALL 10.1.1.1 10.1.1.6 prefix-length 29',
                     'ip nat inside source list 1 pool PUBLIC overload',
                     'ip nat inside source list 2 interface g0/1 overload',
                     'ip nat inside source static 192.168.1.10 209.165.200.230', 'end')
        text = self.r1.system.running_config()
        self.assertIn('\n'.join([
            'interface GigabitEthernet0/0', ' ip address 192.168.1.1 255.255.255.0',
            ' ip nat inside', ' ip virtual-reassembly in', ' duplex auto', ' speed auto', '!',
            'interface GigabitEthernet0/1', ' ip address 209.165.200.226 255.255.255.248',
            ' ip nat outside', ' ip virtual-reassembly in', ' duplex auto']), text)
        start = text.index('ip nat pool')
        self.assertEqual(text[start:text.index('!', start)], '\n'.join([
            'ip nat pool PUBLIC 209.165.200.228 209.165.200.229 netmask 255.255.255.248',
            'ip nat pool SMALL 10.1.1.1 10.1.1.6 prefix-length 29',
            'ip nat inside source list 1 pool PUBLIC overload',
            'ip nat inside source list 2 interface GigabitEthernet0/1 overload',
            'ip nat inside source static 192.168.1.10 209.165.200.230',
            'ip route 0.0.0.0 0.0.0.0 209.165.200.225', '']))

    def test_virtual_reassembly_stays_after_no_ip_nat(self):
        self.r1.type('interface g0/0', 'ip nat inside', 'no ip nat inside', 'end')
        text = self.r1.system.running_config()
        self.assertIn('255.255.255.0\n ip virtual-reassembly in\n duplex auto', text)
        self.assertEqual(self.nat.roles, {})
        self.r1.type('configure terminal', 'interface g0/0', 'no ip virtual-reassembly in')
        self.assertNotIn('virtual-reassembly', self.r1.system.running_config())

    def test_the_configuration_reads_back(self):
        self.r1.type(*SETUP, 'ip nat pool P 209.165.200.228 209.165.200.229 prefix-length 29',
                     'ip nat inside source list 1 pool P',
                     'ip nat inside source static 192.168.1.11 209.165.200.230', 'end')
        text = self.r1.system.running_config().split('\n', 3)[3]
        other = Lab()
        other.add('cisco-2911', 'R1')
        copy = Console(other, 'R1')
        self.assertEqual(copy.system.boot(text), [])
        nat = other.devices['R1'].nat
        self.assertEqual((nat.roles, nat.pools, nat.rules, nat.statics),
                         (self.nat.roles, self.nat.pools, self.nat.rules, self.nat.statics))
        self.assertEqual(copy.system.settings.reassembly, self.r1.system.settings.reassembly)
        self.assertEqual(copy.type('enable', 'show ip nat translations').splitlines()[1:],
                         ['--- 209.165.200.230    192.168.1.11       ---                ---'])

    def test_what_question_mark_lists(self):
        session = self.r1.session
        self.assertEqual(session.help('ip nat inside source list 1 '), '\n'.join([
            '  interface  Specify interface for global address',
            '  pool       Name pool of global addresses']))
        self.assertEqual(session.help('ip nat pool P 10.0.0.1 10.0.0.2 '), '\n'.join([
            '  netmask        Specify the network mask',
            '  prefix-length  Specify the prefix length']))
        self.r1.type('interface g0/0')
        self.assertEqual(session.help('ip nat ').splitlines()[1:], [
            '  inside   Inside interface for address translation',
            '  outside  Outside interface for address translation'])
        self.r1.type('end')
        self.assertEqual(session.help('show ip nat ').splitlines()[:2], [
            '  statistics    Translation statistics',
            '  translations  Translation entries'])
        self.assertEqual(self.r1.type('show ip nat'), '% Incomplete command.')

    def test_a_factory_reset_forgets_nat(self):
        self.r1.type(*SETUP, PAT)
        self.reach('PC1')
        self.lab.devices['R1'].factory_reset()
        self.assertEqual((self.nat.roles, self.nat.rules, self.nat.table), ({}, [], []))


if __name__ == '__main__':
    unittest.main()
