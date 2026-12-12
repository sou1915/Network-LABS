"""IOS `interface range`: one interface mode for several ports."""

import unittest

from helpers import Console, two_lans

from netlabs.lab import Lab

INVALID = "% Invalid input detected at '^' marker."
CONFIG = len('Switch(config)#')


class InterfaceRangeTest(unittest.TestCase):
    def setUp(self):
        self.lab = Lab()
        two_lans(self.lab)
        self.sw1 = Console(self.lab, 'SW1')
        self.sw1.type('enable', 'configure terminal')

    def ports(self, text):
        self.sw1.type('interface range ' + text)
        ports = self.sw1.session.target
        self.sw1.type('exit')
        return ports

    def test_a_range_has_its_own_mode(self):
        self.sw1.type('interface range fa0/1 - 4')
        self.assertEqual(self.sw1.prompt(), 'Switch(config-if-range)#')
        self.sw1.type('exit')
        self.assertEqual(self.sw1.prompt(), 'Switch(config)#')

    def test_ranges_as_students_type_them(self):
        self.assertEqual(self.ports('fa0/1 - 2 , fa0/10 - 11'), (
            'FastEthernet0/1', 'FastEthernet0/2', 'FastEthernet0/10', 'FastEthernet0/11'))
        self.assertEqual(len(self.ports('f0/1-24')), 24)
        self.assertEqual(self.ports('fa 0/1 - 2'), ('FastEthernet0/1', 'FastEthernet0/2'))
        self.assertEqual(self.ports('g0/1 - 2,fa0/3'), (
            'GigabitEthernet0/1', 'GigabitEthernet0/2', 'FastEthernet0/3'))

    def test_each_command_is_run_on_every_port(self):
        self.assertEqual(self.sw1.type('interface range fa0/1 - 4', 'description etudiants',
                                       'switchport mode access', 'switchport access vlan 20'),
                         '% Access VLAN does not exist. Creating vlan 20')  # said once
        self.sw1.type('shutdown')
        self.assertEqual(len(self.sw1.log()), 4)  # %LINK-5-CHANGED, port by port
        config = self.sw1.system.running_config()
        for number in range(1, 5):
            self.assertIn(f'interface FastEthernet0/{number}\n description etudiants\n'
                          ' switchport access vlan 20\n switchport mode access\n shutdown\n',
                          config)
        self.assertNotIn('etudiants', config.split('interface FastEthernet0/5')[1])
        self.assertIn('Fa0/1, Fa0/2, Fa0/3, Fa0/4', self.sw1.type('do show vlan brief'))

    def test_a_wrong_range_is_marked(self):
        start = CONFIG + len('interface range ')
        self.assertEqual(self.sw1.type('interface range fa0/30 - 31'),
                         ' ' * start + '^\n' + INVALID)
        self.assertEqual(self.sw1.type('interface range fa0/20 - 30'),
                         ' ' * (start + len('fa0/20 - ')) + '^\n' + INVALID)
        self.assertEqual(self.sw1.type('interface range fa0/5 - 3'),
                         ' ' * (start + len('fa0/5 - ')) + '^\n' + INVALID)
        self.assertEqual(self.sw1.type('interface range fa0/1 -'), '% Incomplete command.')
        self.assertEqual(self.sw1.type('interface range'), '% Incomplete command.')
        self.assertEqual(self.sw1.prompt(), 'Switch(config)#')

    def test_errors_point_under_the_range_prompt(self):
        self.sw1.type('interface range fa0/1 - 2')
        self.assertEqual(self.sw1.type('speed 1000'),
                         ' ' * len('Switch(config-if-range)#speed ') + '^\n' + INVALID)

    def test_vlan_interfaces_are_not_simulated(self):
        self.assertEqual(self.sw1.type('interface range vlan 10 - 20'), 'Network LABS : '
                         'ce labo ne simule pas « interface range vlan 10 - 20 ».')

    def test_question_mark_lists_the_port_types(self):
        self.assertEqual(self.sw1.session.help('interface range '), '\n'.join([
            '  FastEthernet     FastEthernet IEEE 802.3',
            '  GigabitEthernet  GigabitEthernet IEEE 802.3z',
            '  Vlan             Catalyst Vlans',
            'Network LABS : le vrai switch propose aussi d’autres choix ici ; '
            'ce labo ne les simule pas.',
        ]))

    def test_on_a_router_each_port_checks_its_address(self):
        r1 = Console(self.lab, 'R1')
        r1.type('enable', 'configure terminal', 'interface range g0/1 - 2')
        self.assertEqual(r1.prompt(), 'Router(config-if-range)#')
        self.assertEqual(r1.type('ip address 10.0.0.1 255.255.255.0'),
                         '% 10.0.0.0 overlaps with GigabitEthernet0/1')


if __name__ == '__main__':
    unittest.main()
