"""The `show` commands of OSPF, laid out as IOS 15 and IOS XE 17 print them, on three routers
configured from their consoles: R1 - R2 in area 0, R2 - R3 in area 1, PC3 on R3's LAN."""

import unittest

from helpers import Console, cable, pc, ping

from netlabs.lab import Lab

PORTS = {'cisco-2911': ('GigabitEthernet0/0', 'GigabitEthernet0/1'),
         'cisco-csr1000v': ('GigabitEthernet1', 'GigabitEthernet2')}


def three_routers(model: str, seconds: float = 90) -> tuple[Lab, dict]:
    """R1 Lo0 1.1.1.1 - 10.0.12.0/24 - R2 Lo0 2.2.2.2 - 10.0.23.0/24 - R3 Lo0 3.3.3.3 -
    192.168.3.0/24 - PC3. R1 sends a default route; R2 is the border of area 1 (Gi0/1 by
    `ip ospf 1 area 1`); R3's LAN is passive. After SECONDS, {name: console}."""
    first, second = PORTS[model]
    lab = Lab()
    for name in ('R1', 'R2', 'R3'):
        lab.add(model, name)
    pc(lab, 'PC3', '192.168.3.10/24', '192.168.3.1')
    cable(lab, 'R1', first, 'R2', first)
    cable(lab, 'R2', second, 'R3', first)
    cable(lab, 'R3', second, 'PC3', 'Ethernet')
    consoles = {name: Console(lab, name) for name in ('R1', 'R2', 'R3')}
    lines = {
        'R1': ['interface Loopback0', 'ip address 1.1.1.1 255.255.255.255',
               f'interface {first}', 'ip address 10.0.12.1 255.255.255.0', 'no shutdown',
               'router ospf 1', 'network 10.0.12.0 0.0.0.255 area 0',
               'network 1.1.1.1 0.0.0.0 area 0', 'default-information originate always'],
        'R2': ['interface Loopback0', 'ip address 2.2.2.2 255.255.255.255',
               f'interface {first}', 'ip address 10.0.12.2 255.255.255.0', 'no shutdown',
               f'interface {second}', 'ip address 10.0.23.2 255.255.255.0', 'no shutdown',
               'ip ospf 1 area 1', 'router ospf 1', 'network 10.0.12.0 0.0.0.255 area 0',
               'passive-interface Loopback0', 'network 2.2.2.2 0.0.0.0 area 0'],
        'R3': ['interface Loopback0', 'ip address 3.3.3.3 255.255.255.255',
               f'interface {first}', 'ip address 10.0.23.3 255.255.255.0', 'no shutdown',
               f'interface {second}', 'ip address 192.168.3.1 255.255.255.0', 'no shutdown',
               'router ospf 1', 'network 0.0.0.0 255.255.255.255 area 1',
               f'passive-interface {second}'],
    }
    for name, console in consoles.items():
        console.type('enable', 'configure terminal', *lines[name], 'end')
    lab.run(seconds)
    return lab, consoles


class Ios15Test(unittest.TestCase):
    """The show commands of a Cisco 2911 (IOS 15.1)."""

    def setUp(self):
        self.lab, consoles = three_routers('cisco-2911')
        self.r1, self.r2, self.r3 = consoles['R1'], consoles['R2'], consoles['R3']

    def test_the_neighbors(self):
        self.assertEqual(self.r2.type('show ip ospf neighbor'), '\n'.join([
            '',
            'Neighbor ID     Pri   State           Dead Time   Address         Interface',
            '1.1.1.1           1   FULL/BDR        00:00:30    10.0.12.1       '
            'GigabitEthernet0/0',
            '3.3.3.3           1   FULL/DR         00:00:30    10.0.23.3       '
            'GigabitEthernet0/1',
        ]))
        self.assertEqual(self.r2.type('show ip ospf neighbor g0/1').splitlines()[2:],
                         ['3.3.3.3           1   FULL/DR         00:00:30    10.0.23.3       '
                          'GigabitEthernet0/1'])

    def test_a_neighbor_in_detail(self):
        self.assertEqual(self.r2.type('show ip ospf neighbor 3.3.3.3 detail'), '\n'.join([
            ' Neighbor 3.3.3.3, interface address 10.0.23.3',
            '    In the area 1 via interface GigabitEthernet0/1',
            '    Neighbor priority is 1, State is FULL, 6 state changes',
            '    DR is 10.0.23.3 BDR is 10.0.23.2',
            '    Options is 0x12 in Hello (E-bit, L-bit)',
            '    Options is 0x52 in DBD (E-bit, L-bit, O-bit)',
            '    LLS Options is 0x1 (LR)',
            '    Dead timer due in 00:00:30',
            '    Neighbor is up for 00:01:29',
        ]))

    def test_the_interfaces_in_brief(self):
        self.assertEqual(self.r2.type('show ip ospf interface brief'), '\n'.join([
            'Interface    PID   Area            IP Address/Mask    Cost  State Nbrs F/C',
            'Lo0          1     0               2.2.2.2/32         1     LOOP  0/0',
            'Gi0/0        1     0               10.0.12.2/24       1     DR    1/1',
            'Gi0/1        1     1               10.0.23.2/24       1     BDR   1/1',
        ]))

    def test_an_interface_enabled_by_ip_ospf(self):
        self.assertEqual(self.r2.type('show ip ospf interface GigabitEthernet0/1'), '\n'.join([
            'GigabitEthernet0/1 is up, line protocol is up ',
            '  Internet Address 10.0.23.2/24, Area 1, Attached via Interface Enable',
            '  Process ID 1, Router ID 2.2.2.2, Network Type BROADCAST, Cost: 1',
            '  Topology-MTID    Cost    Disabled    Shutdown      Topology Name',
            '        0           1         no          no            Base',
            '  Enabled by interface config, including secondary ip addresses',
            '  Transmit Delay is 1 sec, State BDR, Priority 1',
            '  Designated Router (ID) 3.3.3.3, Interface address 10.0.23.3',
            '  Backup Designated router (ID) 2.2.2.2, Interface address 10.0.23.2',
            '  Timer intervals configured, Hello 10, Dead 40, Wait 40, Retransmit 5',
            '    oob-resync timeout 40',
            '    Hello due in 00:00:09',
            '  Supports Link-local Signaling (LLS)',
            '  Cisco NSF helper support enabled',
            '  IETF NSF helper support enabled',
            '  Neighbor Count is 1, Adjacent neighbor count is 1 ',
            '    Adjacent with neighbor 3.3.3.3  (Designated Router)',
            '  Suppress hello for 0 neighbor(s)',
        ]))

    def test_a_passive_interface_and_a_loopback(self):
        shown = self.r3.type('show ip ospf interface').split('\n')
        start = shown.index('GigabitEthernet0/1 is up, line protocol is up ')
        self.assertEqual(shown[start + 1:start + 11], [
            '  Internet Address 192.168.3.1/24, Area 1, Attached via Network Statement',
            '  Process ID 1, Router ID 3.3.3.3, Network Type BROADCAST, Cost: 1',
            '  Topology-MTID    Cost    Disabled    Shutdown      Topology Name',
            '        0           1         no          no            Base',
            '  Transmit Delay is 1 sec, State DR, Priority 1',
            '  Designated Router (ID) 3.3.3.3, Interface address 192.168.3.1',
            '  No backup designated router on this network',
            '  Timer intervals configured, Hello 10, Dead 40, Wait 40, Retransmit 5',
            '    oob-resync timeout 40',
            '    No Hellos (Passive interface)',
        ])
        self.assertEqual(shown[:6], [
            'Loopback0 is up, line protocol is up ',
            '  Internet Address 3.3.3.3/32, Area 1, Attached via Network Statement',
            '  Process ID 1, Router ID 3.3.3.3, Network Type LOOPBACK, Cost: 1',
            '  Topology-MTID    Cost    Disabled    Shutdown      Topology Name',
            '        0           1         no          no            Base',
            '  Loopback interface is treated as a stub Host',
        ])

    def test_the_routes(self):
        shown = self.r3.type('show ip route').split('\n')
        self.assertEqual(shown[8:], [
            'Gateway of last resort is 10.0.23.2 to network 0.0.0.0',
            '',
            'O*E2  0.0.0.0/0 [110/1] via 10.0.23.2, 00:00:24, GigabitEthernet0/0',
            '      1.0.0.0/32 is subnetted, 1 subnets',
            'O IA     1.1.1.1 [110/3] via 10.0.23.2, 00:00:24, GigabitEthernet0/0',
            '      2.0.0.0/32 is subnetted, 1 subnets',
            'O IA     2.2.2.2 [110/2] via 10.0.23.2, 00:00:34, GigabitEthernet0/0',
            '      3.0.0.0/32 is subnetted, 1 subnets',
            'C        3.3.3.3 is directly connected, Loopback0',
            '      10.0.0.0/8 is variably subnetted, 3 subnets, 2 masks',
            'O IA     10.0.12.0/24 [110/2] via 10.0.23.2, 00:00:34, GigabitEthernet0/0',
            'C        10.0.23.0/24 is directly connected, GigabitEthernet0/0',
            'L        10.0.23.3/32 is directly connected, GigabitEthernet0/0',
            '      192.168.3.0/24 is variably subnetted, 2 subnets, 2 masks',
            'C        192.168.3.0/24 is directly connected, GigabitEthernet0/1',
            'L        192.168.3.1/32 is directly connected, GigabitEthernet0/1',
        ])
        ospf = self.r1.type('show ip route ospf').split('\n')
        self.assertEqual(ospf[8:], [
            'Gateway of last resort is not set',
            '',
            '      2.0.0.0/32 is subnetted, 1 subnets',
            'O        2.2.2.2 [110/2] via 10.0.12.2, 00:00:34, GigabitEthernet0/0',
            '      3.0.0.0/32 is subnetted, 1 subnets',
            'O IA     3.3.3.3 [110/3] via 10.0.12.2, 00:00:24, GigabitEthernet0/0',
            '      10.0.0.0/8 is variably subnetted, 3 subnets, 2 masks',
            'O IA     10.0.23.0/24 [110/2] via 10.0.12.2, 00:00:34, GigabitEthernet0/0',
            'O IA  192.168.3.0/24 [110/3] via 10.0.12.2, 00:00:24, GigabitEthernet0/0',
        ])

    def test_the_lan_reaches_the_other_areas(self):
        self.assertEqual(ping(self.lab, self.lab.devices['PC3'], '1.1.1.1'), '!!!!')

    def test_the_process(self):
        shown = self.r2.type('show ip ospf').split('\n')
        self.assertEqual(shown[:3], [' Routing Process "ospf 1" with ID 2.2.2.2',
                                     ' Start time: 00:00:00.000, Time elapsed: 00:01:30.000',
                                     ' Supports only single TOS(TOS0) routes'])
        self.assertIn(' It is an area border router', shown)
        self.assertIn(' Minimum LSA interval 5 secs', shown)
        self.assertIn(' Number of external LSA 1. Checksum Sum 0x001D91', shown)
        self.assertIn(' Number of areas in this router is 2. 2 normal 0 stub 0 nssa', shown)
        start = shown.index('    Area BACKBONE(0)')
        self.assertEqual(shown[start + 1:start + 6], [
            '        Number of interfaces in this area is 2 (1 loopback)',
            '\tArea has no authentication',
            '\tSPF algorithm last executed 00:00:24.999 ago',
            '\tSPF algorithm executed 5 times',
            '\tArea ranges are',
        ])
        self.assertIn('    Area 1', shown)
        self.assertEqual(self.r2.type('show ip ospf 2'), '')  # no such process

    def test_the_database(self):
        shown = self.r2.type('show ip ospf database').split('\n')
        self.assertEqual(shown[:9], [
            '',
            '            OSPF Router with ID (2.2.2.2) (Process ID 1)',
            '',
            '\t\tRouter Link States (Area 0)',
            '',
            'Link ID         ADV Router      Age         Seq#       Checksum Link count',
            '1.1.1.1         1.1.1.1         50          0x80000002 0x005D86 2',
            '2.2.2.2         2.2.2.2         49          0x80000002 0x004A8D 2',
            '',
        ])
        self.assertEqual(shown[-5:], [
            '',
            '\t\tType-5 AS External Link States',
            '',
            'Link ID         ADV Router      Age         Seq#       Checksum Tag',
            '0.0.0.0         1.1.1.1         90          0x80000001 0x001D91 1',
        ])
        self.assertIn('1.1.1.1         2.2.2.2         34          0x80000001 0x001B14', shown)

    def test_an_external_lsa_in_detail(self):
        self.assertEqual(self.r3.type('show ip ospf database external').split('\n')[3:], [
            '\t\tType-5 AS External Link States',
            '',
            '  LS age: 91',
            '  Options: (No TOS-capability, DC, Upward)',
            '  LS Type: AS External Link',
            '  Link State ID: 0.0.0.0 (External Network Number )',
            '  Advertising Router: 1.1.1.1',
            '  LS Seq Number: 80000001',
            '  Checksum: 0x1D91',
            '  Length: 36',
            '  Network Mask: /0',
            '\tMetric Type: 2 (Larger than any link state path)',
            '\tMTID: 0',
            '\tMetric: 1',
            '\tForward Address: 0.0.0.0',
            '\tExternal Route Tag: 1',
            '',
        ])

    def test_a_border_router_lsa_in_detail(self):
        shown = self.r3.type('show ip ospf database router 2.2.2.2').split('\n')
        self.assertEqual(shown[13:], [
            '  Area Border Router',
            '  Number of Links: 1',
            '',
            '    Link connected to: a Transit Network',
            '     (Link ID) Designated Router address: 10.0.23.3',
            '     (Link Data) Router Interface address: 10.0.23.2',
            '      Number of MTID metrics: 0',
            '       TOS 0 Metrics: 1',
            '',
            '',
        ])

    def test_the_border_routers(self):
        self.assertEqual(self.r3.type('show ip ospf border-routers').split('\n'), [
            '',
            '            OSPF Router with ID (3.3.3.3) (Process ID 1)',
            '',
            '',
            '\t\tBase Topology (MTID 0)',
            '',
            'Internal Router Routing Table',
            'Codes: i - Intra-area route, I - Inter-area route',
            '',
            'I 1.1.1.1 [2] via 10.0.23.2, GigabitEthernet0/0, ASBR, Area 1, SPF 4',
            'i 2.2.2.2 [1] via 10.0.23.2, GigabitEthernet0/0, ABR, Area 1, SPF 4',
        ])

    def test_the_protocols(self):
        self.assertEqual(self.r3.type('show ip protocols').split('\n'), [
            '*** IP Routing is NSF aware ***',
            '',
            'Routing Protocol is "ospf 1"',
            '  Outgoing update filter list for all interfaces is not set',
            '  Incoming update filter list for all interfaces is not set',
            '  Router ID 3.3.3.3',
            '  Number of areas in this router is 1. 1 normal 0 stub 0 nssa',
            '  Maximum path: 4',
            '  Routing for Networks:',
            '    0.0.0.0 255.255.255.255 area 1',
            '  Passive Interface(s):',
            '    GigabitEthernet0/1',
            '  Routing Information Sources:',
            '    Gateway         Distance      Last Update',
            '    1.1.1.1              110      00:00:24',
            '    2.2.2.2              110      00:00:24',
            '  Distance: (default is 110)',
            '',
        ])


class IosXeTest(unittest.TestCase):
    """What a CSR 1000v (IOS XE 17.3) prints otherwise."""

    def setUp(self):
        self.lab, consoles = three_routers('cisco-csr1000v')
        self.r2 = consoles['R2']

    def test_the_process(self):
        shown = self.r2.type('show ip ospf').split('\n')
        for line in (' Supports Database Exchange Summary List Optimization (RFC 5243)',
                     ' Initial SPF schedule delay 50 msecs',
                     ' Initial LSA throttle delay 50 msecs',
                     ' Minimum hold time for LSA throttle 200 msecs',
                     ' Maximum wait time for LSA throttle 5000 msecs',
                     ' Minimum LSA arrival 100 msecs',
                     ' EXCHANGE/LOADING adjacency limit: initial 300, process maximum 300'):
            self.assertIn(line, shown)
        self.assertNotIn(' Minimum LSA interval 5 secs', shown)

    def test_an_interface(self):
        shown = self.r2.type('show ip ospf interface GigabitEthernet2').split('\n')
        self.assertEqual(shown[:3], ['GigabitEthernet2 is up, line protocol is up ',
                                     '  Internet Address 10.0.23.2/24, Interface ID 8, Area 1',
                                     '  Attached via Interface Enable'])
        self.assertEqual(shown[-6:-3], [
            '  Can be protected by per-prefix Loop-Free FastReroute',
            '  Can be used for per-prefix Loop-Free FastReroute repair paths',
            '  Not Protected by per-prefix TI-LFA',
        ])
        self.assertEqual(self.r2.type('show ip ospf interface brief').split('\n')[1:], [
            'Lo0          1     0               2.2.2.2/32         1     LOOP  0/0',
            'Gi1          1     0               10.0.12.2/24       1     DR    1/1',
            'Gi2          1     1               10.0.23.2/24       1     BDR   1/1',
        ])

    def test_the_protocols_and_routes(self):
        shown = self.r2.type('show ip protocols').split('\n')
        self.assertEqual(shown[2:4], ['Routing Protocol is "application"',
                                      '  Sending updates every 0 seconds'])
        self.assertIn('Routing Protocol is "ospf 1"', shown)
        routes = self.r2.type('show ip route ospf').split('\n')
        self.assertEqual(routes[-6:], [
            'O*E2  0.0.0.0/0 [110/1] via 10.0.12.1, 00:00:44, GigabitEthernet1',
            '      1.0.0.0/32 is subnetted, 1 subnets',
            'O        1.1.1.1 [110/2] via 10.0.12.1, 00:00:44, GigabitEthernet1',
            '      3.0.0.0/32 is subnetted, 1 subnets',
            'O        3.3.3.3 [110/2] via 10.0.23.3, 00:00:44, GigabitEthernet2',
            'O     192.168.3.0/24 [110/2] via 10.0.23.3, 00:00:44, GigabitEthernet2',
        ])


if __name__ == '__main__':
    unittest.main()
