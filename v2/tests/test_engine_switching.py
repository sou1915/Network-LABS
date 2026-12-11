"""Layer 2: MAC learning, VLANs, trunks and DTP, VLAN interfaces, loops."""

import unittest
from ipaddress import IPv4Interface

from helpers import cable, ip, pc, ping

from netlabs.lab import Lab


class SwitchingTest(unittest.TestCase):
    def setUp(self):
        self.lab = Lab()
        self.switch = self.lab.add('cisco-2960', 'SW1')
        self.pc1 = pc(self.lab, 'PC1', '10.0.0.1/24')
        self.pc2 = pc(self.lab, 'PC2', '10.0.0.2/24')
        cable(self.lab, 'PC1', 'Ethernet', 'SW1', 'FastEthernet0/1')
        cable(self.lab, 'PC2', 'Ethernet', 'SW1', 'FastEthernet0/2')

    def test_two_pcs_on_a_switch_answer_every_echo(self):
        # A PC holds its packet while ARP resolves, so no echo is lost.
        self.assertEqual(ping(self.lab, self.pc1, '10.0.0.2', count=4), '!!!!')

    def test_the_switch_learns_where_each_address_is(self):
        ping(self.lab, self.pc1, '10.0.0.2', count=1)
        table = {mac: entry.port for (vlan, mac), entry in self.switch.mac_table.items()}
        self.assertEqual(table[self.pc1.nic.mac], 'FastEthernet0/1')
        self.assertEqual(table[self.pc2.nic.mac], 'FastEthernet0/2')

    def test_each_pc_learns_the_others_address_by_arp(self):
        ping(self.lab, self.pc1, '10.0.0.2', count=1)
        self.assertEqual(self.pc1.stack.arp.resolved(ip('10.0.0.2')), self.pc2.nic.mac)
        self.assertEqual(self.pc2.stack.arp.resolved(ip('10.0.0.1')), self.pc1.nic.mac)

    def test_pcs_in_different_vlans_do_not_reach_each_other(self):
        self.switch.add_vlan(10)
        self.switch.set_switchport('FastEthernet0/2', mode='access', access_vlan=10)
        self.assertEqual(ping(self.lab, self.pc1, '10.0.0.2', count=2), 'HH')

    def test_an_access_port_in_a_vlan_that_does_not_exist_forwards_nothing(self):
        self.switch.set_switchport('FastEthernet0/1', mode='access', access_vlan=30)
        self.switch.set_switchport('FastEthernet0/2', mode='access', access_vlan=30)
        self.assertEqual(ping(self.lab, self.pc1, '10.0.0.2', count=1), 'H')
        self.switch.add_vlan(30)
        self.assertEqual(ping(self.lab, self.pc1, '10.0.0.2', count=1), '!')

    def test_a_shut_down_port_stops_the_traffic(self):
        self.switch.ports['FastEthernet0/2'].shutdown = True
        self.assertFalse(self.pc2.nic.is_up)
        self.assertEqual(ping(self.lab, self.pc1, '10.0.0.2', count=1), 'H')

    def test_the_vlan_interface_answers_once_up(self):
        self.switch.set_svi_address(1, IPv4Interface('10.0.0.254/24'))
        self.assertEqual(ping(self.lab, self.pc1, '10.0.0.254', count=1), 'H')  # still shut down
        self.switch.svi_shutdown[1] = False
        self.assertEqual(ping(self.lab, self.pc1, '10.0.0.254', count=2), '!!')

    def test_a_loop_of_switches_does_not_hang_the_lab(self):
        lab = self.lab
        lab.add('cisco-2960', 'SW2')
        lab.add('cisco-2960', 'SW3')
        cable(lab, 'SW1', 'GigabitEthernet0/1', 'SW2', 'GigabitEthernet0/1')
        cable(lab, 'SW2', 'GigabitEthernet0/2', 'SW3', 'GigabitEthernet0/1')
        cable(lab, 'SW3', 'GigabitEthernet0/2', 'SW1', 'GigabitEthernet0/2')
        notes = []
        lab.fabric.listeners.append(lambda event: notes.append(getattr(event, 'code', None)))
        self.assertEqual(ping(lab, self.pc1, '10.0.0.2', count=2), '!!')
        self.assertIn('switch.loop', notes)


class TrunkTest(unittest.TestCase):
    """PC1 (VLAN 10) - SW1 = trunk = SW2 - PC2 (VLAN 10)."""

    def setUp(self):
        lab = self.lab = Lab()
        self.sw1 = lab.add('cisco-2960', 'SW1')
        self.sw2 = lab.add('cisco-2960', 'SW2')
        self.pc1 = pc(lab, 'PC1', '10.0.10.1/24')
        pc(lab, 'PC2', '10.0.10.2/24')
        cable(lab, 'PC1', 'Ethernet', 'SW1', 'FastEthernet0/1')
        cable(lab, 'PC2', 'Ethernet', 'SW2', 'FastEthernet0/1')
        cable(lab, 'SW1', 'GigabitEthernet0/1', 'SW2', 'GigabitEthernet0/1')
        for switch in (self.sw1, self.sw2):
            switch.add_vlan(10)
            switch.set_switchport('FastEthernet0/1', mode='access', access_vlan=10)

    def test_two_dynamic_auto_ports_stay_access(self):
        self.assertEqual(self.sw1.mode('GigabitEthernet0/1'), 'access')
        self.assertEqual(ping(self.lab, self.pc1, '10.0.10.2', count=1), 'H')

    def test_one_side_trunk_makes_the_other_trunk_by_dtp(self):
        self.sw1.set_switchport('GigabitEthernet0/1', mode='trunk')
        self.assertEqual(self.sw2.mode('GigabitEthernet0/1'), 'trunk')
        self.assertEqual(ping(self.lab, self.pc1, '10.0.10.2', count=2), '!!')

    def test_nonegotiate_keeps_the_dynamic_side_access(self):
        self.sw1.set_switchport('GigabitEthernet0/1', mode='trunk', nonegotiate=True)
        self.assertEqual(self.sw2.mode('GigabitEthernet0/1'), 'access')

    def test_a_vlan_left_out_of_the_allowed_list_does_not_cross(self):
        for switch in (self.sw1, self.sw2):
            switch.set_switchport('GigabitEthernet0/1', mode='trunk', allowed=frozenset({1, 20}))
        self.assertEqual(ping(self.lab, self.pc1, '10.0.10.2', count=1), 'H')

    def test_frames_cross_the_trunk_tagged(self):
        self.sw1.set_switchport('GigabitEthernet0/1', mode='trunk')
        tags = []
        self.lab.fabric.listeners.append(
            lambda event: tags.append(event.frame.vlan) if hasattr(event, 'frame') and
            event.sender.name == 'GigabitEthernet0/1' else None)
        ping(self.lab, self.pc1, '10.0.10.2', count=1)
        self.assertTrue(tags)
        self.assertEqual(set(tags), {10})


class MacAddressTest(unittest.TestCase):
    def test_brands_do_not_share_serial_numbers(self):
        lab = Lab()
        router, pc1 = lab.add('cisco-2911', 'R1'), lab.add('pc', 'PC1')
        serials = {mac.value & 0xFFFFFF for mac in router.macs() + pc1.macs()}
        self.assertEqual(len(serials), len(router.macs()) + 1)


if __name__ == '__main__':
    unittest.main()
