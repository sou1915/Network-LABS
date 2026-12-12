"""The CSR1000V, an IOS XE 17.3 router: its own defaults and tables, and the modes of service
instances, bridge domains and nve interfaces, with the questions and the refusals."""

import unittest

from helpers import Console

from netlabs.lab import Lab

INVALID = "% Invalid input detected at '^' marker."


def lab_says(text: str) -> str:
    return f'Network LABS : {text} ; la réponse du vrai routeur n’est pas connue.'


class CsrDefaultsTest(unittest.TestCase):
    def setUp(self):
        self.lab = Lab()
        self.lab.add('cisco-csr1000v', 'R1')
        self.r1 = Console(self.lab, 'R1')
        self.r1.type('enable')

    def test_a_new_router_s_running_config(self):
        text = self.r1.system.running_config()
        port = (' no ip address\n shutdown\n negotiation auto\n no mop enabled\n'
                ' no mop sysid\n!\n')
        self.assertEqual(text[text.index('!\nversion'):], ''.join([
            '!\nversion 17.3\nservice timestamps debug datetime msec\n'
            'service timestamps log datetime msec\n!\nhostname Router\n!\n',
            *(f'interface GigabitEthernet{n}\n{port}' for n in range(1, 5)),
            'line con 0\n stopbits 1\nline vty 0 4\n login\n!\nend',
        ]))
        self.assertNotIn('no service password-encryption', text)

    def test_show_ip_interface_brief_pads_the_protocol_column(self):
        self.assertEqual(self.r1.type('show ip interface brief').splitlines()[:2], [
            'Interface              IP-Address      OK? Method Status                Protocol',
            'GigabitEthernet1       unassigned      YES unset  administratively down down    ',
        ])

    def test_show_ip_route_has_the_ios_xe_codes(self):
        lines = self.r1.type('show ip route').splitlines()
        self.assertEqual(lines[3], '       E1 - OSPF external type 1, E2 - OSPF external type 2,'
                                   ' m - OMP')
        self.assertEqual(lines[4], '       n - NAT, Ni - NAT inside, No - NAT outside, '
                                   'Nd - NAT DIA')
        self.assertEqual(lines[-1], 'Gateway of last resort is not set')

    def test_ports_have_no_slot(self):
        self.r1.type('configure terminal')
        self.assertEqual(self.r1.session.help('interface GigabitEthernet '),
                         '  <1-4>  GigabitEthernet interface number')
        self.r1.type('interface g4')
        self.assertEqual(self.r1.prompt(), 'Router(config-if)#')
        self.assertEqual(self.r1.type('interface range g1 - 3'), '')
        self.assertEqual(self.r1.prompt(), 'Router(config-if-range)#')
        self.assertEqual(self.r1.type('interface range g0/1'),
                         ' ' * len('Router(config)#interface range ') + '^\n' + INVALID)

    def test_the_line_console_takes_stopbits_1(self):
        self.r1.type('configure terminal', 'line console 0')
        self.assertEqual(self.r1.type('stopbits 1'), '')
        self.assertEqual(self.r1.session.help('stopbits '), '\n'.join([
            '  1  One stop bit',
            'Network LABS : le vrai routeur propose aussi d’autres choix ici ; '
            'ce labo ne les simule pas.',
        ]))

    def test_duplex_and_speed_are_not_simulated(self):
        self.r1.type('configure terminal', 'interface g1')
        self.assertEqual(self.r1.type('speed 100'),
                         'Network LABS : ce labo ne simule pas « speed 100 ».')


class XeModesTest(unittest.TestCase):
    def setUp(self):
        self.lab = Lab()
        self.lab.add('cisco-csr1000v', 'R1')
        self.r1 = Console(self.lab, 'R1')
        self.r1.type('enable', 'configure terminal')

    def test_each_mode_has_its_prompt_and_exit_goes_back_one_step(self):
        steps = [('interface g2', 'Router(config-if)#'),
                 ('service instance 1 ethernet', 'Router(config-if-srv)#'),
                 ('exit', 'Router(config-if)#'), ('exit', 'Router(config)#'),
                 ('bridge-domain 10', 'Router(config-bdomain)#'),
                 ('exit', 'Router(config)#'),
                 ('interface nve1', 'Router(config-if)#'),
                 ('member vni 6001', 'Router(config-if-nve-vni)#'),
                 ('exit', 'Router(config-if)#'), ('exit', 'Router(config)#')]
        for line, prompt in steps:
            self.assertEqual(self.r1.type(line), '', line)
            self.assertEqual(self.r1.prompt(), prompt, line)

    def test_a_command_of_the_mode_around_leaves_the_sub_mode(self):
        self.r1.type('interface g2', 'service instance 1 ethernet')
        self.assertEqual(self.r1.type('ip address 10.0.0.1 255.255.255.0'), '')
        self.assertEqual(self.r1.prompt(), 'Router(config-if)#')
        self.assertIn('10.0.0.1', self.r1.type('do show ip interface brief'))
        self.r1.type('service instance 1 ethernet')
        self.assertEqual(self.r1.type('bridge-domain 10'), '')
        self.assertEqual(self.r1.prompt(), 'Router(config-bdomain)#')
        self.r1.type('exit', 'interface nve1', 'member vni 6001')
        self.assertEqual(self.r1.type('source-interface Loopback0'), '')
        self.assertEqual(self.r1.prompt(), 'Router(config-if)#')

    def test_a_line_no_mode_takes_is_marked_where_it_went_furthest(self):
        self.r1.type('interface g2', 'service instance 1 ethernet')
        self.assertEqual(self.r1.type('encapsulation dot1q 5000'),
                         ' ' * len('Router(config-if-srv)#encapsulation dot1q ') + '^\n' +
                         INVALID)
        self.assertEqual(self.r1.prompt(), 'Router(config-if-srv)#')

    def test_questions_in_the_new_modes(self):
        self.r1.type('interface g2', 'service instance 1 ethernet')
        self.assertEqual(self.r1.session.help(''), '\n'.join([
            '  encapsulation  Configure ethernet frame match criteria',
            '  exit           Exit from ETHERNET EFP configuration mode',
            '  no             Negate a command or set its defaults',
            '  rewrite        Configure ethernet rewrite criteria',
        ]))
        self.r1.type('exit', 'exit', 'interface nve1', 'member vni 6001')
        self.assertEqual(self.r1.session.help(''), '\n'.join([
            '  exit                 Exit from VNI configuration mode',
            '  ingress-replication  Unicast ingress replication',
            '  no                   Negate a command or set its defaults',
        ]))

    def test_the_2911_has_none_of_these_modes(self):
        self.lab.add('cisco-2911', 'R2')
        r2 = Console(self.lab, 'R2')
        r2.type('enable', 'configure terminal')
        for line, at in (('bridge-domain 10', 0), ('interface nve1', len('interface '))):
            self.assertEqual(r2.type(line),
                             ' ' * (len('Router(config)#') + at) + '^\n' + INVALID)
        r2.type('interface g0/0')  # `service` is a global command: IOS goes further there
        self.assertEqual(r2.type('service instance 1 ethernet'),
                         ' ' * len('Router(config-if)#service ') + '^\n' + INVALID)


class XeRefusalsTest(unittest.TestCase):
    """What the lab will not do, said in its own voice: the real router's answer is unknown."""

    def setUp(self):
        self.lab = Lab()
        self.lab.add('cisco-csr1000v', 'R1')
        self.r1 = Console(self.lab, 'R1')
        self.r1.type('enable', 'configure terminal')

    def test_service_instances(self):
        self.r1.type('interface g2', 'service instance 1 ethernet')
        self.assertEqual(self.r1.type('rewrite ingress tag pop 1 symmetric'), lab_says(
            'ce labo ne prend « rewrite ingress tag pop 1 symmetric » qu’après '
            '« encapsulation dot1q »'))
        self.r1.type('encapsulation dot1q 10', 'rewrite ingress tag pop 1 symmetric')
        self.assertEqual(self.r1.type('encapsulation untagged'), lab_says(
            'ce labo ne change pas l’encapsulation tant que « rewrite ingress tag pop 1 '
            'symmetric » est là'))
        self.r1.type('exit', 'service instance 2 ethernet')
        self.assertEqual(self.r1.type('encapsulation dot1q 10'), lab_says(
            'la service instance 1 de ce port prend déjà ces trames'))

    def test_bridge_domains(self):
        self.r1.type('interface g2', 'service instance 1 ethernet', 'exit', 'exit',
                     'bridge-domain 10', 'member vni 6001',
                     'member GigabitEthernet2 service-instance 1')
        self.assertEqual(self.r1.type('member vni 6002'), lab_says(
            'ce labo ne met qu’un VNI par bridge-domain (6001 y est déjà)'))
        self.assertEqual(self.r1.type('member Loopback0 service-instance 1'), lab_says(
            'ce labo ne met dans un bridge-domain que les service instances d’un port'))
        self.r1.type('bridge-domain 20')
        self.assertEqual(self.r1.type('member vni 6001'), lab_says(
            'le VNI 6001 est déjà dans le bridge-domain 10'))
        self.assertEqual(self.r1.type('member GigabitEthernet2 service-instance 1'), lab_says(
            'la service instance 1 de GigabitEthernet2 est déjà dans le bridge-domain 10'))

    def test_nve_interfaces(self):
        self.r1.type('interface nve1', 'member vni 6001')
        for peer in ('224.0.0.1', '0.0.0.0', '255.255.255.255', '127.0.0.1'):
            self.assertEqual(self.r1.type(f'ingress-replication {peer}'),
                             lab_says(f'ce labo ne prend pas {peer} comme VTEP'))
        self.r1.type('exit', 'exit', 'interface nve2')
        self.assertEqual(self.r1.type('member vni 6001'),
                         lab_says('le VNI 6001 est déjà membre de nve1'))


class XeNoFormsTest(unittest.TestCase):
    def setUp(self):
        self.lab = Lab()
        self.lab.add('cisco-csr1000v', 'R1')
        self.r1 = Console(self.lab, 'R1')
        self.r1.type('enable', 'configure terminal',
                     'interface g2', 'service instance 1 ethernet', 'encapsulation dot1q 10',
                     'rewrite ingress tag pop 1 symmetric', 'exit', 'exit',
                     'bridge-domain 10', 'member vni 6001',
                     'member GigabitEthernet2 service-instance 1', 'exit',
                     'interface nve1', 'source-interface Loopback0', 'member vni 6001',
                     'ingress-replication 2.2.2.2', 'exit', 'exit')

    def config(self) -> str:
        return self.r1.system.running_config()

    def test_each_no_form_undoes_its_command(self):
        undo = [('interface nve1', 'member vni 6001', 'no ingress-replication 2.2.2.2'),
                ('interface nve1', 'no member vni 6001', 'no source-interface'),
                ('bridge-domain 10', 'no member vni 6001',
                 'no member GigabitEthernet2 service-instance 1'),
                ('interface g2', 'service instance 1 ethernet', 'no rewrite ingress tag',
                 'no encapsulation')]
        for lines in undo:
            self.r1.type(*lines, 'end', 'configure terminal')
        text = self.config()
        self.assertIn('bridge-domain 10 \n!\n', text)
        self.assertIn('interface nve1\n no ip address\n no mop enabled\n no mop sysid\n!',
                      text)
        self.assertIn(' service instance 1 ethernet\n !\n', text)

    def test_no_removes_whole_blocks(self):
        self.r1.type('interface g2', 'no service instance 1 ethernet', 'exit',
                     'no bridge-domain 10', 'no interface nve1')
        text = self.config()
        for gone in ('service instance', 'bridge-domain', 'nve1'):
            self.assertNotIn(gone, text)


class ShowNveTest(unittest.TestCase):
    def setUp(self):
        self.lab = Lab()
        self.lab.add('cisco-csr1000v', 'R1')
        self.r1 = Console(self.lab, 'R1')
        self.r1.type('enable', 'configure terminal', 'interface nve1', 'member vni 6001',
                     'end')

    def test_an_nve_without_source_is_down(self):
        self.assertEqual(self.r1.type('show nve interface nve1'), '\n'.join([
            'Interface: nve1, State: Admin Up, Oper Down, Encapsulation: Vxlan,',
            'BGP host reachability: Disable, VxLAN dport: 4789',
            'VNI number: L3CP 0 L2CP 0 L2DP 1',
        ]))
        self.assertIn('nve1       6001       N/A             Down       L2DP  N/A   CLI N/A',
                      self.r1.type('show nve vni'))
        self.assertIn('nve1                   unassigned      YES unset  down                  '
                      'down    ', self.r1.type('show ip interface brief'))

    def test_a_vni_up_without_bridge_domain(self):
        self.r1.type('configure terminal', 'interface loopback 0',
                     'ip address 1.1.1.1 255.255.255.255', 'interface nve1',
                     'source-interface Loopback0', 'end')
        self.assertIn('nve1       6001       N/A             BD Down/Re L2DP  N/A   CLI N/A',
                      self.r1.type('show nve vni'))
        self.r1.type('configure terminal', 'bridge-domain 10', 'member vni 6001', 'end')
        self.assertIn('nve1       6001       N/A             Up         L2DP  10    CLI N/A',
                      self.r1.type('show nve vni'))

    def test_a_source_without_address_is_unknown(self):
        self.r1.type('configure terminal', 'interface nve1', 'source-interface Loopback0',
                     'end')
        self.assertIn('source-interface: Loopback0 (primary: UNKNOWN vrf: 0)',
                      self.r1.type('show nve interface nve1'))

    def test_only_nve_interfaces_have_nve_details(self):
        self.assertEqual(self.r1.type('show nve interface nve2'), '')
        self.assertEqual(self.r1.type('show nve interface g1'),
                         ' ' * len('Router#show nve interface ') + '^\n' + INVALID)


if __name__ == '__main__':
    unittest.main()
