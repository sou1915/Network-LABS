"""The FortiOS console: the first login, config/edit/set/next/end, show, get, execute and
diagnose, written as the FortiOS 7.4.4 CLI Reference and Administration Guide show them."""

import re
import unittest

from helpers import cable, pc, ping, router_port

from netlabs.lab import Lab
from netlabs.vendors.fortios.system import FortiosSystem
from netlabs.vendors.fortios.text import lab_line

INTERFACES = ('config system interface', 'edit port1', 'set ip 203.0.113.2 255.255.255.0',
              'set allowaccess ping https ssh', 'set role wan', 'next', 'edit port2',
              'set ip 192.168.1.99/24', 'set allowaccess ping', 'end')
ROUTE = ('config router static', 'edit 1', 'set gateway 203.0.113.1', 'set device port1',
         'end')
POLICY = ('config firewall policy', 'edit 1', 'set name LAN-to-WAN', 'set srcintf port2',
          'set dstintf port1', 'set srcaddr all', 'set dstaddr all', 'set action accept',
          'set schedule always', 'set service ALL', 'set nat enable', 'end')


class Forti:
    """A FortiGate console, logged in, as the student uses it."""

    def __init__(self, lab: Lab, name: str) -> None:
        self.lab = lab
        self.system = FortiosSystem(lab.devices[name])
        self.session = self.system.session()
        self.session.start()
        self.type('admin', '', 'secret', 'secret')

    def type(self, *lines: str) -> str:
        """Type LINES; returns what the last one printed (a job run to its end)."""
        text = ''
        for line in lines:
            reply = self.session.execute(line)
            text = reply.text
            if reply.job is not None:
                assert self.lab.run_while(lambda: not reply.job.done), 'did not finish'
                text += ('\n' if text else '') + reply.job.take()
        return text

    def prompt(self) -> str:
        return self.session.prompt()


def wan(lab: Lab) -> None:
    """PC1 - FGT1 (port2 LAN, port1 WAN) - R1 - PC2."""
    pc(lab, 'PC1', '192.168.1.10/24', '192.168.1.99')
    lab.add('fortigate-vm', 'FGT1')
    r1 = lab.add('cisco-2911', 'R1')
    pc(lab, 'PC2', '10.2.2.10/24', '10.2.2.1')
    cable(lab, 'PC1', 'Ethernet', 'FGT1', 'port2')
    cable(lab, 'FGT1', 'port1', 'R1', 'GigabitEthernet0/0')
    cable(lab, 'R1', 'GigabitEthernet0/1', 'PC2', 'Ethernet')
    router_port(r1, 'GigabitEthernet0/0', '203.0.113.1/24')
    router_port(r1, 'GigabitEthernet0/1', '10.2.2.1/24')


class LoginTest(unittest.TestCase):
    def setUp(self) -> None:
        self.lab = Lab()
        self.lab.add('fortigate-vm', 'FGT1')
        self.system = FortiosSystem(self.lab.devices['FGT1'])
        self.session = self.system.session()
        self.session.start()

    def type(self, line: str) -> str:
        return self.session.execute(line).text

    def test_the_first_login_forces_a_new_password(self) -> None:
        self.assertEqual(self.session.prompt(), 'FortiGate-VM64-KVM login: ')
        self.type('admin')
        self.assertEqual(self.session.prompt(), 'Password: ')
        self.assertTrue(self.session.hidden)
        self.assertEqual(self.type(''), 'You are forced to change your password, please '
                                        'input a new password.')
        self.assertEqual(self.session.prompt(), 'New Password:')
        self.type('secret')
        self.assertEqual(self.session.prompt(), 'Confirm Password:')
        self.assertEqual(self.type('secret'), 'Welcome !')
        self.assertEqual(self.session.prompt(), 'FortiGate-VM64-KVM # ')

    def test_a_mismatch_asks_again(self) -> None:
        for line in ('admin', '', 'secret', 'other'):
            self.type(line)
        self.assertEqual(self.session.prompt(), 'New Password:')

    def test_a_wrong_password(self) -> None:
        for line in ('admin', '', 'secret', 'secret', 'exit', 'admin'):
            self.type(line)
        self.assertEqual(self.type('nope'), 'Login incorrect')
        self.assertEqual(self.session.prompt(), 'FortiGate-VM64-KVM login: ')
        self.type('admin')
        self.type('secret')
        self.assertEqual(self.session.prompt(), 'FortiGate-VM64-KVM # ')


class ConfigTest(unittest.TestCase):
    def setUp(self) -> None:
        self.lab = Lab()
        wan(self.lab)
        self.fgt = Forti(self.lab, 'FGT1')
        self.device = self.lab.devices['FGT1']

    def test_prompts_follow_config_and_edit(self) -> None:
        self.fgt.type('config system interface')
        self.assertEqual(self.fgt.prompt(), 'FortiGate-VM64-KVM (interface) # ')
        self.fgt.type('edit port1')
        self.assertEqual(self.fgt.prompt(), 'FortiGate-VM64-KVM (port1) # ')
        self.fgt.type('next')
        self.assertEqual(self.fgt.prompt(), 'FortiGate-VM64-KVM (interface) # ')
        self.fgt.type('end')
        self.assertEqual(self.fgt.prompt(), 'FortiGate-VM64-KVM # ')
        self.fgt.type('config system global')
        self.assertEqual(self.fgt.prompt(), 'FortiGate-VM64-KVM (global) # ')

    def test_interfaces_are_written_as_show_writes_them(self) -> None:
        self.fgt.type(*INTERFACES)
        self.assertEqual(self.fgt.type('show system interface port1'), '\n'.join((
            'config system interface',
            '    edit "port1"',
            '        set vdom "root"',
            '        set ip 203.0.113.2 255.255.255.0',
            '        set allowaccess ping https ssh',
            '        set type physical',
            '        set role wan',
            '        set snmp-index 1',
            '    next',
            'end')))
        self.assertEqual(str(self.device.interface('port2').address), '192.168.1.99/24')
        full = self.fgt.type('show full-configuration system interface port2')
        self.assertIn('        set mode static\n', full)
        self.assertIn('        set mtu 1500\n', full)

    def test_a_new_entry_and_its_message(self) -> None:
        self.fgt.type('config firewall address')
        self.assertEqual(self.fgt.type('edit LAN'), "new entry 'LAN' added")
        self.fgt.type('set subnet 192.168.1.0/24', 'end')
        self.assertIn('set subnet 192.168.1.0 255.255.255.0',
                      self.fgt.type('show firewall address LAN'))

    def test_next_refuses_a_policy_without_its_required_fields(self) -> None:
        self.fgt.type('config firewall policy', 'edit 1', 'set srcintf port2',
                      'set dstintf port1')
        self.assertEqual(self.fgt.type('next'), "Attribute 'srcaddr' MUST be set.\n"
                                                'Command fail. Return code -56')
        self.assertEqual(self.fgt.prompt(), 'FortiGate-VM64-KVM (1) # ')

    def test_errors(self) -> None:
        self.assertEqual(self.fgt.type('test'), "Command parse error before 'test'\n"
                                                'Command fail. Return code -61')
        self.fgt.type('config firewall address', 'edit LAN')
        self.assertEqual(self.fgt.type('set subnet 300.1.1.1/24'),
                         "value parse error before '300.1.1.1/24'\n"
                         'Command fail. Return code -651')
        self.fgt.type('end', 'config firewall policy', 'edit 1')
        self.assertIn("value parse error before 'NOPE'", self.fgt.type('set srcaddr NOPE'))

    def test_a_real_path_the_lab_does_not_simulate(self) -> None:
        self.assertEqual(self.fgt.type('config fire vip'),
                         'Network LABS : « config firewall vip » existe sur un vrai FortiGate, '
                         'mais ce labo ne la simule pas.')
        self.assertTrue(self.fgt.type('show system admin').startswith('Network LABS'))
        self.assertTrue(self.fgt.type('config bogus').startswith('Command parse error'))
        self.assertEqual(self.fgt.prompt(), 'FortiGate-VM64-KVM # ')

    def test_abort_drops_the_changes(self) -> None:
        self.fgt.type('config system interface', 'edit port3', 'set ip 10.9.9.1/24', 'abort')
        self.assertIsNone(self.device.interface('port3').address)

    def test_append_and_unselect(self) -> None:
        self.fgt.type('config firewall policy', 'edit 1', 'set service PING DNS',
                      'append service HTTPS', 'unselect service DNS')
        self.assertIn('set service "PING" "HTTPS"', self.fgt.type('show'))

    def test_edit_0_takes_the_next_number(self) -> None:
        self.fgt.type(*POLICY)
        self.fgt.type('config firewall policy', 'edit 0', 'set srcintf port2',
                      'set dstintf port1', 'set srcaddr all', 'set dstaddr all',
                      'set schedule always', 'set service ALL', 'end')
        self.assertIn('    edit 2\n', self.fgt.type('show firewall policy'))

    def test_an_address_in_use_is_not_deleted(self) -> None:
        self.fgt.type('config firewall address', 'edit LAN', 'set subnet 192.168.1.0/24',
                      'end', 'config firewall policy', 'edit 1', 'set srcaddr LAN')
        self.fgt.type('set srcintf port2', 'set dstintf port1', 'set dstaddr all',
                      'set schedule always', 'set service ALL', 'end')
        self.fgt.type('config firewall address')
        self.assertTrue(self.fgt.type('delete LAN').startswith('Network LABS'))

    def test_the_hostname_changes_the_prompt(self) -> None:
        self.fgt.type('config system global', 'set hostname FGT-LAB', 'end')
        self.assertEqual(self.fgt.prompt(), 'FGT-LAB # ')
        self.assertEqual(self.fgt.type('get system status | grep Hostname'),
                         'Hostname: FGT-LAB')

    def test_abbreviations(self) -> None:
        self.assertIn('Operation Mode: NAT', self.fgt.type('g sy stat'))

    def test_grep(self) -> None:
        self.fgt.type(*INTERFACES)
        self.assertEqual(self.fgt.type('show system interface | grep -i "SET IP"'),
                         '        set ip 203.0.113.2 255.255.255.0\n'
                         '        set ip 192.168.1.99 255.255.255.0')

    def test_the_configuration_boots_again(self) -> None:
        self.fgt.type(*INTERFACES, *ROUTE, *POLICY)
        lines = self.fgt.system.config_lines()
        other = Lab()
        wan(other)
        system = FortiosSystem(other.devices['FGT1'])
        self.assertEqual(system.boot(lines), [])
        self.assertEqual(system.config_lines(), lines)
        self.assertEqual(len(other.devices['FGT1'].firewall.objects.policies), 1)


class StatusTest(unittest.TestCase):
    def setUp(self) -> None:
        self.lab = Lab()
        wan(self.lab)
        self.fgt = Forti(self.lab, 'FGT1')
        self.fgt.type(*INTERFACES, *ROUTE)

    def test_system_status(self) -> None:
        text = self.fgt.type('get system status')
        self.assertTrue(text.startswith('Version: FortiGate-VM64-KVM v7.4.4,build2662,'))
        self.assertIn('\nCurrent virtual domain: root\n', text)
        self.assertIn('\nBranch point: 2662\n', text)

    def test_the_routing_table(self) -> None:
        text = self.fgt.type('get router info routing-table all')
        self.assertTrue(text.startswith('Codes: K - kernel, C - connected, S - static'))
        self.assertIn('\nRouting table for VRF=0\n', text)
        self.assertIn('\nS*      0.0.0.0/0 [10/0] via 203.0.113.1, port1\n', text)
        self.assertIn('\nC       192.168.1.0/24 is directly connected, port2', text)

    def test_ping(self) -> None:
        text = self.fgt.type('execute ping 203.0.113.1')
        lines = text.splitlines()
        self.assertEqual(lines[0], 'PING 203.0.113.1 (203.0.113.1): 56 data bytes')
        self.assertRegex(lines[-3], r'^--- 203\.0\.113\.1 ping statistics ---$')
        self.assertRegex(lines[-2], r'^5 packets transmitted, \d packets received, '
                                    r'\d+% packet loss$')
        self.assertRegex(lines[-1], r'^round-trip min/avg/max = [\d.]+/[\d.]+/[\d.]+ ms$')
        self.assertRegex(text, r'64 bytes from 203\.0\.113\.1: icmp_seq=\d ttl=255 time=')

    def test_a_name_dns_cannot_carry(self) -> None:
        for name in ('شو.com', 'x' * 64 + '.com'):
            for command in ('ping', 'traceroute'):
                self.assertEqual(self.fgt.type(f'execute {command} {name}'),
                                 lab_line('dns-name', name=name))

    def test_a_number_is_made_of_0_to_9(self) -> None:
        self.fgt.type('config firewall policy')
        for word in ('²', '٣'):
            self.fgt.type(f'edit {word}')
            self.assertNotIn('edit', self.fgt.prompt())
            self.assertTrue(self.fgt.prompt().endswith('(policy) # '), self.fgt.prompt())

    def test_ping_options(self) -> None:
        self.fgt.type('execute ping-options repeat-count 2')
        text = self.fgt.type('execute ping 203.0.113.1')
        self.assertIn('2 packets transmitted', text)

    def test_arp(self) -> None:
        self.fgt.type('execute ping 203.0.113.1')
        text = self.fgt.type('get system arp')
        self.assertTrue(text.startswith('Address           Age(min)   Hardware Addr'))
        self.assertIn('203.0.113.1 ', text)

    def test_traceroute(self) -> None:
        self.fgt.type(*POLICY)
        text = self.fgt.type('execute traceroute 10.2.2.10')
        self.assertTrue(text.startswith('traceroute to 10.2.2.10 (10.2.2.10), 32 hops max, '
                                        '84 byte packets'))
        self.assertRegex(text, r'\n 1  203\.0\.113\.1  ')


class DiagnoseTest(unittest.TestCase):
    def setUp(self) -> None:
        self.lab = Lab()
        wan(self.lab)
        self.fgt = Forti(self.lab, 'FGT1')
        self.fgt.type(*INTERFACES, *ROUTE)

    def test_debug_flow_shows_the_implicit_deny(self) -> None:
        self.fgt.type('diagnose debug flow filter addr 10.2.2.10',
                      'diagnose debug flow trace start 10', 'diagnose debug enable')
        ping(self.lab, self.lab.devices['PC1'], '10.2.2.10', count=1)
        log = self.fgt.session.take_log()
        self.assertRegex(log[0], r'^id=20085 trace_id=1 msg="vd-root:0 received a packet'
                                 r'\(proto=1, 192\.168\.1\.10:\d+->10\.2\.2\.10:2048\) '
                                 r'from port2\. type=8, code=0, id=\d+, seq=\d+\."$')
        self.assertIn('msg="Check policy between port2 -> port1"', log[3])
        self.assertIn('msg="Denied by forward policy check (policy 0)"', log[-1])

    def test_debug_flow_shows_snat_and_the_session(self) -> None:
        self.fgt.type(*POLICY, 'diagnose debug flow trace start 4', 'diagnose debug enable')
        ping(self.lab, self.lab.devices['PC1'], '10.2.2.10', count=3)
        log = '\n'.join(self.fgt.session.take_log())
        self.assertIn('msg="Allowed by Policy-1: SNAT"', log)
        self.assertIn('msg="find SNAT: IP-203.0.113.2, port-', log)
        self.assertRegex(log, r'Find an existing session, id-[0-9a-f]{8}, reply direction')
        self.assertEqual(len(set(re.findall(r'trace_id=(\d+)', log))), 4)

    def test_the_session_list(self) -> None:
        self.fgt.type(*POLICY)
        ping(self.lab, self.lab.devices['PC1'], '10.2.2.10', count=2)
        text = self.fgt.type('diagnose sys session list')
        self.assertIn('session info: proto=1 ', text)
        self.assertIn('hook=post dir=org act=snat 192.168.1.10:', text)
        self.assertIn('policy_id=1', text)
        self.assertTrue(text.endswith('total session 1'))
        self.fgt.type('diagnose sys session clear')
        self.assertEqual(self.fgt.type('diagnose sys session list'), 'total session 0')

    def test_the_sniffer(self) -> None:
        reply = self.fgt.session.execute('diagnose sniffer packet port1 "icmp" 4 2')
        ping(self.lab, self.fgt.system.device, '203.0.113.1', count=1)
        self.lab.run_while(lambda: not reply.job.done)
        text = reply.text + reply.job.take()
        lines = text.strip().splitlines()
        self.assertEqual(lines[:2], ['interfaces=[port1]', 'filters=[icmp]'])
        self.assertRegex(lines[2], r'^\d+\.\d{6} port1 out 203\.0\.113\.2 -> 203\.0\.113\.1: '
                                   r'icmp: echo request$')
        self.assertRegex(lines[3], r' port1 in 203\.0\.113\.1 -> 203\.0\.113\.2: icmp: echo '
                                   r'reply$')


if __name__ == '__main__':
    unittest.main()
