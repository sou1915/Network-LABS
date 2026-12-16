"""IOS commands the lab does not simulate: `?` lists them, and typed, the lab says so in
French instead of a false « % Invalid input ». And the output filters it does simulate."""

import unittest

from helpers import Console, two_lans

from netlabs.cli.grammar import MORE, build
from netlabs.cli.parser import CliError, complete, completions, help_rows, parse
from netlabs.lab import Lab

LAB = 'Network LABS : '
MORE_CHOICES = LAB + 'le vrai routeur propose aussi d’autres choix ici ; ce labo ne les simule pas.'
UNKNOWN = LAB + 'ce labo ne connaît pas la suite de cette commande.'

TREE = '''
router               Enable a routing process
  ospf               Open Shortest Path First (OSPF)
    ...                                                              -> lab
  rip                Routing Information Protocol (RIP)              -> lab
show
  route              IP routing table                                -> route
    ...                                                              -> lab
'''


def _body(console: Console) -> str:
    """The running-config after its header (which has the time of the last change)."""
    text = console.system.running_config()
    return text[text.index('\nversion '):]


class MoreTokenTest(unittest.TestCase):
    """`...` in a tree: the words a real device takes there, read but not checked."""

    def setUp(self):
        self.tree = build(TREE)

    def test_it_takes_the_rest_of_the_line(self):
        parsed = parse(self.tree, 'ro os 1 area  0')
        self.assertEqual(parsed.node.token, MORE)
        self.assertEqual(parsed.node.action, 'lab')
        self.assertEqual(parsed.words, ['router', 'ospf', '1 area 0'])
        self.assertEqual(parsed.values, ['1 area  0'])

    def test_keywords_come_first_and_the_command_can_stop_before(self):
        self.assertEqual(parse(self.tree, 'show route').node.action, 'route')
        self.assertEqual(parse(self.tree, 'show route static').node.action, 'lab')
        with self.assertRaises(CliError) as caught:
            parse(self.tree, 'router ospf')
        self.assertEqual(caught.exception.kind, 'incomplete')

    def test_help_says_where_the_list_is_not_complete(self):
        self.assertEqual(help_rows(self.tree, 'show route '), [('<cr>', ''), (MORE, '')])
        self.assertEqual(help_rows(self.tree, 'router ospf '), [(MORE, '')])
        self.assertEqual(help_rows(self.tree, 'router ospf 1 '), [(MORE, '')])
        self.assertEqual(completions(self.tree, 'router ospf 1 a'), [MORE])
        self.assertEqual(completions(self.tree, 'router o'), ['ospf'])

    def test_tab_completes_only_what_the_lab_knows(self):
        self.assertEqual(complete(self.tree, 'router o'), 'router ospf ')
        self.assertEqual(complete(self.tree, 'router ospf 1 a'), 'router ospf 1 a')


class NotSimulatedTest(unittest.TestCase):
    def setUp(self):
        self.lab = Lab()
        two_lans(self.lab)
        self.r1 = Console(self.lab, 'R1')
        self.sw1 = Console(self.lab, 'SW1')

    def test_a_real_command_is_named_in_full(self):
        said = LAB + '« show version » existe sur un vrai routeur, mais ce labo ne la simule pas.'
        self.assertEqual(self.r1.type('show version'), said)
        self.assertEqual(self.r1.type('sh ver'), said)
        self.assertTrue(self.r1.session.execute('show version').failed)
        self.assertEqual(self.sw1.type('show spanning-tree'), LAB + '« show spanning-tree » '
                         'existe sur un vrai switch, mais ce labo ne la simule pas.')

    def test_what_follows_is_not_checked(self):
        self.assertEqual(self.r1.type('sh ip ro static'),
                         LAB + 'ce labo ne simule pas « show ip route static ».')
        self.r1.type('enable')
        self.assertEqual(self.r1.type('show run | section interface'),
                         LAB + 'ce labo ne simule pas « show running-config | section interface ».')
        self.r1.type('configure terminal')
        self.assertEqual(self.r1.type('router eigrp 10'),
                         LAB + 'ce labo ne simule pas « router eigrp 10 ».')
        self.assertEqual(self.r1.type('router eigrp'), '% Incomplete command.')

    def test_the_simulated_commands_still_run(self):
        self.assertTrue(self.r1.type('show ip route').startswith('Codes: '))
        self.assertIn('GigabitEthernet0/0', self.r1.type('show ip interface brief'))
        self.r1.type('enable')
        self.r1.type('copy run start')
        self.assertEqual(self.r1.prompt(), 'Destination filename [startup-config]? ')

    def test_nothing_changes(self):
        self.r1.type('enable')
        before = self.r1.system.running_config()
        self.r1.type('configure terminal', 'router eigrp 10', 'ntp server 10.0.0.1', 'end')
        self.assertEqual(self.r1.system.running_config(), before)  # not even its time stamp
        self.r1.type('configure terminal', 'interface g0/0')
        body = _body(self.r1)
        self.r1.type('ip helper-address 192.168.2.1', 'no ip helper-address', 'end')
        self.assertEqual(_body(self.r1), body)

    def test_a_global_command_leaves_the_interface_mode(self):
        self.r1.type('enable', 'configure terminal', 'interface g0/0')
        self.assertIn('ne simule pas', self.r1.type('ip helper-address 192.168.2.1'))
        self.assertEqual(self.r1.prompt(), 'Router(config-if)#')
        self.r1.type('router eigrp 10')
        self.assertEqual(self.r1.prompt(), 'Router(config)#')

    def test_question_mark_lists_them_and_says_what_is_missing(self):
        ask = self.r1.session.help
        self.assertIn('  version       System hardware and software status', ask('show '))
        self.assertEqual(ask('show version '), '  |     Output modifiers\n  <cr>')
        self.assertEqual(ask('show interfaces '),
                         '  |     Output modifiers\n  <cr>\n' + MORE_CHOICES)
        self.assertEqual(ask('show ip interface b'), 'brief  \n' + MORE_CHOICES)
        self.r1.type('enable', 'configure terminal')
        self.assertEqual(ask('router eigrp '), UNKNOWN)
        self.assertEqual(ask('router eigrp 10 a'), UNKNOWN)
        self.assertEqual(self.r1.session.complete('router e'), 'router eigrp ')

    def test_privileged_ones_are_refused_in_user_exec(self):
        invalid = "% Invalid input detected at '^' marker."
        self.assertEqual(self.r1.type('debug ip packet'), ' ' * 7 + '^\n' + invalid)
        self.r1.type('enable')
        self.assertIn('ne simule pas', self.r1.type('debug ip packet'))


class OutputFilterTest(unittest.TestCase):
    """`| include`, `| exclude`, `| begin` and `| count` after a show command."""

    def setUp(self):
        self.lab = Lab()
        two_lans(self.lab)
        self.r1 = Console(self.lab, 'R1')
        self.r1.type('enable')

    def test_include_and_exclude_keep_the_lines_the_pattern_finds(self):
        self.assertEqual(self.r1.type('show run | include hostname'), 'hostname Router')
        self.assertEqual(self.r1.type('sh run | i ^interface'), '\n'.join([
            'interface GigabitEthernet0/0',
            'interface GigabitEthernet0/1',
            'interface GigabitEthernet0/2',
        ]))
        lines = self.r1.type('show ip interface brief | exclude unassigned').split('\n')
        self.assertEqual([line.split()[0] for line in lines],
                         ['Interface', 'GigabitEthernet0/0', 'GigabitEthernet0/1'])
        self.assertEqual(self.r1.type('show run | include no-such-line'), '')

    def test_begin_starts_at_the_first_line_found(self):
        self.assertEqual(self.r1.type('show running-config | begin line con'),
                         'line con 0\nline vty 0 4\n login\n!\nend')

    def test_count_tells_how_many_lines_the_pattern_finds(self):
        self.assertEqual(self.r1.type('show run | count ^interface'),
                         'Number of lines which match regexp = 3')
        self.assertEqual(self.r1.type('show ip int brief | count up'),
                         'Number of lines which match regexp = 2')
        self.assertEqual(self.r1.type('show ip route | count no-such-line'),
                         'Number of lines which match regexp = 0')

    def test_in_a_configuration_mode_with_do(self):
        self.r1.type('configure terminal', 'interface g0/0')
        self.assertEqual(self.r1.type('do show run | include ip address 192'),
                         ' ip address 192.168.1.1 255.255.255.0\n'
                         ' ip address 192.168.2.1 255.255.255.0')
        self.assertEqual(self.r1.prompt(), 'Router(config-if)#')

    def test_what_the_lab_does_not_read(self):
        self.assertEqual(self.r1.type('show run | include ('),
                         LAB + 'ce labo ne comprend pas l’expression régulière « ( ».')
        self.assertIn('ne la simule pas', self.r1.type('show version | include uptime'))
        self.assertEqual(self.r1.session.help('show run | '), '\n'.join([
            '  begin    Begin with the line that matches',
            '  count    Count number of lines which match regexp',
            '  exclude  Exclude lines that match',
            '  include  Include lines that match',
            MORE_CHOICES,
        ]))
        self.assertEqual(self.r1.session.help('show run | include '), '  LINE  Regular Expression')
        self.assertEqual(self.r1.type('show run | include'), '% Incomplete command.')


if __name__ == '__main__':
    unittest.main()
