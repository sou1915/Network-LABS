"""IOS configuration: what each command changes, what IOS refuses, and the running-config
that reads back to the same device."""

import unittest

from helpers import Console, cable, pc, ping

from netlabs.cli.grammar import Node
from netlabs.lab import Lab
from netlabs.vendors.ios.handlers import HANDLERS
from netlabs.vendors.ios.trees import trees

INVALID = "% Invalid input detected at '^' marker."


def _actions(node: Node, seen: set[int] | None = None):
    """Every action under NODE. Trees built in code share nodes (cli/grammar.py): each node
    is seen once, or an extended access list alone would take millions of paths."""
    seen = set() if seen is None else seen
    if id(node) in seen:
        return
    seen.add(id(node))
    if node.action is not None:
        yield node.action
    for child in node.children:
        yield from _actions(child, seen)


def _body(console: Console) -> str:
    """The running-config without its header and its time stamps."""
    text = console.system.running_config()
    return text[text.index('\nversion '):]


def _shown(console: Console) -> str:
    """What `show running-config` prints after its header: the text to paste back."""
    return console.system.running_config().split('\n', 3)[3]


class TreeTest(unittest.TestCase):
    def test_every_command_has_its_handler(self):
        for kind, xe in (('router', False), ('router', True), ('switch', False)):
            for mode, tree in trees(kind, xe).items():
                for action in _actions(tree):
                    self.assertIn(action, HANDLERS, f'{kind} {mode}')


class RouterConfigTest(unittest.TestCase):
    def setUp(self):
        self.lab = Lab()
        self.lab.add('cisco-2911', 'R1')
        self.r1 = Console(self.lab, 'R1')
        self.r1.type('enable', 'configure terminal')

    def test_addresses_ios_refuses(self):
        self.r1.type('interface g0/0')
        self.assertEqual(self.r1.type('ip address 10.0.0.0 255.0.0.0'),
                         'Bad mask /8 for address 10.0.0.0')
        self.assertEqual(self.r1.type('ip address 10.0.0.1 255.0.255.0'),
                         'Bad mask 0xFF00FF00 for address 10.0.0.1')
        self.assertEqual(self.r1.type('ip address 224.0.0.1 255.0.0.0'),
                         'Not a valid host address - 224.0.0.1')
        self.r1.type('ip address 10.0.0.1 255.0.0.0', 'interface g0/1')
        self.assertEqual(self.r1.type('ip address 10.1.0.1 255.255.0.0'),
                         '% 10.1.0.0 overlaps with GigabitEthernet0/0')

    def test_static_routes_ios_refuses(self):
        self.r1.type('interface g0/0', 'ip address 10.0.0.1 255.255.255.0', 'exit')
        self.assertEqual(self.r1.type('ip route 192.168.5.1 255.255.255.0 10.0.0.2'),
                         '%Inconsistent address and mask')
        self.assertEqual(self.r1.type('ip route 192.168.5.0 255.255.255.0 10.0.0.1'),
                         "%Invalid next hop address (it's this router)")
        self.assertEqual(self.r1.type('no ip route 192.168.5.0 255.255.255.0'),
                         '%No matching route to delete')

    def test_a_subinterface_needs_its_vlan_before_an_address(self):
        self.r1.type('interface g0/0.10')
        self.assertEqual(self.r1.prompt(), 'Router(config-subif)#')
        self.assertTrue(self.r1.type('ip address 10.0.10.1 255.255.255.0').startswith(
            '% Configuring IP routing on a LAN subinterface is only allowed if'))
        self.r1.type('encapsulation dot1Q 10', 'ip address 10.0.10.1 255.255.255.0',
                     'interface g0/0.20')
        self.assertEqual(self.r1.type('encapsulation dot1Q 10'), '\n'.join([
            '%Configuration of multiple subinterfaces of the same main interface with the same '
            'VID (10) is not permitted.',
            'This VID is already configured on GigabitEthernet0/0.10.',
        ]))

    def test_illegal_host_names_and_speeds(self):
        self.assertEqual(self.r1.type('hostname R_1'),
                         '% Hostname contains one or more illegal characters.')
        self.r1.type('interface g0/0')
        self.assertEqual(self.r1.type('speed 100'), '')

    def test_a_banner_can_span_lines(self):
        self.assertEqual(self.r1.type('banner motd #'),
                         "Enter TEXT message.  End with the character '#'.")
        self.r1.type('Authorized access only', '', 'Bye#')
        self.assertEqual(self.r1.system.settings.banner_motd, '\nAuthorized access only\n\nBye')
        self.assertIn('\nbanner motd ^C\nAuthorized access only\n\nBye^C\n', _body(self.r1))

    def test_more_vty_lines_are_written_apart(self):
        self.r1.type('line vty 0 15', 'password cisco', 'exit', 'line vty 3', 'no login', 'end')
        self.assertIn('\n'.join([
            'line vty 0 2', ' password cisco', ' login',
            'line vty 3', ' password cisco',
            'line vty 4', ' password cisco', ' login',
            'line vty 5 15', ' password cisco', ' login',
        ]), _body(self.r1))

    def test_the_running_config_reads_back_to_the_same_router(self):
        self.r1.type(
            'hostname Edge', 'enable secret cisco', 'no ip domain-lookup',
            'interface g0/0', 'description To LAN', 'ip address 192.168.1.1 255.255.255.0',
            'no shutdown', 'interface g0/1', 'no shutdown',
            'interface g0/1.10', 'encapsulation dot1Q 10', 'ip address 10.0.10.1 255.255.255.0',
            'interface g0/1.99', 'encapsulation dot1Q 99 native', 'shutdown', 'exit',
            'ip route 0.0.0.0 0.0.0.0 192.168.1.254',
            'ip route 172.16.0.0 255.255.0.0 GigabitEthernet0/1.10 10.0.10.2 5',
            'banner motd #Hello#', 'line console 0', 'exec-timeout 0 0', 'logging synchronous',
            'line vty 0 4', 'password cisco', 'transport input ssh', 'end')
        text = _shown(self.r1)
        other = Lab()
        other.add('cisco-2911', 'R1')
        copy = Console(other, 'R1')
        self.assertEqual(copy.system.boot(text), [])
        copy.session.start()
        copy.type('enable')
        self.assertEqual(_body(copy), _body(self.r1))


class SwitchConfigTest(unittest.TestCase):
    def setUp(self):
        self.lab = Lab()
        self.lab.add('cisco-2960', 'SW1')
        self.sw1 = Console(self.lab, 'SW1')
        self.sw1.type('enable', 'configure terminal')

    def test_an_access_vlan_that_does_not_exist_is_created(self):
        self.sw1.type('interface fa0/5')
        self.assertEqual(self.sw1.type('switchport access vlan 30'),
                         '% Access VLAN does not exist. Creating vlan 30')
        self.assertIn('30   VLAN0030                         active    Fa0/5',
                      self.sw1.type('do show vlan brief'))

    def test_config_vlan_mode_applies_when_it_is_left(self):
        self.sw1.type('vlan 20', 'name SALES')
        self.assertNotIn('SALES', self.sw1.type('do show vlan brief'))
        self.sw1.type('exit')
        self.assertIn('20   SALES                            active',
                      self.sw1.type('do show vlan brief'))

    def test_default_vlans_stay(self):
        self.assertEqual(self.sw1.type('no vlan 1'), '% Default VLAN 1 may not be deleted.')
        self.sw1.type('vlan 1')
        self.assertEqual(self.sw1.type('name OTHER'),
                         'Default VLAN 1 may not have its name changed.')

    def test_nonegotiate_conflicts_with_dynamic_modes(self):
        conflict = "Command rejected: Conflict between 'nonegotiate' and 'dynamic' status."
        self.sw1.type('interface g0/1')
        self.assertEqual(self.sw1.type('switchport nonegotiate'), conflict)
        self.sw1.type('switchport mode trunk', 'switchport nonegotiate')
        self.assertEqual(self.sw1.type('switchport mode dynamic desirable'), conflict)

    def test_a_fastethernet_port_has_no_1000(self):
        self.sw1.type('interface fa0/1')
        self.assertEqual(self.sw1.type('speed 1000'), ' ' * 24 + '^\n' + INVALID)

    def test_vlan_lists_are_written_with_ranges(self):
        self.sw1.type('interface g0/1', 'switchport mode trunk',
                      'switchport trunk allowed vlan 10,11,20-25', 'switchport trunk allowed '
                      'vlan add 30', 'switchport trunk allowed vlan remove 22')
        self.assertIn('\n'.join([
            'interface GigabitEthernet0/1',
            ' switchport trunk allowed vlan 10,11,20,21,23-25,30',
            ' switchport mode trunk',
        ]), _body(self.sw1))

    def test_the_running_config_reads_back_to_the_same_switch(self):
        self.sw1.type(
            'hostname Access1', 'vlan 10', 'name STAFF', 'exit',
            'interface fa0/1', 'switchport mode access', 'switchport access vlan 10',
            'interface fa0/2', 'shutdown', 'description Spare',
            'interface g0/1', 'switchport trunk native vlan 99',
            'switchport trunk allowed vlan 1,10,99', 'switchport mode trunk',
            'switchport nonegotiate', 'speed 100', 'duplex full',
            'interface vlan 1', 'ip address 192.168.1.2 255.255.255.0', 'no shutdown',
            'interface vlan 10', 'shutdown', 'exit', 'ip default-gateway 192.168.1.1', 'end')
        text = _shown(self.sw1)
        other = Lab()
        switch = other.add('cisco-2960', 'SW1')
        switch.add_vlan(10, 'STAFF')  # VLANs live in vlan.dat, not in the configuration
        copy = Console(other, 'SW1')
        self.assertEqual(copy.system.boot(text), [])
        copy.session.start()
        copy.type('enable')
        self.assertEqual(_body(copy), _body(self.sw1))


class RouterOnAStickTest(unittest.TestCase):
    """The classic lab, typed at the consoles: two VLANs routed by one router port."""

    def test_pcs_in_two_vlans_reach_each_other(self):
        lab = Lab()
        lab.add('cisco-2911', 'R1')
        lab.add('cisco-2960', 'SW1')
        pc1 = pc(lab, 'PC1', '10.0.10.10/24', '10.0.10.1')
        pc(lab, 'PC2', '10.0.20.10/24', '10.0.20.1')
        cable(lab, 'R1', 'GigabitEthernet0/0', 'SW1', 'GigabitEthernet0/1')
        cable(lab, 'PC1', 'Ethernet', 'SW1', 'FastEthernet0/1')
        cable(lab, 'PC2', 'Ethernet', 'SW1', 'FastEthernet0/2')
        switch = Console(lab, 'SW1')
        switch.type('enable', 'configure terminal', 'vlan 10', 'vlan 20', 'exit',
                    'interface fa0/1', 'switchport mode access', 'switchport access vlan 10',
                    'interface fa0/2', 'switchport mode access', 'switchport access vlan 20',
                    'interface g0/1', 'switchport mode trunk', 'end')
        router = Console(lab, 'R1')
        router.type('enable', 'configure terminal', 'interface g0/0', 'no shutdown',
                    'interface g0/0.10', 'encapsulation dot1Q 10',
                    'ip address 10.0.10.1 255.255.255.0',
                    'interface g0/0.20', 'encapsulation dot1Q 20',
                    'ip address 10.0.20.1 255.255.255.0', 'end')
        self.assertEqual(ping(lab, pc1, '10.0.20.10'), '.!!!')
