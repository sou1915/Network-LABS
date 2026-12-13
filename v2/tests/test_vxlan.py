"""VXLAN between CSR1000V routers: service instances and bridge domains switch the PCs' frames,
and nve interfaces carry them to the other VTEPs in UDP datagrams to port 4789."""

import unittest

from helpers import Console, cable, pc, ping

from netlabs.engine.events import Hop, Note
from netlabs.lab import Lab
from netlabs.net.packets import VXLAN_PORT, Ipv4, Udp, Vxlan
from netlabs.ui import explain

VTEPS = {'R1': ('10.0.0.1', '1.1.1.1'), 'R2': ('10.0.0.2', '2.2.2.2'),
         'R3': ('10.0.0.3', '3.3.3.3')}  # name: (its g1 address, its Loopback0 address)


def vtep_lines(name: str, peers, vni: int = 6001) -> list[str]:
    """What the student types on NAME: PC traffic on g2, VXLAN to PEERS from Loopback0."""
    underlay, loopback = VTEPS[name]
    lines = ['enable', 'configure terminal',
             'interface Loopback0', f'ip address {loopback} 255.255.255.255',
             'interface GigabitEthernet1', f'ip address {underlay} 255.255.255.0', 'no shutdown',
             'interface GigabitEthernet2', 'no shutdown',
             'service instance 1 ethernet', 'encapsulation untagged',
             'bridge-domain 10', f'member vni {vni}', 'member GigabitEthernet2 service-instance 1',
             'interface nve1', 'no shutdown', 'source-interface Loopback0', f'member vni {vni}']
    lines += [f'ingress-replication {VTEPS[peer][1]}' for peer in peers]
    lines += [f'ip route {VTEPS[peer][1]} 255.255.255.255 {VTEPS[peer][0]}' for peer in peers]
    return lines + ['end']


def fabric(lab: Lab, names=('R1', 'R2')) -> dict[str, Console]:
    """One PC behind each CSR1000V's g2, all in 192.168.10.0/24; the routers' g1 on SW1, in
    10.0.0.0/24; VNI 6001 (bridge domain 10) between their loopbacks."""
    lab.add('cisco-2960', 'SW1')
    consoles = {}
    for index, name in enumerate(names, 1):
        lab.add('cisco-csr1000v', name)
        pc(lab, f'PC{index}', f'192.168.10.{index}/24')
        cable(lab, name, 'GigabitEthernet1', 'SW1', f'FastEthernet0/{index}')
        cable(lab, f'PC{index}', 'Ethernet', name, 'GigabitEthernet2')
        consoles[name] = Console(lab, name)
    for name in names:
        consoles[name].type(*vtep_lines(name, [peer for peer in names if peer != name]))
    lab.run(5)
    return consoles


def _body(console: Console) -> str:
    """The running-config without its header and its time stamps."""
    text = console.system.running_config()
    return text[text.index('\nversion '):]


class VxlanTest(unittest.TestCase):
    def setUp(self):
        self.lab = Lab()
        self.consoles = fabric(self.lab)
        self.r1, self.r2 = self.consoles['R1'], self.consoles['R2']
        self.pc1, self.pc2 = self.lab.devices['PC1'], self.lab.devices['PC2']
        self.notes, self.data, self.hops = [], [], []
        self.lab.fabric.listeners.append(self._heard)

    def _heard(self, event) -> None:
        if isinstance(event, Note):
            self.notes.append((event.device.name, event.code))
            self.data.append((event.device.name, event.code, event.data))
        elif isinstance(event, Hop):
            self.hops.append(event)

    def test_the_pcs_of_one_lan_ping_each_other_through_the_routers(self):
        self.assertEqual(ping(self.lab, self.pc1, '192.168.10.2'), '!!!!')
        self.assertEqual(ping(self.lab, self.pc2, '192.168.10.1'), '!!!!')

    def test_frames_cross_in_udp_4789_from_loopback_to_loopback(self):
        ping(self.lab, self.pc1, '192.168.10.2', count=1)
        outer = [hop.frame.payload for hop in self.hops if hop.sender.name == 'GigabitEthernet1'
                 and isinstance(hop.frame.payload, Ipv4)
                 and isinstance(hop.frame.payload.payload, Udp)]
        self.assertTrue(outer)
        for packet in outer:
            self.assertEqual(packet.payload.dport, VXLAN_PORT)
            self.assertIsInstance(packet.payload.payload, Vxlan)
            self.assertEqual(packet.payload.payload.vni, 6001)
            self.assertIn((str(packet.src), str(packet.dst)),
                          {('1.1.1.1', '2.2.2.2'), ('2.2.2.2', '1.1.1.1')})
            self.assertGreaterEqual(packet.payload.sport, 49152)
        inner = outer[0].payload.payload.frame
        self.assertEqual(inner.src, self.pc1.ports['Ethernet'].mac)

    def test_each_router_learns_where_the_pcs_are(self):
        ping(self.lab, self.pc1, '192.168.10.2', count=1)
        rows = self.r1.type('show bridge-domain 10').splitlines()
        pc1 = self.pc1.ports['Ethernet'].mac.cisco().upper()
        pc2 = self.pc2.ports['Ethernet'].mac.cisco().upper()
        self.assertIn(f'   0   {pc1} forward dynamic   300  GigabitEthernet2.EFP1', rows)
        self.assertIn(f'   0   {pc2} forward dynamic   300  nve1.VNI6001, VxLAN ', rows)
        self.assertIn(' ' * 45 + 'src: 1.1.1.1 dst: 2.2.2.2', rows)
        self.assertIn(('R1', 'bridge.learn'), self.notes)

    def test_a_learned_address_counts_down_and_ages_out(self):
        ping(self.lab, self.pc1, '192.168.10.2', count=1)
        self.lab.run(100)
        self.assertIn(' 200  nve1.VNI6001', self.r1.type('show bridge-domain 10'))
        self.lab.run(201)
        self.assertNotIn('nve1.VNI6001', self.r1.type('show bridge-domain 10'))

    def test_a_known_address_is_sent_to_its_vtep_only(self):
        ping(self.lab, self.pc1, '192.168.10.2', count=1)
        self.notes.clear()
        ping(self.lab, self.pc1, '192.168.10.2', count=1)
        self.assertIn(('R1', 'bridge.forward'), self.notes)
        self.assertNotIn(('R1', 'bridge.flood'), self.notes)

    def test_what_comes_from_a_vtep_is_not_sent_back_to_vteps(self):
        lab = Lab()
        fabric(lab, ('R1', 'R2', 'R3'))
        floods, sent = {}, []
        lab.fabric.listeners.append(lambda event: floods.setdefault(
            event.device.name, event.data['ports']) if isinstance(event, Note) and
            event.code == 'bridge.flood' else None)
        lab.fabric.listeners.append(lambda event: sent.append(event.device.name) if isinstance(
            event, Note) and event.code == 'vxlan.out' else None)
        self.assertEqual(ping(lab, lab.devices['PC1'], '192.168.10.3', count=1), '!')
        self.assertEqual(floods, {'R1': ['VTEP 2.2.2.2', 'VTEP 3.3.3.3'],  # PC1's ARP request
                                  'R2': ['GigabitEthernet2.EFP1'],
                                  'R3': ['GigabitEthernet2.EFP1']})
        self.assertNotIn('R2', sent)  # PC2 does not answer: R2 sends nothing back

    def test_a_shut_nve_carries_nothing(self):
        self.r1.type('configure terminal', 'interface nve1', 'shutdown', 'end')
        self.assertEqual(ping(self.lab, self.pc1, '192.168.10.2'), 'HHHH')  # no ARP reply
        self.assertIn(('R1', 'vxlan.down'), self.notes)
        self.assertIn('nve1       6001       N/A             Down ',
                      self.r1.type('show nve vni'))

    def test_without_its_source_interface_the_nve_cannot_send(self):
        self.r1.type('configure terminal', 'interface nve1', 'no source-interface', 'end')
        self.assertEqual(ping(self.lab, self.pc1, '192.168.10.2', count=1), 'H')
        self.assertIn(('R1', 'vxlan.no-source'), self.notes)

    def test_a_vni_the_router_does_not_have_is_dropped(self):
        self.r2.type('configure terminal', 'interface nve1', 'no member vni 6001',
                     'member vni 7001', 'ingress-replication 1.1.1.1', 'end')
        self.assertEqual(ping(self.lab, self.pc1, '192.168.10.2', count=1), 'H')
        self.assertIn(('R2', 'vxlan.unknown-vni'), self.notes)

    def test_a_service_instance_out_of_any_bridge_domain_takes_frames_to_nowhere(self):
        self.r1.type('configure terminal', 'bridge-domain 10',
                     'no member GigabitEthernet2 service-instance 1', 'end')
        self.assertEqual(ping(self.lab, self.pc1, '192.168.10.2', count=1), 'H')
        self.assertIn(('R1', 'bridge.no-domain'), self.notes)

    def test_detach_after_learning_blocks_the_request_itself(self):
        for node, mode, remove in [
            ('R2', 'bridge-domain 10', 'no member GigabitEthernet2 service-instance 1'),
            ('R1', 'interface nve1', 'no member vni 6001'),
            ('R1', 'bridge-domain 10', 'no member vni 6001'),
            ('R1', 'no interface nve1', 'end'),
        ]:
            with self.subTest(node=node, mode=mode):
                lab = Lab()
                consoles = fabric(lab)
                pc = lab.devices['PC1']
                self.assertEqual(ping(lab, pc, '192.168.10.2', count=1), '!')
                consoles[node].type('configure terminal', mode, remove, 'end')
                seen = []
                lab.fabric.listeners.append(seen.append)
                self.assertNotEqual(ping(lab, pc, '192.168.10.2', count=1), '!')
                self.assertFalse(any(isinstance(h, Hop) and h.receiver.device.name == 'PC2'
                                     for h in seen))

    def test_the_simulation_words_each_step(self):
        heard = []
        self.lab.fabric.listeners.append(heard.append)
        ping(self.lab, self.pc1, '192.168.10.2', count=1)
        texts = [explain.note_text(event) for event in heard if isinstance(event, Note)]
        self.assertTrue(all('{' not in text for text in texts))
        self.assertIn('R1 met la trame dans un paquet VXLAN (VNI 6001) pour le VTEP 2.2.2.2, '
                      'depuis 1.1.1.1 (UDP 4789).', texts)
        self.assertIn('R2 reçoit un paquet VXLAN du VTEP 1.1.1.1 (VNI 6001) : il en sort la '
                      'trame, pour le bridge-domain 10.', texts)
        tunnel = [event for event in heard
                  if isinstance(event, Hop) and explain.protocol_of(event) == 'VXLAN']
        self.assertEqual(explain.summary(tunnel[0].frame),
                         'VXLAN 1.1.1.1 → 2.2.2.2, VNI 6001 : '
                         'Qui a 192.168.10.2 ? Répondre à 192.168.10.1')
        details = explain.details(tunnel[0].frame)
        self.assertIn('  Port destination : 4789\n  Données : ', details)
        self.assertIn('\nVXLAN\n  VNI : 6001\nEthernet II\n  Destination : ff:ff:ff:ff:ff:ff '
                      '(diffusion)\n', details)
        self.assertEqual(details.count('Taille sur le câble'), 1)

    def test_show_nve_commands(self):
        self.assertEqual(self.r1.type('show nve vni'), '\n'.join([
            'Interface  VNI        Multicast-group VNI state  Mode  BD    cfg vrf'.ljust(90),
            'nve1       6001       N/A             Up         L2DP  10    CLI N/A'.ljust(90),
        ]))
        self.assertEqual(self.r1.type('show nve peers'), '\n'.join([
            'Interface  VNI      Type Peer-IP          Router-RMAC    eVNI     state flags '
            'UP time',
            'nve1       6001     L2DP 2.2.2.2              ----       -          --   -/-',
        ]))
        self.assertEqual(self.r1.type('show nve interface nve1'), '\n'.join([
            'Interface: nve1, State: Admin Up, Oper Up, Encapsulation: Vxlan,',
            'BGP host reachability: Disable, VxLAN dport: 4789',
            'VNI number: L3CP 0 L2CP 0 L2DP 1',
            'source-interface: Loopback0 (primary:1.1.1.1 vrf:0)',
        ]))

    def test_show_bridge_domain_before_any_traffic(self):
        self.assertEqual(self.r1.type('show bridge-domain'), '\n'.join([
            'Bridge-domain 10 (2 ports in all)',
            'State: UP                    Mac learning: Enabled',
            'Aging-Timer: 300 second(s)',
            'Maximum address limit: 65536',
            '    GigabitEthernet2 service instance 1',
            '    vni 6001',
            '   AED MAC address    Policy  Tag       Age  Pseudoport',
            '',
        ]))
        self.assertEqual(self.r1.type('show bridge-domain 20'), '')

    def test_the_running_config_reads_back_the_same(self):
        text = self.r1.system.running_config().split('\n', 3)[3]  # what is pasted back
        for block in ('bridge-domain 10 \n member vni 6001\n'
                      ' member GigabitEthernet2 service-instance 1\n!',
                      'interface GigabitEthernet2\n no ip address\n negotiation auto\n'
                      ' no mop enabled\n no mop sysid\n service instance 1 ethernet\n'
                      '  encapsulation untagged\n !\n!',
                      'interface nve1\n no ip address\n source-interface Loopback0\n'
                      ' member vni 6001\n  ingress-replication 2.2.2.2\n !\n'
                      ' no mop enabled\n no mop sysid\n!'):
            self.assertIn(block, text)
        self.assertLess(text.index('bridge-domain 10'), text.index('interface Loopback0'))
        lab = Lab()
        lab.add('cisco-csr1000v', 'R1')
        copy = Console(lab, 'R1')
        self.assertEqual(copy.system.boot(text), [])
        self.assertEqual(_body(copy), _body(self.r1))


class TaggedServiceInstanceTest(unittest.TestCase):
    """PC1 in VLAN 10 behind a switch whose trunk reaches R1's g2: R1's service instance takes
    the VLAN 10 frames and pops their tag; R2 hands them to PC2 untagged."""

    def test_the_tag_is_popped_then_put_back(self):
        lab = Lab()
        lab.add('cisco-2960', 'SW1')
        lab.add('cisco-2960', 'SW2')
        for index, name in enumerate(('R1', 'R2'), 1):
            lab.add('cisco-csr1000v', name)
            pc(lab, f'PC{index}', f'192.168.10.{index}/24')
            cable(lab, name, 'GigabitEthernet1', 'SW1', f'FastEthernet0/{index}')
        cable(lab, 'PC1', 'Ethernet', 'SW2', 'FastEthernet0/1')
        cable(lab, 'SW2', 'GigabitEthernet0/1', 'R1', 'GigabitEthernet2')
        cable(lab, 'PC2', 'Ethernet', 'R2', 'GigabitEthernet2')
        Console(lab, 'SW2').type('enable', 'configure terminal', 'interface fa0/1',
                                 'switchport mode access', 'switchport access vlan 10',
                                 'interface g0/1', 'switchport mode trunk', 'end')
        r1, r2 = Console(lab, 'R1'), Console(lab, 'R2')
        lines = vtep_lines('R1', ['R2'])
        at = lines.index('encapsulation untagged')
        lines[at:at + 1] = ['encapsulation dot1q 10', 'rewrite ingress tag pop 1 symmetric']
        r1.type(*lines)
        r2.type(*vtep_lines('R2', ['R1']))
        lab.run(5)
        tags = []
        lab.fabric.listeners.append(
            lambda event: tags.append((event.sender.name, event.frame.vlan))
            if isinstance(event, Hop) and event.sender.device.name in ('R1', 'R2')
            and event.sender.name == 'GigabitEthernet2' else None)
        self.assertEqual(ping(lab, lab.devices['PC1'], '192.168.10.2'), '!!!!')
        self.assertIn(('GigabitEthernet2', 10), tags)  # R1 puts the tag back toward SW2
        self.assertIn(('GigabitEthernet2', None), tags)  # R2 sends PC2 untagged frames
        self.assertIn('   0   ' + lab.devices['PC1'].ports['Ethernet'].mac.cisco().upper() +
                      ' forward dynamic   300  GigabitEthernet2.EFP1', r1.type(
                          'show bridge-domain 10'))


if __name__ == '__main__':
    unittest.main()
