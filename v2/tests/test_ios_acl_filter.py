"""Access lists on a router's interfaces (ip access-group) filter the traffic for real: what
pings, traceroutes and the counters show then, as on a real router (docs/FIDELITY.md)."""

import unittest

from helpers import Cmd, Console, cable, ping, router_port, trace, two_lans
from test_ios_nat import internet

from netlabs.engine.events import Note
from netlabs.lab import Lab
from netlabs.net.packets import ICMP_UNREACHABLE, UNREACHABLE_ADMIN

NO_ICMP = ('access-list 110 deny icmp any any', 'access-list 110 permit ip any any')


class FilterTest(unittest.TestCase):
    def setUp(self):
        self.lab = Lab()
        self.router = two_lans(self.lab)
        self.r1 = Console(self.lab, 'R1')
        self.r1.type('enable', 'configure terminal')
        self.pc1, self.pc2 = self.lab.devices['PC1'], self.lab.devices['PC2']
        self.notes = []
        self.lab.fabric.listeners.append(
            lambda event: self.notes.append(event) if isinstance(event, Note) else None)

    def r2(self) -> Console:
        """R2, an IOS router on PC2's LAN (192.168.2.20), its ARP table filled by a ping."""
        r2 = self.lab.add('cisco-2911', 'R2')
        cable(self.lab, 'R2', 'GigabitEthernet0/0', 'SW2', 'FastEthernet0/2')
        router_port(r2, 'GigabitEthernet0/0', '192.168.2.20/24')
        console = Console(self.lab, 'R2')
        console.type('enable', 'configure terminal', 'ip route 0.0.0.0 0.0.0.0 192.168.2.1',
                     'end', 'ping 192.168.1.10')
        return console

    def test_an_inbound_list_drops_and_says_administratively_prohibited(self):
        self.r1.type('access-list 101 deny icmp host 192.168.1.10 any echo',
                     'access-list 101 permit ip any any', 'interface g0/0',
                     'ip access-group 101 in')
        self.assertEqual(ping(self.lab, self.pc1, '192.168.2.10'), 'UUUU')
        self.assertEqual(ping(self.lab, self.pc2, '192.168.1.10'), '!!!!')  # replies pass
        self.assertEqual(self.r1.type('do show access-lists'), '\n'.join([
            'Extended IP access list 101',
            '    10 deny icmp host 192.168.1.10 any echo (4 matches)',
            '    20 permit ip any any (4 matches)']))
        deny = next(note for note in self.notes if note.code == 'acl.deny')
        self.assertEqual(deny.data, {'acl': '101', 'interface': 'GigabitEthernet0/0',
                                     'direction': 'in', 'src': self.pc1.stack.interfaces[
                                         'Ethernet'].address.ip, 'dst': deny.data['dst']})
        error = next(note for note in self.notes if note.code == 'icmp.error')
        self.assertEqual((error.data['kind'], error.data['code']),
                         (ICMP_UNREACHABLE, UNREACHABLE_ADMIN))

    def test_an_inbound_list_guards_the_router_itself(self):
        self.r1.type(*NO_ICMP, 'interface g0/0', 'ip access-group 110 in')
        self.assertEqual(ping(self.lab, self.pc1, '192.168.1.1'), 'UUUU')

    def test_an_outbound_list_filters_what_the_router_forwards(self):
        self.r1.type('access-list 1 deny 192.168.1.0 0.0.0.255', 'access-list 1 permit any',
                     'interface g0/1', 'ip access-group 1 out')
        self.assertEqual(ping(self.lab, self.pc1, '192.168.2.10'), 'UUUU')
        self.assertEqual(ping(self.lab, self.pc1, '192.168.2.1'), '!!!!')  # not forwarded

    def test_what_the_router_sends_itself_passes_the_outbound_list(self):
        self.r1.type('access-list 2 deny any', 'interface g0/1', 'ip access-group 2 out')
        self.assertEqual(ping(self.lab, self.router, '192.168.2.10'), '.!!!!')  # ARP first
        self.assertEqual(ping(self.lab, self.pc1, '192.168.2.10'), 'UUUU')

    def test_a_list_that_does_not_exist_lets_everything_pass(self):
        self.r1.type('interface g0/0', 'ip access-group 150 in', 'ip access-group 7 out')
        ping(self.lab, self.pc2, '192.168.1.10')  # fills R1's ARP table
        self.assertEqual(ping(self.lab, self.pc1, '192.168.2.10'), '!!!!')

    def test_no_ip_access_group_lifts_the_filter(self):
        self.r1.type(*NO_ICMP, 'interface g0/0', 'ip access-group 110 in')
        ping(self.lab, self.pc2, '192.168.1.10')
        self.assertEqual(ping(self.lab, self.pc1, '192.168.2.10'), 'UUUU')
        self.r1.type('no ip access-group 110 in')
        self.assertEqual(ping(self.lab, self.pc1, '192.168.2.10'), '!!!!')

    def test_an_ios_router_sees_u_dot_u_dot_u(self):
        r2 = self.r2()
        self.r1.type(*NO_ICMP, 'interface g0/1', 'ip access-group 110 in')
        self.assertEqual(r2.type('ping 192.168.1.10'), '\n'.join([
            'Type escape sequence to abort.',
            'Sending 5, 100-byte ICMP Echos to 192.168.1.10, timeout is 2 seconds:',
            'U.U.U',  # one unreachable every 500 ms at most
            'Success rate is 0 percent (0/5)']))

    def test_traceroute_marks_the_router_that_refuses(self):
        r2 = self.r2()
        self.r1.type('access-list 120 deny udp any any', 'access-list 120 permit ip any any',
                     'interface g0/1', 'ip access-group 120 in')
        self.assertEqual(r2.type('traceroute 192.168.1.10').splitlines()[-1],
                         '  1 192.168.2.1 !A  *  !A')
        self.assertEqual(trace(self.lab, self.pc2, '192.168.1.10', method='icmp'),
                         ['192.168.2.1', '192.168.1.10'])  # ICMP probes pass

    def test_windows_says_what_the_lab_knows(self):
        self.r1.type(*NO_ICMP, 'interface g0/0', 'ip access-group 110 in')
        lines = Cmd(self.lab, 'PC1').type('ping -n 1 192.168.2.10').splitlines()
        self.assertIn('Network LABS : 192.168.1.1 refuse ce paquet (liste d’accès : ICMP code '
                      '13) ; ce que Windows affiche ici n’est pas encore vérifié.', lines)

    def test_the_running_config_and_its_read_back(self):
        self.r1.type(*NO_ICMP, 'access-list 5 permit any', 'interface g0/0',
                     'ip access-group 110 in', 'ip access-group 5 out', 'ip nat inside', 'end')
        text = self.r1.system.running_config()
        start = text.index('interface GigabitEthernet0/0\n')
        self.assertEqual(text[start:text.index('!', start)], '\n'.join([
            'interface GigabitEthernet0/0',
            ' ip address 192.168.1.1 255.255.255.0',
            ' ip access-group 110 in',
            ' ip access-group 5 out',
            ' ip nat inside',
            ' ip virtual-reassembly in',
            ' duplex auto',
            ' speed auto', '']))
        other = Lab()
        router = other.add('cisco-2911', 'R1')
        self.assertEqual(Console(other, 'R1').system.boot(text.split('\n', 3)[3]), [])
        self.assertEqual(router.access_groups.bound, self.router.access_groups.bound)


class NatListTest(unittest.TestCase):
    def test_an_extended_list_picks_the_hosts_to_translate(self):
        lab = Lab()
        internet(lab)
        r1 = Console(lab, 'R1')
        r1.type('enable', 'configure terminal', 'ip route 0.0.0.0 0.0.0.0 209.165.200.225',
                'interface g0/0', 'ip nat inside', 'interface g0/1', 'ip nat outside', 'exit',
                'access-list 101 permit ip host 192.168.1.10 any',
                'ip nat inside source list 101 interface g0/1 overload')
        for name, marks in (('PC1', '!!!!'), ('PC2', '....')):
            ping(lab, lab.devices[name], '8.8.8.8')  # fills the ARP tables on the way
            self.assertEqual(ping(lab, lab.devices[name], '8.8.8.8'), marks, name)


if __name__ == '__main__':
    unittest.main()
