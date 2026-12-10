"""Each brand's first commands (vendor_status: version, identity, resources, clock, status, system info, uptime), IOS
« show interfaces » and « show interfaces description », shortened words, and how each terminal refuses a command its
device does not have (where the shortened words stand on the line)."""
import datetime
import re
import unittest

from network_labs.appliances import guest_console, vendor_status
from network_labs.appliances.draft_lab import DraftLab
from network_labs.appliances.microvm import router_chain_example, router_on_a_stick_example, switch_example
from network_labs.appliances.spec import validate

NOW = datetime.datetime(2026, 12, 6, 1, 33, 56, tzinfo=datetime.timezone.utc)


def node(model, role='router', **extra):
    return {'name': 'R1', 'role': role, 'model': model, 'interfaces': {}, **extra}


class PrintersTest(unittest.TestCase):
    def test_huawei_display_version(self):
        seconds = 9 * 86400 + 3 * 3600 + 65
        self.assertEqual(vendor_status.vrp_version(node('huawei-ar6120'), seconds, NOW).splitlines()[:4],
                         ['Huawei Versatile Routing Platform Software',
                          'VRP (R) software, Version 5.170 (AR6120 V300R021C10, modèle Network LABS)',
                          'Copyright (C) 2000-2021 HUAWEI TECH CO., LTD',
                          'Huawei AR6120 Router uptime is 1 week, 2 days, 3 hours, 1 minute'])
        self.assertEqual(vendor_status.vrp_version(node('huawei-s5700', 'switch'), 60, NOW).splitlines()[3],
                         'HUAWEI S5700 Routing Switch uptime is 0 week, 0 day, 0 hour, 1 minute')

    def test_mikrotik_identity_and_resources(self):
        self.assertEqual(vendor_status.ros_identity(node('mikrotik-ccr'), 0, NOW), '  name: R1')
        self.assertEqual(vendor_status.ros_resource(node('mikrotik-ccr', memory_mib=256), 2 * 604800 + 86400 + 3 * 3600 + 245, NOW),
                         '        uptime: 2w1d3h4m5s\n       version: 6.49.10 (long-term)\n  total-memory: 256.0MiB\n'
                         '    board-name: CCR\n      platform: MikroTik')
        self.assertEqual([vendor_status._ros_span(s) for s in (0, 12, 3605)], ['0s', '12s', '1h0m5s'])
        self.assertIn('board-name: CHR', vendor_status.ros_resource(node('mikrotik-chr'), 0, NOW))
        self.assertEqual(vendor_status.ros_clock(node('mikrotik-ccr'), 0, NOW),
                         '                  time: 01:33:56\n                  date: dec/06/2026\n'
                         '  time-zone-autodetect: yes\n        time-zone-name: manual\n            gmt-offset: +00:00\n'
                         '            dst-active: no')

    def test_fortigate_status(self):
        self.assertEqual(vendor_status.forti_status(node('fortigate', 'firewall'), 0, NOW).splitlines()[:6],
                         ['Version: FortiGate-VM64 v7.2.5,build1517,230606 (GA.F)', 'Hostname: R1', 'Operation Mode: NAT',
                          'Current virtual domain: root', 'Current HA mode: standalone', 'System time: Sun Dec 06 01:33:56 2026'])

    def test_palo_alto_system_info_and_clock(self):
        self.assertEqual(vendor_status.panos_info(node('palo-alto', 'firewall'), 86400 + 7384, NOW).splitlines()[:8],
                         ['', 'hostname: R1', 'time: Sun Dec  6 01:33:56 2026', 'uptime: 1 days, 2:03:04', 'family: vm',
                          'model: PA-VM', 'sw-version: 10.2.4', 'operational-mode: normal'])
        self.assertEqual(vendor_status.panos_clock(node('palo-alto', 'firewall'), 0, NOW), 'Sun Dec  6 01:33:56 UTC 2026')

    def test_junos_system_uptime(self):
        self.assertEqual(vendor_status.junos_uptime(node('juniper-mx204'), 300, NOW),
                         'Current time: 2026-12-06 01:33:56 UTC\nTime Source:  LOCAL CLOCK\n'
                         'System booted: 2026-12-06 01:28:56 UTC (00:05:00 ago)\n 1:33AM  up 5 mins, 1 user')
        last = {seconds: vendor_status.junos_uptime(node('juniper-mx204'), seconds, NOW).splitlines()[-2:]
                for seconds in (0, 3600, 7500, 93900, 9 * 86400 + 7500)}
        self.assertEqual(last[0][1], ' 1:33AM  up 0 secs, 1 user')
        self.assertEqual(last[3600][1], ' 1:33AM  up 1 hr, 1 user')
        self.assertEqual(last[7500][1], ' 1:33AM  up  2:05, 1 user')
        self.assertEqual(last[93900], ['System booted: 2026-12-04 23:28:56 UTC (1d 02:05 ago)', ' 1:33AM  up 1 day,  2:05, 1 user'])
        self.assertTrue(last[9 * 86400 + 7500][0].endswith('(1w2d 02:05 ago)'))

    def test_which_commands(self):
        self.assertEqual(vendor_status.wanted('vrp', 'dis ver'), 'display version')
        self.assertEqual(vendor_status.wanted('routeros', '/sys res pr'), '/system resource print')
        self.assertEqual(vendor_status.wanted('fortios', 'get sys stat'), 'get system status')
        self.assertEqual(vendor_status.wanted('junos', 'sh sys up'), 'show system uptime')
        self.assertIsNone(vendor_status.wanted('panos', 'sh sys info'))  # PAN-OS wants whole words
        self.assertIsNone(vendor_status.wanted('ios', 'show version'))  # ios_exec's


class TerminalTest(unittest.TestCase):
    """R1 of the router chain as each brand, answered by the stopped lab."""
    def console(self, model):
        spec = router_chain_example('/k', '/d')
        r1 = next(n for n in spec['nodes'] if n['name'] == 'R1')
        r1['model'] = model
        if model in ('fortigate', 'palo-alto'):
            r1.update(role='firewall', firewall={'default': 'accept', 'stateful': True, 'rules': [], 'nat': []})
        box = {'spec': validate(spec)}
        lab = DraftLab(lambda: box['spec'], lambda changed: box.update(spec=validate(changed)))
        return guest_console.Console('chain', 'R1', lambda name: lab)

    def test_each_brand_answers_its_first_commands(self):
        cases = {'huawei-ar6120': ('dis ver', r'Huawei AR6120 Router uptime is 0 week, 0 day, 0 hour, 0 minute'),
                 'mikrotik-ccr': ('/sys res pr', r'^ +uptime: \d+s\n'), 'fortigate': ('get sys stat', r'^Version: FortiGate-VM64 v7'),
                 'palo-alto': ('show system info', r'\nhostname: R1\n'), 'juniper-mx204': ('show system uptime | match booted',
                                                                                         r'^System booted: .* ago\)$')}
        for model, (command, expected) in cases.items():
            with self.subTest(model=model):
                console = self.console(model)
                self.assertRegex(console.line(command), re.compile(expected, re.M))
                self.assertNotEqual(console.mode, 'config')  # RouterOS: « pr » prints, it changes nothing
        self.assertEqual(self.console('mikrotik-ccr').line('system identity print'), '  name: R1')

    def test_a_command_the_device_does_not_have_is_refused_as_it_refuses_it(self):
        vrp = self.console('huawei-ar6120')
        self.assertEqual(vrp.line('display foo'), ' ' * 12 + "^\nError: Unrecognized command found at '^' position.")
        self.assertEqual(vrp.line('display ip'), ' ' * 14 + "^\nError: Incomplete command found at '^' position.")
        vrp.line('system-view')
        self.assertEqual(vrp.line('display bar'), ' ' * 12 + "^\nError: Unrecognized command found at '^' position.")
        ros = self.console('mikrotik-ccr')
        self.assertEqual([ros.line(line) for line in ('/foo print', '/ip foo print', 'ip foo print')],
                         ['bad command name foo (line 1 column 2)', 'bad command name foo (line 1 column 5)',
                          'bad command name foo (line 1 column 4)'])
        forti = self.console('fortigate')
        self.assertEqual(forti.line('foo'), 'Unknown action 0')
        self.assertEqual(forti.line('get system foo'), "command parse error before 'foo'\nCommand fail. Return code -61")
        pan = self.console('palo-alto')
        self.assertEqual([pan.line(line) for line in ('show system foo', 'show')], ['Unknown command: foo', 'Invalid syntax.'])

    def test_shortened_words_are_refused_where_they_stand(self):
        vrp = self.console('huawei-ar6120')
        self.assertEqual(vrp.line('dis ip'), ' ' * 10 + "^\nError: Incomplete command found at '^' position.")
        self.assertEqual(vrp.line('dis  ip  foo'), ' ' * 13 + "^\nError: Unrecognized command found at '^' position.")
        vrp.line('sys')
        self.assertEqual(vrp.line('dis foo'), ' ' * 8 + "^\nError: Unrecognized command found at '^' position.")
        ros = self.console('mikrotik-ccr')
        self.assertEqual([ros.line(line) for line in ('/ip ad foo', 'ip ad foo', '/sys foo', '/ip print')],
                         ['bad command name foo (line 1 column 8)', 'bad command name foo (line 1 column 7)',
                          'bad command name foo (line 1 column 6)', 'bad command name print (line 1 column 5)'])
        self.assertEqual(self.console('fortigate').line('get sys foo'), "command parse error before 'foo'\nCommand fail. Return code -61")

    def test_routeros_takes_shortened_menus_to_change_and_to_print(self):
        ros = self.console('mikrotik-ccr')
        ros.line('/ip ad ad address=192.0.2.5/24 interface=ether1')
        self.assertIn('192.0.2.5/24', ros.line('ip ad pr'))
        self.assertRegex(ros.line('/sys clock pr'), r'^ +time: \d\d:\d\d:\d\d\n +date: [a-z]{3}/\d\d/\d{4}\n')

    def test_routeros_moves_into_a_menu_and_runs_its_commands_there(self):
        ros = self.console('mikrotik-ccr')
        self.assertEqual([ros.line('/ip ad'), ros.prompt()], ['', '[admin@R1] /ip address> '])
        ros.line('add address=192.0.2.5/24 interface=ether1')
        self.assertIn('192.0.2.5/24', ros.line('pr'))
        self.assertEqual(ros.line('export').splitlines()[2:], ['/ip address', 'add address=192.0.2.5/24 interface=ether1',
                                                              'add address=203.0.113.1/30 interface=ether2'])
        self.assertEqual(ros.line('foo'), 'bad command name foo (line 1 column 1)')
        self.assertIn('/ip address print', ros.line('?'))
        self.assertEqual(ros.complete('pr'), ['print'])
        self.assertIn('DST-ADDRESS', ros.line('.. route print'))  # the menu above's command: the prompt stays
        self.assertEqual([ros.line('..'), ros.prompt()], ['', '[admin@R1] /ip> '])
        self.assertEqual([ros.line('route'), ros.prompt()], ['', '[admin@R1] /ip route> '])
        self.assertIn('192.0.2.1', ros.line('/ping 192.0.2.1 count=1'))  # a command from the root: the prompt stays
        self.assertEqual(ros.prompt(), '[admin@R1] /ip route> ')
        self.assertEqual([ros.line('/'), ros.prompt()], ['', '[admin@R1] > '])
        self.assertEqual(ros.complete('ip ad'), ['address'])
        ros.line('system identity')
        self.assertEqual([ros.line('print'), ros.line('ip address print')], ['  name: R1', 'bad command name ip (line 1 column 1)'])

    def test_routeros_takes_its_own_export_pasted_line_by_line(self):
        ros = self.console('mikrotik-ccr')
        exported = ros.line('/export').splitlines()
        self.assertEqual({ros.line(line) for line in exported}, {'', 'Aucun changement.'})  # comments, menus, then their lines
        ros.line('/')
        self.assertEqual([ros.line(line) for line in ('/ip address', 'add address=192.0.2.9/24 interface=ether2', '/ip route',
                                                       'add dst-address=10.50.0.0/16 gateway=10.9.9.2')],
                         ['', '% R1 : les réseaux de deux de ses ports se chevauchent ; chaque port a son propre réseau.', '',
                          '% Le prochain saut 10.9.9.2 n’est dans le réseau d’aucun port de R1.'])

    def test_a_configuration_listing_ends_on_its_last_line(self):
        cases = {'huawei-ar6120': ('display current-configuration', 'return'), 'fortigate': ('show full-configuration', 'end'),
                 'palo-alto': ('show config running', 'nexthop ip-address 203.0.113.2'),
                 'mikrotik-ccr': ('/export', '/system identity\nset name=R1')}  # RouterOS exports the identity last
        for model, (command, last) in cases.items():
            with self.subTest(model=model):
                self.assertRegex(self.console(model).line(command), re.escape(last) + r'\Z')  # then the prompt, at once

    def test_shortened_words_on_routeros_fortios_and_junos(self):
        self.assertIn('192.0.2.1/24', self.console('mikrotik-ccr').line('/ip ad pr'))
        self.assertIn('name: port1', self.console('fortigate').line('get sys int'))
        self.assertIn('xe-0/0/0.0', self.console('juniper-mx204').line('sh int ter'))

    def test_ios_lists_each_port_with_its_description(self):
        console = self.console('cisco-isr4331')
        for line in ('en', 'conf t', 'int g0/0/0', 'description vers R2', 'int g0/0/1', 'shutdown', 'end'):
            console.line(line)
        expected = ('Interface                      Status         Protocol Description\n'
                    'Gi0/0/0                        up             up       vers R2\n'
                    'Gi0/0/1                        admin down     down')
        self.assertEqual(console.line('show interfaces description'), expected)
        self.assertEqual(console.line('sh int desc'), expected)
        self.assertEqual(console.line('show interfaces foo'), ' ' * 19 + "^\n% Invalid input detected at '^' marker.")


class InterfacesTest(unittest.TestCase):
    """IOS « show interfaces »: what each model's ports are, their MAC (the one « show arp » gives), why a switch port is
    down, an 802.1Q subinterface; Arista's « Ethernet » ports."""
    def console(self, spec, name):
        box = {'spec': validate(spec)}
        lab = DraftLab(lambda: box['spec'], lambda changed: box.update(spec=validate(changed)))
        console = guest_console.Console('lab', name, lambda _: lab)
        console.line('en')
        return console

    def test_router_ports_and_subinterfaces(self):
        spec = router_on_a_stick_example('/k', '/d')
        router = next(n for n in spec['nodes'] if n['role'] == 'router')
        router['model'] = 'cisco-isr4331'
        console = self.console(spec, router['name'])
        shown = console.line('show interfaces g0/0/0.10').splitlines()
        self.assertEqual(shown[0], 'GigabitEthernet0/0/0.10 is up, line protocol is up ')
        mac = re.fullmatch(r'  Hardware is ISR4331-3x1GE, address is (\S+) \(bia \1\)', shown[1])[1]
        self.assertRegex(mac, r'^[0-9a-f]{4}\.[0-9a-f]{4}\.[0-9a-f]{4}$')
        self.assertEqual(shown[2:5], ['  Internet address is 192.0.2.1/24', '  MTU 1500 bytes, BW 1000000 Kbit/sec, DLY 10 usec,',
                                      '  Encapsulation 802.1Q Virtual LAN, Vlan ID  10.'])
        self.assertIn(f'192.0.2.1               -   {mac}', console.line('show arp'))

    def test_switch_ports_say_why_they_are_down(self):
        spec = switch_example('/k', '/d')
        switch = next(n for n in spec['nodes'] if n['role'] == 'switch')
        switch['model'] = 'cisco-2960'
        console = self.console(spec, switch['name'])
        for line in ('conf t', 'int fa0/2', 'shutdown', 'end'):
            console.line(line)
        self.assertEqual(console.line('show interfaces fa0/1').splitlines()[:3],
                         ['FastEthernet0/1 is up, line protocol is up (connected)',
                          console.line('show interfaces fa0/1').splitlines()[1], '  MTU 1500 bytes, BW 100000 Kbit/sec, DLY 100 usec,'])
        self.assertTrue(console.line('show interfaces fa0/1').splitlines()[1].startswith('  Hardware is Fast Ethernet, address is '))
        self.assertEqual(console.line('show interfaces fa0/2').splitlines()[0],
                         'FastEthernet0/2 is administratively down, line protocol is down (disabled)')
        switch['model'] = 'arista-7050'
        shown = self.console(spec, switch['name']).line('show interfaces Ethernet1').splitlines()
        self.assertEqual(shown[0], 'Ethernet1 is up, line protocol is up (connected)')
        self.assertTrue(shown[1].startswith('  Hardware is Ethernet, address is '))


if __name__ == '__main__':
    unittest.main()
