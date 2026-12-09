"""The device terminals answer as the real devices do: a Windows PC's Command Prompt, IOS user and privileged EXEC,
OSPF that follows shutdown and « no ip address », a Catalyst's running configuration, « ? » under « show », and the
routing table laid out as IOS 15 prints it."""
import os
import time
import unittest

from network_labs.appliances import command_catalogue, guest_console, topology_edit, vendor_show
from network_labs.appliances.draft_lab import DraftLab
from network_labs.appliances.spec import validate
from network_labs.appliances.ui_quick import blank_project


def project():
    spec = blank_project()
    spec = topology_edit.add_microvm_node(spec, name='R1', role='router', kernel='/k', disk='/d', ports=3, model='cisco-isr4331')
    spec = topology_edit.add_microvm_node(spec, name='R2', role='router', kernel='/k', disk='/d', ports=2, model='cisco-isr4331')
    spec = topology_edit.add_microvm_node(spec, name='SW1', role='switch', kernel='/k', disk='/d', ports=8, model='cisco-2960')
    spec = topology_edit.add_microvm_node(spec, name='PC1', role='host', kernel='/k', disk='/d', ports=1, model='windows-11')
    spec = topology_edit.connect(spec, ('R1', 'eth0'), ('SW1', 'eth0'))
    spec = topology_edit.connect(spec, ('PC1', 'eth0'), ('SW1', 'eth1'))
    spec = topology_edit.connect(spec, ('R1', 'eth1'), ('R2', 'eth0'))
    return validate(spec)


OSPF = ['en', 'conf t', 'int g0/0/0', 'ip add 192.168.1.1 255.255.255.0', 'no shut', 'int g0/0/1', 'ip add 10.0.0.1 255.255.255.252',
        'no shut', 'router ospf 1', 'network 192.168.1.0 0.0.0.255 area 0', 'network 10.0.0.0 0.255.255.255 area 0', 'end']
OSPF_R2 = ['en', 'conf t', 'int g0/0/0', 'ip add 10.0.0.2 255.255.255.252', 'no shut', 'router ospf 1',
           'network 10.0.0.0 0.0.0.3 area 0', 'end']


class TerminalTest(unittest.TestCase):
    def setUp(self):
        self.box = {'spec': project()}
        self.lab = DraftLab(lambda: self.box['spec'], lambda spec: self.box.update(spec=validate(spec)))

    def console(self, name):
        return guest_console.Console('mon-lab', name, lambda _: self.lab)

    def type(self, name, *lines):
        console = self.console(name)
        return [console.line(line) for line in lines]

    def node(self, name):
        return next(n for n in self.box['spec']['nodes'] if n['name'] == name)

    def test_a_windows_pc_is_a_french_command_prompt(self):
        console = self.console('PC1')
        self.assertEqual(console.prompt(), 'C:\\>')
        self.assertEqual(console.greeting(), 'Microsoft Windows [version 10.0.22631.4460]\n'
                                             '(c) Microsoft Corporation. Tous droits réservés.\n')
        ipconfig, arp, ver, cls, unknown = (console.line(line) for line in ('ipconfig', 'arp -a', 'ver', 'cls', 'foo'))
        self.assertIn('Configuration IP de Windows', ipconfig)
        self.assertIn('Carte Ethernet Ethernet :', ipconfig)
        self.assertIn('   Masque de sous-réseau. . . . . . . . . : ', ipconfig)
        self.assertEqual(arp, 'Aucune entrée ARP trouvée.')
        self.assertIn('Microsoft Windows [version 10.0.22631.4460]', ver)
        self.assertEqual(cls, '\f')  # the terminal empties its screen
        self.assertTrue(unknown.startswith("'foo' n’est pas reconnu en tant que commande interne\n"
                                           'ou externe, un programme exécutable ou un fichier de commandes.'))
        self.assertIn('C:\\>', console.line('?').splitlines()[0])  # the help names the Command Prompt, not a Linux shell

    def test_each_pc_answers_only_its_own_systems_commands(self):
        windows = self.console('PC1')
        for line in ('traceroute 192.168.1.1', 'traceroute', 'wget -qO- http://192.168.1.1/', 'ip addr add 192.168.1.10/24 dev eth0',
                     'ip route add default via 192.168.1.1'):  # Linux's: cmd.exe knows none of them
            with self.subTest(line=line):
                self.assertTrue(windows.line(line).startswith(f"'{line.split()[0]}' n’est pas reconnu en tant que commande interne"))
        self.assertEqual(self.node('PC1')['interfaces']['eth0'], '')
        self.assertTrue(windows.line('route add 10.9.0.0 mask 255.255.0.0 192.168.1.1').startswith(
            'Network LABS : « route add » n’est pas pris en charge sur ce PC ; « route print » affiche la table'))
        self.node('PC1').pop('model')
        self.box['spec'] = validate(self.box['spec'])
        linux = self.console('PC1')
        self.assertEqual(linux.line('ip addr add 192.168.1.10/24 dev eth0'), '')
        # A change the project refuses is said as it is, not as « save, then restart »: that would not take it either.
        self.assertEqual(linux.line('ip route add default via 192.168.1.255'),
                         '% PC1 : la passerelle 192.168.1.255 est l’adresse de diffusion du réseau 192.168.1.0/24 : '
                         'donner l’adresse du routeur de ce réseau.')
        with self.assertRaises(ValueError) as refused:  # the list names what this Linux PC answers, not Windows' commands
            linux.line('route print')
        self.assertTrue(str(refused.exception).startswith('route: commande non disponible (ping, traceroute, tracert, nslookup, '))
        self.assertNotIn('netsh', str(refused.exception))
        self.assertNotIn('/renew', str(refused.exception))

    def test_help_writes_the_devices_own_prompt(self):
        self.assertEqual(command_catalogue.own_prompts('au démarrage (R1>) ; « enable » donne R1#', 'Branch'),
                         'au démarrage (Branch>) ; « enable » donne Branch#')
        self.assertEqual(command_catalogue.own_prompts('configure (admin@FW1>), FW1 #, sur R2 puis R1 : ping', 'edge'),
                         'configure (admin@edge>), edge #, sur R2 puis R1 : ping')  # prompts only, not the names in a sentence
        replies = self.type('R1', 'en', 'conf t', 'hostname Branch', 'end', 'help')
        self.assertEqual(replies[-1].splitlines()[0], 'Mode exec — au démarrage (Branch>) ; « enable » donne Branch#')
        self.assertIn('(Branch>)', command_catalogue.mode_hint(self.node('R1'), 'exec'))

    def test_user_exec_has_no_configuration_and_help_leaves_it_out(self):
        console = self.console('R1')
        refused = console.line('show running-config')
        self.assertEqual(refused, ' ' * len('R1>show ') + "^\n% Invalid input detected at '^' marker.")
        self.assertIn('% Invalid input', console.line('sh start'))
        self.assertIn('% Invalid input', console.line('show running-config | include hostname'))  # the filter keeps errors
        listed = console.line('show ?')
        self.assertNotIn('running-config', listed)
        self.assertNotIn('startup-config', listed)
        self.assertIn('configure', console.line('en') + console.line('co?'))
        self.assertIn('hostname R1', console.line('show running-config'))

    def test_show_keywords_say_what_they_show(self):
        console = self.console('R1')
        console.line('en')
        listed = console.line('show ip ?')
        self.assertRegex(listed, r'route\s+La table de routage IP')
        self.assertRegex(listed, r'interface\s+L’état IP des interfaces')
        self.assertNotIn('Route statique', listed)  # what « ip route » configures, not what « show ip route » shows
        self.type('R1', *OSPF)
        ospf = console.line('show ip ospf ?')
        self.assertNotIn('BGP', ospf)
        self.assertRegex(ospf, r'interface\s+Les interfaces OSPF')
        self.assertIn('<cr>', console.line('show ip route ?'))

    def test_ospf_follows_shutdown_and_no_ip_address(self):
        self.type('R1', *OSPF)
        self.type('R2', *OSPF_R2)
        console = self.console('R1')
        console.line('en')
        self.assertIn('FULL/  -', console.line('show ip ospf neighbor'))
        self.assertEqual(console.line('show ip ospf interface brief').splitlines(), [
            'Interface    PID   Area            IP Address/Mask    Cost  State Nbrs F/C',
            'Gi0/0/0      1     0               192.168.1.1/24     10    P2P   0/0',
            'Gi0/0/1      1     0               10.0.0.1/30        10    P2P   1/1'])
        replies = [console.line(line) for line in ('conf t', 'int g0/0/1', 'shutdown', 'end')]
        self.assertNotIn('pas encore appliqué', ''.join(replies))  # IOS takes a shutdown on an OSPF port
        self.assertIn('administratively down', replies[2])
        self.assertEqual(self.node('R1')['shutdown'], ['eth1'])
        self.assertRegex(console.line('show ip interface brief'),
                         r'GigabitEthernet0/0/1\s+10\.0\.0\.1\s+YES manual administratively down down')  # the address stays
        self.assertRegex(console.line('show ip ospf interface brief'), r'Gi0/0/1 .* 10\.0\.0\.1/30\s+10\s+DOWN\s+0/0')
        self.assertNotIn('10.0.0.0/30', console.line('show ip route'))  # no connected route through a shut port
        self.assertNotIn('10.0.0.1', console.line('show ip ospf neighbor') + self.console('R2').line('show ip ospf neighbor'))
        replies = [console.line(line) for line in ('conf t', 'int g0/0/1', 'no shutdown', 'int g0/0/0', 'no ip address', 'end')]
        self.assertNotIn('pas encore appliqué', ''.join(replies))
        self.assertEqual(self.node('R1')['interfaces']['eth0'], '')
        self.assertNotIn('Gi0/0/0', console.line('show ip ospf interface brief'))  # no address: OSPF is not on it
        self.assertIn('network 192.168.1.0 0.0.0.255 area 0', console.line('show running-config'))  # the statement stays

    def test_lines_after_a_block_the_lab_refuses_still_take_effect(self):
        # « router ospf 1 » whose network matches no port: the lab cannot run it. IOS takes each line as it comes, so the
        # logging line and static route typed after it are in the running configuration at once; at « end » the block is
        # said and left out, and the other lines stay.
        replies = self.type('R1', 'en', 'conf t', 'int g0/0/0', 'ip add 192.168.1.1 255.255.255.0', 'no shut', 'exit',
                            'router ospf 1', 'network 10.99.0.0 0.0.0.255 area 0', 'exit', 'logging buffered 8192',
                            'ip route 10.98.0.0 255.255.0.0 192.168.1.2', 'do show running-config', 'end')
        self.assertIn('aucun port de ce routeur', replies[7])  # the network statement: refused as typed
        self.assertIn('logging buffered 8192', replies[11])
        self.assertIn('ip route 10.98.0.0 255.255.0.0 192.168.1.2', replies[11])
        self.assertIn('% Bloc ignoré : router ospf 1 (les autres lignes sont appliquées)', replies[12])
        from network_labs.appliances.vendor_config import routes
        node = self.node('R1')
        self.assertEqual((routes(node), node.get('ospf')), ([('10.98.0.0/16', '192.168.1.2')], None))
        self.assertIn('logging buffered 8192', node['cli_config']['global'])
        # A BGP block waits for its neighbour: completed later in the same session, it takes the router-id typed first.
        self.type('R1', 'en', 'conf t', 'router bgp 65001', 'bgp router-id 1.1.1.1', 'exit', 'ntp master 3', 'router bgp 65001',
                  'neighbor 192.168.1.2 remote-as 65002', 'end')
        console = self.console('R1')
        console.line('en')
        self.assertEqual(console.line('show running-config | section bgp'),
                         'router bgp 65001\n bgp router-id 1.1.1.1\n neighbor 192.168.1.2 remote-as 65002')
        self.assertIn('ntp master 3', self.node('R1')['cli_config']['global'])

    def test_a_port_numbered_inside_a_network_statement_joins_ospf(self):
        self.type('R1', *OSPF)
        self.type('R1', 'en', 'conf t', 'int g0/0/2', 'ip add 10.9.9.1 255.255.255.0', 'no shut', 'end')
        self.assertIn('eth2', self.node('R1')['ospf']['interfaces'])
        self.assertRegex(self.console('R1').line('show ip ospf interface brief'), r'Gi0/0/2\s+1\s+0\s+10\.9\.9\.1/24')

    def test_ospf_beside_a_static_default_route(self):
        self.type('R1', *OSPF[:-1], 'ip route 0.0.0.0 0.0.0.0 10.0.0.2', 'end')
        self.type('R2', *OSPF_R2)
        from network_labs.appliances.vendor_config import routes
        node = self.node('R1')
        self.assertEqual((node['ospf']['networks'], routes(node)), (['10.0.0.0/8', '192.168.1.0/24'], [('0.0.0.0/0', '10.0.0.2')]))
        console = self.console('R2')
        console.line('en')
        table = console.line('show ip route')
        self.assertIn('O     192.168.1.0/24 [110/20] via 10.0.0.1, GigabitEthernet0/0/0', table)
        self.assertIn('S*    0.0.0.0/0 [1/0] via 10.0.0.2', self.console('R1').line('show ip route'))

    def test_a_catalyst_prints_only_what_differs_from_the_defaults(self):
        console = self.console('SW1')
        replies = [console.line(line) for line in ('en', 'conf t', 'int fa0/2', 'switchport access vlan 30', 'int fa0/3',
                                                   'switchport mode trunk', 'switchport trunk allowed vlan 10,30', 'int vlan 1',
                                                   'ip address 192.168.1.2 255.255.255.0', 'no shut', 'exit',
                                                   'ip default-gateway 192.168.1.1', 'end')]
        self.assertEqual(replies[3], '% Access VLAN does not exist. Creating vlan 30')
        self.assertNotIn('Creating vlan', ''.join(replies[4:]))
        running = console.line('show running-config')
        self.assertIn('interface FastEthernet0/2\n switchport access vlan 30\n switchport mode access\n!', running)
        self.assertIn('interface FastEthernet0/3\n switchport trunk allowed vlan 10,30\n switchport mode trunk\n!', running)
        self.assertIn('interface FastEthernet0/4\n!', running)  # an untouched port: no default lines
        self.assertNotIn('switchport access vlan 1\n', running)
        self.assertNotIn('native vlan 1\n', running)
        self.assertLess(running.index('interface Vlan1'), running.index('ip default-gateway 192.168.1.1'))
        self.assertIn('spanning-tree vlan 1', console.line('show spanning-tree'))  # off until a loop: how to start it


class JunosTest(unittest.TestCase):
    """A Juniper router's terminal: the configuration in braces, edit levels, compare, commit check, run, pipes, ping
    count and rapid, and errors under a caret."""

    def setUp(self):
        spec = blank_project()
        spec = topology_edit.add_microvm_node(spec, name='R1', role='router', kernel='/k', disk='/d', ports=2,
                                              model='juniper-mx204')
        self.box = {'spec': validate(spec)}
        self.lab = DraftLab(lambda: self.box['spec'], lambda spec: self.box.update(spec=validate(spec)))
        self.console = guest_console.Console('mon-lab', 'R1', lambda _: self.lab)

    def type(self, *lines):
        return [self.console.line(line) for line in lines]

    def test_configuration_mode_shows_braces_levels_and_compare(self):
        entered, typed, shown, compared = self.type(
            'configure', 'set interfaces xe-0/0/0 unit 0 family inet address 10.0.0.2/30', 'show interfaces', 'show | compare')
        self.assertEqual(entered, 'Entering configuration mode\n\n[edit]')
        self.assertEqual(typed, '\n[edit]')  # Junos prints the level before each configuration prompt
        self.assertEqual(shown, 'xe-0/0/0 {\n    unit 0 {\n        family inet {\n            address 10.0.0.2/30;\n'
                                '        }\n    }\n}\n\n[edit]')
        self.assertTrue(compared.startswith('[edit]\n+   interfaces {\n+       xe-0/0/0 {'))
        moved, _, inside = self.type('edit protocols ospf area 0', 'set interface xe-0/0/0.0 interface-type p2p', 'show')
        self.assertEqual(moved, '\n[edit protocols ospf area 0.0.0.0]')
        self.assertTrue(inside.startswith('interface xe-0/0/0.0 {\n    interface-type p2p;'))
        self.assertEqual(self.type('up')[0], '\n[edit protocols ospf]')
        self.assertEqual(self.type('top')[0], '\n[edit]')
        listed = self.type('show | display set')[0]
        self.assertIn('set protocols ospf area 0.0.0.0 interface xe-0/0/0.0 interface-type p2p', listed)
        self.assertEqual(self.type('commit check')[0], 'configuration check succeeds\n\n[edit]')
        self.assertTrue(self.type('commit')[0].startswith('commit complete\n'))
        self.assertEqual(self.type('show | compare')[0], '\n[edit]')  # nothing left to commit
        config = self.type('run show configuration')[0]
        self.assertIn('version 22.4R1.10;\nsystem {\n    host-name R1;\n}\ninterfaces {', config)
        self.assertIn('    ospf {\n        area 0.0.0.0 {\n            interface xe-0/0/0.0 {', config)

    def test_errors_rollback_and_a_refused_commit_keeps_the_candidate(self):
        self.type('configure')
        self.assertEqual(self.type('foo')[0], ' ' * 10 + '^\nunknown command.\n\n[edit]')
        self.assertEqual(self.type('set foo bar')[0], ' ' * 14 + '^\nsyntax error.\n\n[edit]')
        self.assertTrue(self.type('set interfaces xe-0/0/9 unit 0 family inet address 1.1.1.1/24')[0].startswith('error: '))
        self.type('set protocols bgp group G neighbor 10.0.0.5')
        refused = self.type('commit')[0]
        self.assertIn('error: configuration check-out failed', refused)
        self.assertIn('la configuration candidate ne se lit pas encore', self.type('show')[0])
        self.assertEqual(self.type('rollback 0')[0], 'load complete\n\n[edit]')
        self.assertEqual(self.console.pending, [])
        self.assertEqual(self.type('exit')[0], 'Exiting configuration mode')
        self.assertEqual(self.console.prompt(), 'admin@R1> ')

    def test_leaving_with_uncommitted_changes_asks_and_keeps_the_shared_candidate(self):
        self.type('configure', 'set interfaces xe-0/0/0 unit 0 family inet address 10.0.0.2/30')
        self.assertEqual(self.type('exit')[0], 'The configuration has been changed but not committed')
        self.assertEqual(self.console.prompt(), 'Exit with uncommitted changes? [yes,no] (yes) ')
        self.assertEqual(self.type('no')[0], 'Exit aborted\n\n[edit]')
        self.assertEqual(self.console.prompt(), 'admin@R1# ')
        self.type('exit')
        self.assertEqual(self.type('maybe')[0], '')  # asked again
        self.assertEqual(self.type('')[0], 'Exiting configuration mode')  # Enter: the default, yes
        self.assertEqual(self.console.prompt(), 'admin@R1> ')
        self.assertEqual(self.box['spec']['nodes'][0]['interfaces']['eth0'], '')  # nothing committed
        self.assertEqual(self.type('configure')[0],
                         'Entering configuration mode\nThe configuration has been changed but not committed\n\n[edit]')
        self.assertIn('+                   address 10.0.0.2/30;', self.type('show | compare')[0])
        self.type('commit and-quit')
        self.assertEqual(self.box['spec']['nodes'][0]['interfaces']['eth0'], '10.0.0.2/30')
        # configure private: its changes go with it
        self.assertTrue(self.type('configure private')[0].startswith('warning: uncommitted changes will be discarded on exit\n'))
        self.type('set interfaces xe-0/0/1 unit 0 family inet address 10.0.1.2/30', 'exit configuration-mode', 'yes')
        self.assertEqual(self.console.pending, [])
        self.assertEqual(self.type('configure')[0], 'Entering configuration mode\n\n[edit]')

    def test_operational_pipes_version_ping_and_carets(self):
        self.type('configure', 'set interfaces xe-0/0/0 unit 0 family inet address 10.0.0.2/30', 'commit and-quit')
        self.assertEqual(self.type('show interfaces terse | match inet')[0], 'xe-0/0/0.0              up    down inet     10.0.0.2/30')
        self.assertRegex(self.type('show route | count')[0], r'^Count: \d+ lines$')
        self.assertTrue(self.type('show version')[0].startswith('Hostname: R1\nModel: mx204\nJunos: '))
        self.assertEqual(self.type('show configuration interfaces | display set')[0],
                         'set interfaces xe-0/0/0 unit 0 family inet address 10.0.0.2/30')
        counted, rapid = self.type('ping 10.0.0.2 count 3', 'ping 10.0.0.2 rapid')
        self.assertIn('64 bytes from 10.0.0.2: icmp_seq=2 ', counted)
        self.assertIn('3 packets transmitted, 3 packets received, 0% packet loss\nround-trip min/avg/max/stddev = ', counted)
        self.assertIn('56 data bytes\n!!!!!\n--- 10.0.0.2 ping statistics ---', rapid)
        self.assertEqual(self.type('foo')[0], ' ' * 10 + '^\nunknown command.')
        self.assertEqual(self.type('show foo')[0], ' ' * 15 + '^\nsyntax error, expecting <command>.')
        self.assertEqual(self.type('show route | bar')[0], ' ' * 23 + '^\nsyntax error, expecting <command>.')


class RouteTableTest(unittest.TestCase):
    def test_networks_are_grouped_under_their_classful_network(self):
        entries = [('S*', '0.0.0.0/0', '[1/0] via 10.0.0.2'), ('C', '10.0.0.0/30', 'is directly connected, Gi0/0/1'),
                   ('L', '10.0.0.1/32', 'is directly connected, Gi0/0/1'), ('C', '172.16.1.0/24', 'is directly connected, Gi0/0/2'),
                   ('C', '172.16.2.0/24', 'is directly connected, Gi0/0/3'), ('O', '192.168.3.0/24', '[110/20] via 10.0.0.2, Gi0/0/1')]
        self.assertEqual(vendor_show.ios_table(entries), [
            'S*    0.0.0.0/0 [1/0] via 10.0.0.2',
            '      10.0.0.0/8 is variably subnetted, 2 subnets, 2 masks',
            'C        10.0.0.0/30 is directly connected, Gi0/0/1',
            'L        10.0.0.1/32 is directly connected, Gi0/0/1',
            '      172.16.0.0/24 is subnetted, 2 subnets',
            'C        172.16.1.0/24 is directly connected, Gi0/0/2',
            'C        172.16.2.0/24 is directly connected, Gi0/0/3',
            'O     192.168.3.0/24 [110/20] via 10.0.0.2, Gi0/0/1'])


@unittest.skipUnless(os.environ.get('DISPLAY'), 'GUI requires X display')
class PasteTest(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        from network_labs.appliances.ui_cli import ConsoleWindow
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.sent = []

        def request(payload):
            if payload['op'] == 'open':
                return {'ok': True, 'prompt': 'R1#', 'banner': ''}
            if payload['op'] != 'line':
                return {'ok': True}
            self.sent.append(payload['text'])
            return {'ok': True, 'reply': '\f' if payload['text'] == 'cls' else f'ok {payload["text"]}', 'prompt': 'R1#',
                    'closed': False}
        self.window = ConsoleWindow(self.root, 'lab-1', 'R1', request=request, synchronous=True)
        self.addCleanup(self.window.close)  # before the root goes: its timer with it

    def settle(self):
        for _ in range(50):
            self.root.update()
            time.sleep(.005)

    def paste(self, text):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.window.paste()
        self.settle()

    def test_pasted_lines_are_sent_one_after_the_other(self):
        self.paste('show clock')  # before the console starts: it starts, then the line waits to be sent
        self.assertEqual((self.sent, self.window.typed()), ([], 'show clock'))
        self.window.set_typed('')
        self.paste('conf t\r\nhostname X\n end\nshow ip')
        self.assertEqual(self.sent, ['conf t', 'hostname X', ' end'])
        self.assertEqual(self.window.typed(), 'show ip')  # after the last line break: typed, not sent
        self.assertIn('ok hostname X', self.window.text.get('1.0', 'end'))

    def test_cls_empties_the_screen_and_past_output_cannot_be_edited(self):
        self.paste('show version\n')
        self.window.text.tag_add('sel', '1.0', 'end')  # a selection over past output…
        self.window.protect()
        self.assertEqual(self.window.text.tag_ranges('sel'), ())  # …is let go before a key could delete it
        self.paste('cls\n')
        self.assertEqual(self.window.text.get('1.0', 'end').strip(), 'R1#')


if __name__ == '__main__':
    unittest.main()
