"""IOS EXEC mode: prompts, help, errors, ping and traceroute, show tables, passwords."""

import unittest

from helpers import Console, two_lans

from netlabs.engine.scheduler import SECOND
from netlabs.lab import Lab

INVALID = "% Invalid input detected at '^' marker."


class ExecTest(unittest.TestCase):
    def setUp(self):
        self.lab = Lab()
        two_lans(self.lab)
        self.r1 = Console(self.lab, 'R1')
        self.sw1 = Console(self.lab, 'SW1')

    def test_the_prompt_follows_the_mode(self):
        seen = [self.r1.prompt()]
        for line in ('enable', 'configure terminal', 'interface g0/0', 'exit', 'end', 'disable'):
            self.r1.type(line)
            seen.append(self.r1.prompt())
        self.assertEqual(seen, ['Router>', 'Router#', 'Router(config)#', 'Router(config-if)#',
                                'Router(config)#', 'Router#', 'Router>'])

    def test_question_mark_lists_the_commands(self):
        self.assertEqual(self.r1.session.help('show ip '), '\n'.join([
            '  access-lists  List IP access lists',
            '  arp           IP ARP table',
            '  dhcp          Show items in the DHCP database',
            '  eigrp         IP-EIGRP show commands',
            '  interface     IP interface status and configuration',
            '  nat           IP NAT information',
            '  ospf          OSPF information',
            '  protocols     IP routing protocol process parameters and statistics',
            '  rip           IP RIP show commands',
            '  route         IP routing table',
            '  ssh           Information on SSH',
        ]))
        self.assertEqual(self.r1.session.help('sh'), 'show  ')
        self.assertEqual(self.r1.session.help('xyz'), '% Unrecognized command')
        self.r1.type('enable', 'configure terminal', 'interface g0/0')
        self.assertEqual(self.r1.session.help('ip address 10.0.0.1 '), '  A.B.C.D  IP subnet mask')
        self.assertEqual(self.r1.session.help('speed '), '\n'.join([
            '  10    Force 10 Mbps operation',
            '  100   Force 100 Mbps operation',
            '  1000  Force 1000 Mbps operation',
            '  auto  Enable AUTO speed configuration',
        ]))

    def test_tab_completes_a_word_only_one_command_starts_with(self):
        self.assertEqual(self.r1.session.complete('sh'), 'show ')
        self.r1.type('enable')
        self.assertEqual(self.r1.session.complete('c'), 'c')  # clear, configure, copy

    def test_a_wrong_word_is_marked_with_a_caret(self):
        # Under the faulty word: the prompt "Router>" is seven characters long.
        self.assertEqual(self.r1.type('show ip intrface brief'), ' ' * 15 + '^\n' + INVALID)
        self.assertEqual(self.r1.type('show'), '% Incomplete command.')
        self.r1.type('enable')
        self.assertEqual(self.r1.type('c'), '% Ambiguous command:  "c"')

    def test_a_privileged_command_is_refused_in_user_exec(self):
        self.assertEqual(self.r1.type('conf t'), ' ' * 7 + '^\n' + INVALID)

    def test_an_unknown_word_is_taken_for_a_host_name(self):
        unknown = '% Unknown command or computer name, or unable to find computer address'
        self.assertEqual(self.r1.type('pnig'),
                         'Translating "pnig"...domain server (255.255.255.255)\n' + unknown)
        self.r1.type('enable', 'configure terminal', 'no ip domain-lookup', 'end')
        self.assertEqual(self.r1.type('pnig'), unknown)

    def test_do_runs_an_exec_command_without_leaving_the_mode(self):
        self.r1.type('enable', 'configure terminal', 'interface g0/0')
        self.assertIn('GigabitEthernet0/0', self.r1.type('do show ip interface brief'))
        self.assertEqual(self.r1.prompt(), 'Router(config-if)#')
        # The caret counts `do ` and the prompt "Router(config-if)#".
        self.assertEqual(self.r1.type('do sh ip itn br'), ' ' * 27 + '^\n' + INVALID)

    # ---- ping and traceroute ----

    def test_ping_prints_a_mark_per_echo_then_the_success_rate(self):
        self.assertEqual(self.r1.type('ping 192.168.1.10'), '\n'.join([
            'Type escape sequence to abort.',
            'Sending 5, 100-byte ICMP Echos to 192.168.1.10, timeout is 2 seconds:',
            '.!!!!',  # the first echo is dropped while ARP resolves the PC
            'Success rate is 80 percent (4/5), round-trip min/avg/max = 0/0/0 ms',
        ]))
        self.assertIn('!!!!!\nSuccess rate is 100 percent (5/5)', self.r1.type('ping 192.168.1.10'))

    def test_ping_to_an_address_nobody_has(self):
        self.assertTrue(self.r1.type('ping 192.168.1.99').endswith(
            '.....\nSuccess rate is 0 percent (0/5)'))

    def test_ping_to_a_name(self):
        """With no name server, the question goes to everyone; nobody answers."""
        started = self.lab.clock.now
        self.assertEqual(self.r1.type('ping pc1'), '\n'.join([
            '',
            'Translating "pc1"...domain server (255.255.255.255)',
            '% Unrecognized host or address, or protocol not running.',
        ]))
        self.assertEqual(self.lab.clock.now - started, 9 * SECOND)  # three tries of 3 s

    def test_traceroute_prints_each_hop(self):
        self.assertEqual(self.r1.type('traceroute 192.168.2.10'), '\n'.join([
            'Type escape sequence to abort.',
            'Tracing the route to 192.168.2.10',
            'VRF info: (vrf in name/id, vrf out name/id)',
            '  1 192.168.2.10 *  0 msec 0 msec',  # the first probe is lost to ARP
        ]))

    # ---- tables ----

    def test_show_ip_route_on_a_router(self):
        self.r1.type('enable', 'configure terminal', 'ip route 0.0.0.0 0.0.0.0 192.168.2.254',
                     'ip route 10.0.0.0 255.0.0.0 GigabitEthernet0/0', 'end')
        text = self.r1.type('show ip route')
        self.assertTrue(text.startswith('Codes: L - local, C - connected, S - static'))
        self.assertEqual(text.split('\n\n', 1)[1], '\n'.join([
            'Gateway of last resort is 192.168.2.254 to network 0.0.0.0',
            '',
            'S*    0.0.0.0/0 [1/0] via 192.168.2.254',
            'S     10.0.0.0/8 is directly connected, GigabitEthernet0/0',
            '      192.168.1.0/24 is variably subnetted, 2 subnets, 2 masks',
            'C        192.168.1.0/24 is directly connected, GigabitEthernet0/0',
            'L        192.168.1.1/32 is directly connected, GigabitEthernet0/0',
            '      192.168.2.0/24 is variably subnetted, 2 subnets, 2 masks',
            'C        192.168.2.0/24 is directly connected, GigabitEthernet0/1',
            'L        192.168.2.1/32 is directly connected, GigabitEthernet0/1',
        ]))

    def test_show_ip_route_on_a_switch_names_its_gateway(self):
        self.sw1.type('enable', 'configure terminal', 'ip default-gateway 192.168.1.1', 'end')
        self.assertEqual(self.sw1.type('show ip route'), '\n'.join([
            'Default gateway is 192.168.1.1',
            '',
            'Host               Gateway           Last Use    Total Uses  Interface',
            'ICMP redirect cache is empty',
        ]))

    def test_show_arp_lists_own_and_learned_addresses(self):
        self.r1.type('ping 192.168.1.10')
        mac = self.lab.devices['PC1'].nic.mac.cisco()
        own = self.lab.devices['R1'].ports['GigabitEthernet0/0'].mac.cisco()
        rows = self.r1.type('show arp').splitlines()
        self.assertEqual(rows[0], 'Protocol  Address          Age (min)  Hardware Addr   Type   '
                                  'Interface')
        self.assertEqual(rows[1], f'Internet  192.168.1.1             -   {own}  ARPA   '
                                  'GigabitEthernet0/0')
        self.assertEqual(rows[2], f'Internet  192.168.1.10            0   {mac}  ARPA   '
                                  'GigabitEthernet0/0')

    def test_show_ip_interface_brief_on_a_switch_starts_with_vlan1(self):
        rows = self.sw1.type('show ip interface brief').splitlines()
        self.assertEqual(rows[1], 'Vlan1                  unassigned      YES unset  '
                                  'administratively down down')
        self.assertEqual(rows[2], 'FastEthernet0/1        unassigned      YES unset  up'
                                  '                    up')
        self.assertEqual(rows[3], 'FastEthernet0/2        unassigned      YES unset  down'
                                  '                  down')

    def test_show_vlan_brief_lists_access_ports_four_a_line(self):
        rows = self.sw1.type('show vlan brief').splitlines()
        self.assertEqual(rows[:3], [
            'VLAN Name                             Status    Ports',
            '---- -------------------------------- --------- -------------------------------',
            '1    default                          active    Fa0/1, Fa0/2, Fa0/3, Fa0/4',
        ])
        self.assertEqual(rows[8], ' ' * 48 + 'Gi0/1, Gi0/2')
        self.assertEqual(rows[9:], [
            '1002 fddi-default                     act/unsup',
            '1003 token-ring-default               act/unsup',
            '1004 fddinet-default                  act/unsup',
            '1005 trnet-default                    act/unsup',
        ])

    def test_show_mac_address_table_learns_who_talks(self):
        self.r1.type('ping 192.168.1.10')
        rows = self.sw1.type('show mac address-table dynamic').splitlines()
        pc_mac = self.lab.devices['PC1'].nic.mac.cisco()
        router_mac = self.lab.devices['R1'].ports['GigabitEthernet0/0'].mac.cisco()
        self.assertEqual(rows[:5], [
            '          Mac Address Table', '-' * 43, '',
            'Vlan    Mac Address       Type        Ports',
            '----    -----------       --------    -----',
        ])
        self.assertEqual(sorted(rows[5:7]), sorted([
            f'   1    {pc_mac}    DYNAMIC     Fa0/1',
            f'   1    {router_mac}    DYNAMIC     Gi0/1',
        ]))
        self.assertEqual(rows[7], 'Total Mac Addresses for this criterion: 2')
        everything = self.sw1.type('show mac address-table').splitlines()
        self.assertEqual(everything[5], ' All    0100.0ccc.cccc    STATIC      CPU')
        self.assertEqual(everything[-1], 'Total Mac Addresses for this criterion: 22')

    def test_show_clock_counts_from_the_boot(self):
        self.lab.run(3725.5)
        self.assertEqual(self.r1.type('show clock'), '*01:02:05.500 UTC Mon Mar 1 1993')

    def test_terminal_length_for_this_session(self):
        session = self.r1.session
        self.assertEqual(session.page_length, 24)
        self.assertEqual(self.r1.type('terminal length 0'), '')
        self.assertEqual(session.page_length, 0)
        self.assertEqual(self.r1.type('term len 40'), '')
        self.assertEqual(session.page_length, 40)
        self.assertEqual(self.r1.type('terminal length 513'),
                         ' ' * 23 + "^\n% Invalid input detected at '^' marker.")
        self.assertEqual(self.r1.type('terminal length'), '% Incomplete command.')
        self.assertEqual(session.help('terminal length '),
                         '  <0-512>  Number of lines on screen (0 for no pausing)')
        self.assertIn('ne simule pas « terminal width 100 »', self.r1.type('terminal width 100'))
        session.start()  # a new session after `exit`
        self.assertEqual(session.page_length, 24)
