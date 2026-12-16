"""OSPF on the IOS command line: `router ospf` and its mode, `ip ospf` on an interface, what
IOS refuses or warns about, the running-config and the logs."""

import unittest

from helpers import Console, cable

from netlabs.lab import Lab

INVALID = "% Invalid input detected at '^' marker."
LAB = 'Network LABS : '
NOT_RUNNING = '%OSPF: Router process 1 is not running, please configure a router-id'
RELOAD = '% OSPF: Reload or use "clear ip ospf process" command, for this to take effect'
REFERENCE = ('% OSPF: Reference bandwidth is changed.\n'
             '        Please ensure reference bandwidth is consistent across all routers.')
NO_ADDRESS = '% OSPF will not operate on this interface until IP is configured on it.'


def _body(console: Console) -> str:
    """The running-config without its header and its time stamps."""
    text = console.system.running_config()
    return text[text.index('\nversion '):]


def _block(console: Console, first: str) -> list[str]:
    """The lines of the running-config from FIRST to the next `!`."""
    lines = console.system.running_config().splitlines()
    start = lines.index(first)
    return lines[start:lines.index('!', start)]


def _interface(console: Console, name: str) -> list[str]:
    return _block(console, f'interface {name}')[1:]


class RouterModeTest(unittest.TestCase):
    """`router ospf` and the commands of its mode, on one router."""

    def setUp(self):
        self.lab = Lab()
        self.lab.add('cisco-2911', 'R1')
        self.r1 = Console(self.lab, 'R1')
        self.r1.type('enable', 'configure terminal')

    def test_the_process_id_is_checked(self):
        for line in ('router ospf 0', 'router ospf 65536'):
            self.assertEqual(self.r1.type(line), ' ' * 27 + '^\n' + INVALID)
        self.assertEqual(self.r1.type('router ospf'), '% Incomplete command.')
        self.assertEqual(self.r1.prompt(), 'Router(config)#')
        self.assertEqual(self.r1.type('router ospf 1'), '')
        self.assertEqual(self.r1.prompt(), 'Router(config-router)#')
        self.assertEqual(_block(self.r1, 'router ospf 1'), ['router ospf 1'])

    def test_a_network_needs_its_wildcard_and_area(self):
        self.r1.type('router ospf 1')
        for line in ('network 10.0.0.0', 'network 10.0.0.0 0.0.0.255',
                     'network 10.0.0.0 0.0.0.255 area'):
            self.assertEqual(self.r1.type(line), '% Incomplete command.')

    def test_networks_are_written_as_ios_reads_them(self):
        self.r1.type('router ospf 1', 'network 192.168.1.0 0.0.0.255 area 0.0.0.2',
                     'network 10.0.0.1 0.0.0.255 area 0',  # the address under the wildcard
                     'network 172.16.0.0 255.255.0.0 area 1')  # a mask, for the wildcard
        self.assertEqual(_block(self.r1, 'router ospf 1'), [
            'router ospf 1',
            ' network 10.0.0.0 0.0.0.255 area 0',
            ' network 172.16.0.0 0.0.255.255 area 1',
            ' network 192.168.1.0 0.0.0.255 area 0.0.0.2',
        ])
        self.r1.type('no network 172.16.0.0 0.0.255.255 area 1')
        self.assertNotIn(' network 172.16.0.0 0.0.255.255 area 1',
                         _block(self.r1, 'router ospf 1'))

    def test_a_network_is_in_one_area(self):
        self.r1.type('router ospf 1', 'network 10.0.0.0 0.0.0.255 area 0')
        said = self.r1.type('network 10.0.0.0 0.0.0.255 area 1')
        self.assertTrue(said.startswith(LAB) and 'area 0' in said, said)
        self.assertEqual(self.r1.type('network 10.0.0.0 0.0.0.255 area 0'), '')
        self.assertEqual(_block(self.r1, 'router ospf 1')[1:],
                         [' network 10.0.0.0 0.0.0.255 area 0'])

    def test_the_router_id(self):
        self.r1.type('router ospf 1')
        self.assertEqual(self.r1.type('router-id 0.0.0.0'),
                         '% OSPF: 0.0.0.0 is not a valid router-id')
        self.assertEqual(self.r1.type('router-id 1.1.1.1'), '')
        self.lab.run(1)
        self.assertIn('with ID 1.1.1.1', self.r1.type('do show ip ospf').splitlines()[0])
        self.assertEqual(self.r1.type('router-id 2.2.2.2'), RELOAD)  # it waits for a clear
        self.lab.run(1)
        self.assertIn('with ID 1.1.1.1', self.r1.type('do show ip ospf').splitlines()[0])
        self.r1.type('end')
        self.assertEqual(self.r1.type('clear ip ospf 1 process'), '')
        self.assertEqual(self.r1.prompt(), 'Reset OSPF process 1? [no]: ')
        self.r1.type('no')
        self.lab.run(1)
        self.assertIn('with ID 1.1.1.1', self.r1.type('show ip ospf').splitlines()[0])
        self.r1.type('clear ip ospf process')
        self.assertEqual(self.r1.prompt(), 'Reset ALL OSPF processes? [no]: ')
        self.r1.type('yes')
        self.lab.run(1)
        self.assertIn('with ID 2.2.2.2', self.r1.type('show ip ospf').splitlines()[0])

    def test_without_an_address_the_process_cannot_start(self):
        self.r1.type('router ospf 1', 'end')
        self.lab.run(1)
        self.assertIn('%OSPF-4-NORTRID: OSPF process 1 failed to allocate unique router-id '
                      'and cannot start', '\n'.join(self.r1.log()))
        for command in ('show ip ospf', 'show ip ospf interface', 'show ip ospf neighbor',
                        'show ip ospf database', 'show ip ospf border-routers'):
            self.assertEqual(self.r1.type(command), NOT_RUNNING, command)
        self.assertEqual(self.r1.type('show ip ospf interface g0/0'),
                         '%OSPF: OSPF not enabled on GigabitEthernet0/0')

    def test_passive_interfaces(self):
        self.r1.type('router ospf 1')
        self.assertEqual(self.r1.type('passive-interface Loopback9'),
                         ' ' * len('Router(config-router)#passive-interface Loopback')
                         + '^\n' + INVALID)  # under its number
        self.r1.type('passive-interface g0/1', 'passive-interface GigabitEthernet0/0')
        self.assertEqual(_block(self.r1, 'router ospf 1')[1:],
                         [' passive-interface GigabitEthernet0/0',
                          ' passive-interface GigabitEthernet0/1'])
        self.r1.type('passive-interface default', 'no passive-interface g0/2')
        self.assertEqual(_block(self.r1, 'router ospf 1')[1:],
                         [' passive-interface default',
                          ' no passive-interface GigabitEthernet0/2'])
        self.r1.type('no passive-interface default')
        self.assertEqual(_block(self.r1, 'router ospf 1'), ['router ospf 1'])

    def test_the_reference_bandwidth(self):
        self.r1.type('router ospf 1')
        self.assertEqual(self.r1.type('auto-cost reference-bandwidth 1000'), REFERENCE)
        self.assertEqual(self.r1.type('auto-cost reference-bandwidth 1000'), '')
        self.assertEqual(_block(self.r1, 'router ospf 1')[1:],
                         [' auto-cost reference-bandwidth 1000'])
        self.r1.type('no auto-cost reference-bandwidth')
        self.assertEqual(_block(self.r1, 'router ospf 1'), ['router ospf 1'])

    def test_interface_commands_from_the_router_mode_leave_it(self):
        self.r1.type('router ospf 1')
        self.assertEqual(self.r1.type('interface-id'), '% Incomplete command.')
        self.r1.type('int g0/1')
        self.assertEqual(self.r1.prompt(), 'Router(config-if)#')
        self.r1.type('router ospf 1', 'do show ip protocols')
        self.assertEqual(self.r1.prompt(), 'Router(config-router)#')

    def test_ip_ospf_on_an_interface_without_an_address(self):
        self.r1.type('interface g0/2')
        self.assertEqual(self.r1.type('ip ospf 1 area 0'), NO_ADDRESS)
        self.assertEqual(_interface(self.r1, 'GigabitEthernet0/2')[:2],
                         [' no ip address', ' ip ospf 1 area 0'])
        self.assertEqual(_block(self.r1, 'router ospf 1'), ['router ospf 1'])  # it came along
        self.r1.type('no ip ospf 1 area 0')
        self.assertEqual(_interface(self.r1, 'GigabitEthernet0/2')[:2],
                         [' no ip address', ' shutdown'])

    def test_no_router_ospf_takes_its_interfaces(self):
        self.r1.type('interface g0/0', 'ip address 10.0.0.1 255.255.255.0', 'ip ospf 1 area 0',
                     'no router ospf 1')
        self.assertNotIn(' ip ospf 1 area 0', _interface(self.r1, 'GigabitEthernet0/0'))
        self.assertNotIn('router ospf 1', self.r1.system.running_config().splitlines())


class RunningConfigTest(unittest.TestCase):
    """Where the OSPF lines go, in the order each IOS writes them."""

    SETUP = ('interface Loopback0', 'ip address 1.1.1.1 255.255.255.255',
             'interface g0/0', 'ip address 10.0.12.1 255.255.255.0', 'no shutdown',
             'ip ospf cost 7', 'ip ospf mtu-ignore', 'ip ospf 1 area 0.0.0.1',
             'ip ospf hello-interval 5', 'ip ospf dead-interval 20', 'ip ospf priority 0',
             'interface g0/1', 'ip ospf network point-to-point', 'ip ospf priority 5',
             'router ospf 2', 'network 192.168.0.0 0.0.255.255 area 5', 'no log-adjacency-changes',
             'router ospf 1', 'router-id 9.9.9.9', 'log-adjacency-changes detail',
             'auto-cost reference-bandwidth 1000', 'passive-interface default',
             'no passive-interface g0/0', 'network 1.1.1.1 0.0.0.0 area 0',
             'network 10.0.12.0 255.255.255.0 area 0.0.0.1',
             'default-information originate metric 10 metric-type 1', 'end')
    ROUTER = [
        'router ospf 1',
        ' router-id 9.9.9.9',
        ' log-adjacency-changes detail',
        ' auto-cost reference-bandwidth 1000',
        ' passive-interface default',
        ' no passive-interface {port}',
        ' network 1.1.1.1 0.0.0.0 area 0',
        ' network 10.0.12.0 0.0.0.255 area 0.0.0.1',
        ' default-information originate metric 10 metric-type 1',
        '!',
        'router ospf 2',
        ' no log-adjacency-changes',
        ' network 192.168.0.0 0.0.255.255 area 5',
    ]

    def _console(self, model: str) -> Console:
        self.lab = Lab()
        self.lab.add(model, 'R1')
        console = Console(self.lab, 'R1')
        setup = self.SETUP
        if model == 'cisco-csr1000v':
            setup = tuple(line.replace('g0/0', 'g1').replace('g0/1', 'g2') for line in setup)
        console.type('enable', 'configure terminal', *setup)
        return console

    def test_ios_15(self):
        r1 = self._console('cisco-2911')
        self.assertEqual(_interface(r1, 'GigabitEthernet0/0'), [
            ' ip address 10.0.12.1 255.255.255.0', ' ip ospf dead-interval 20',
            ' ip ospf hello-interval 5', ' ip ospf priority 0', ' ip ospf cost 7',
            ' ip ospf mtu-ignore', ' ip ospf 1 area 0.0.0.1', ' duplex auto', ' speed auto'])
        self.assertEqual(_interface(r1, 'GigabitEthernet0/1')[:2],  # no priority on p2p
                         [' no ip address', ' ip ospf network point-to-point'])
        lines = r1.system.running_config().splitlines()
        start = lines.index('router ospf 1')
        self.assertEqual(lines[start:start + len(self.ROUTER)],
                         [line.format(port='GigabitEthernet0/0') for line in self.ROUTER])
        self.assertEqual(lines[start - 2:start], [' speed auto', '!'])  # after the interfaces

    def test_ios_xe_17(self):
        r1 = self._console('cisco-csr1000v')
        ospf = [line for line in _interface(r1, 'GigabitEthernet1') if 'ospf' in line]
        self.assertEqual(ospf, [' ip ospf dead-interval 20', ' ip ospf hello-interval 5',
                                ' ip ospf priority 0', ' ip ospf mtu-ignore',
                                ' ip ospf 1 area 0.0.0.1', ' ip ospf cost 7'])
        lines = r1.system.running_config().splitlines()
        start = lines.index('router ospf 1')
        self.assertEqual(lines[start:start + len(self.ROUTER)],
                         [line.format(port='GigabitEthernet1') for line in self.ROUTER])

    def test_it_reads_back_to_the_same_router(self):
        for model in ('cisco-2911', 'cisco-csr1000v'):
            r1 = self._console(model)
            text = r1.system.running_config().split('\n', 3)[3]
            other = Lab()
            other.add(model, 'R1')
            copy = Console(other, 'R1')
            self.assertEqual(copy.system.boot(text), [], model)
            self.assertEqual(_body(copy), _body(r1), model)


class LogTest(unittest.TestCase):
    """%OSPF-5-ADJCHG as R1 and R2 make and lose their adjacency on Gi0/0."""

    def setUp(self):
        self.lab = Lab()
        self.consoles = {}
        for number in (1, 2):
            name = f'R{number}'
            self.lab.add('cisco-2911', name)
            self.consoles[name] = console = Console(self.lab, name)
            console.type('enable', 'configure terminal', 'interface Loopback0',
                         f'ip address {number}.{number}.{number}.{number} 255.255.255.255',
                         'interface g0/0', f'ip address 10.0.12.{number} 255.255.255.0',
                         'no shutdown', 'router ospf 1',
                         'network 0.0.0.0 255.255.255.255 area 0', 'end')
        cable(self.lab, 'R1', 'GigabitEthernet0/0', 'R2', 'GigabitEthernet0/0')
        self.r1, self.r2 = self.consoles['R1'], self.consoles['R2']

    def _ospf_log(self, console: Console) -> list[str]:
        return [line.split(': ', 1)[1] for line in console.log() if '%OSPF' in line]

    def test_full_then_down(self):
        self.lab.run(60)
        self.assertEqual(self._ospf_log(self.r1), [
            '%OSPF-5-ADJCHG: Process 1, Nbr 2.2.2.2 on GigabitEthernet0/0 from LOADING to '
            'FULL, Loading Done'])
        self.r2.type('configure terminal', 'interface g0/0', 'shutdown')
        self.lab.run(5)
        self.assertEqual(self._ospf_log(self.r1), [
            '%OSPF-5-ADJCHG: Process 1, Nbr 2.2.2.2 on GigabitEthernet0/0 from FULL to DOWN, '
            'Neighbor Down: Interface down or detached'])

    def test_hellos_that_disagree_end_the_adjacency(self):
        self.lab.run(60)
        self.r2.log()
        self.r2.type('configure terminal', 'interface g0/0', 'ip ospf hello-interval 5')
        self.lab.run(60)
        self.assertEqual(self._ospf_log(self.r1), [
            '%OSPF-5-ADJCHG: Process 1, Nbr 2.2.2.2 on GigabitEthernet0/0 from LOADING to '
            'FULL, Loading Done',
            '%OSPF-5-ADJCHG: Process 1, Nbr 2.2.2.2 on GigabitEthernet0/0 from FULL to DOWN, '
            'Neighbor Down: Dead timer expired'])

    def test_detail_logs_every_state(self):
        self.r1.type('configure terminal', 'router ospf 1', 'log-adjacency-changes detail',
                     'end')
        self.lab.run(60)
        states = [line.split(' from ')[1].split(',')[0] for line in self._ospf_log(self.r1)]
        self.assertEqual(states, ['DOWN to INIT', 'INIT to 2WAY', '2WAY to EXSTART',
                                  'EXSTART to EXCHANGE', 'EXCHANGE to LOADING',
                                  'LOADING to FULL'])

    def test_no_log_adjacency_changes(self):
        self.r1.type('configure terminal', 'router ospf 1', 'no log-adjacency-changes', 'end')
        self.lab.run(60)
        self.assertEqual(self._ospf_log(self.r1), [])
        self.assertEqual(len(self._ospf_log(self.r2)), 1)

    def test_a_duplicate_router_id(self):
        self.r2.type('configure terminal', 'router ospf 1', 'router-id 1.1.1.1', 'end')
        self.lab.run(30)
        self.assertIn('%OSPF-4-DUP_RTRID_NBR: OSPF detected duplicate router-id 1.1.1.1 '
                      'from 10.0.12.2 on interface GigabitEthernet0/0', self._ospf_log(self.r1))


if __name__ == '__main__':
    unittest.main()
