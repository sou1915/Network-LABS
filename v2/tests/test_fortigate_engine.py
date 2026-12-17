"""A FortiGate's firewall: forwarding needs a policy (implicit deny), a policy with NAT hides
the LAN behind the outgoing interface, replies ride the session, and the FortiGate answers a
ping only on an interface whose allowaccess has ping."""

import unittest
from ipaddress import IPv4Interface, IPv4Network

from helpers import cable, ip, pc, ping, router_port, trace

from netlabs.devices.firewall import Address, Policy, Service
from netlabs.devices.fortigate import StaticEntry
from netlabs.devices.routing import StaticRoute
from netlabs.engine.events import Note
from netlabs.lab import Lab


def wan(lab: Lab):
    """PC1 - FGT1 (port2 LAN, port1 WAN) - R1 - PC2. R1 has no route to the LAN."""
    pc(lab, 'PC1', '192.168.1.10/24', '192.168.1.99')
    fgt = lab.add('fortigate-vm', 'FGT1')
    r1 = lab.add('cisco-2911', 'R1')
    pc(lab, 'PC2', '10.2.2.10/24', '10.2.2.1')
    cable(lab, 'PC1', 'Ethernet', 'FGT1', 'port2')
    cable(lab, 'FGT1', 'port1', 'R1', 'GigabitEthernet0/0')
    cable(lab, 'R1', 'GigabitEthernet0/1', 'PC2', 'Ethernet')
    router_port(r1, 'GigabitEthernet0/0', '203.0.113.1/24')
    router_port(r1, 'GigabitEthernet0/1', '10.2.2.1/24')
    fgt.set_address('port1', IPv4Interface('203.0.113.2/24'))
    fgt.set_address('port2', IPv4Interface('192.168.1.99/24'))
    fgt.set_routes([StaticEntry(1, gateway=ip('203.0.113.1'), device='port1')])
    return fgt


def allow(fgt, nat: bool = True, service: str = 'ALL', **fields) -> Policy:
    policy = Policy(1, srcintf=['port2'], dstintf=['port1'], srcaddr=['all'],
                    dstaddr=['all'], service=[service], schedule='always', action='accept',
                    nat=nat, **fields)
    fgt.firewall.objects.policies.append(policy)
    return policy


class FirewallTest(unittest.TestCase):
    def setUp(self) -> None:
        self.lab = Lab()
        self.fgt = wan(self.lab)
        self.notes = []
        self.lab.fabric.listeners.append(
            lambda event: self.notes.append(event.code) if isinstance(event, Note) else None)
        self.lab.run(2)

    def test_no_policy_is_an_implicit_deny(self) -> None:
        self.assertEqual(ping(self.lab, self.lab.devices['PC1'], '10.2.2.10'), '....')
        self.assertIn('fw.deny', self.notes)
        self.assertEqual(self.fgt.firewall.live(), [])

    def test_a_nat_policy_hides_the_lan(self) -> None:
        allow(self.fgt)
        marks = ping(self.lab, self.lab.devices['PC1'], '10.2.2.10')
        self.assertTrue(marks.endswith('!!!'), marks)  # R1 drops the first while it ARPs
        self.assertIn('fw.accept', self.notes)
        session, = [s for s in self.fgt.firewall.live() if s.proto == 1]
        self.assertEqual(session.src, ip('192.168.1.10'))
        self.assertEqual(session.nat_ip, ip('203.0.113.2'))
        self.assertEqual(session.policy, 1)
        self.assertEqual(self.fgt.firewall.objects.policy(1).hits, 1)

    def test_without_nat_the_far_side_needs_a_route_back(self) -> None:
        allow(self.fgt, nat=False)
        self.assertEqual(ping(self.lab, self.lab.devices['PC1'], '10.2.2.10'), '....')
        self.assertIn('fw.accept', self.notes)

    def test_a_reply_needs_no_policy_but_a_new_flow_back_does(self) -> None:
        allow(self.fgt)
        ping(self.lab, self.lab.devices['PC1'], '10.2.2.10')
        self.notes.clear()
        r1 = self.lab.devices['R1']
        r1.stack.statics.append(StaticRoute(IPv4Network('192.168.1.0/24'), ip('203.0.113.2')))
        r1.stack.changed()
        self.assertEqual(ping(self.lab, self.lab.devices['PC2'], '192.168.1.10'), '....')
        self.assertIn('fw.deny', self.notes)

    def test_the_service_must_admit_the_packet(self) -> None:
        allow(self.fgt, service='DNS')
        self.assertEqual(ping(self.lab, self.lab.devices['PC1'], '10.2.2.10'), '....')
        self.assertIn('fw.deny', self.notes)

    def test_the_address_must_hold_the_source(self) -> None:
        objects = self.fgt.firewall.objects
        objects.addresses['OTHER'] = Address('OTHER', subnet=IPv4Network('192.168.9.0/24'))
        policy = allow(self.fgt)
        policy.srcaddr = ['OTHER']
        self.assertEqual(ping(self.lab, self.lab.devices['PC1'], '10.2.2.10'), '....')
        policy.srcaddr = ['all']
        self.assertTrue(ping(self.lab, self.lab.devices['PC1'], '10.2.2.10').endswith('!!'))

    def test_a_deny_policy_and_a_disabled_one(self) -> None:
        policy = allow(self.fgt)
        policy.action = 'deny'
        self.assertEqual(ping(self.lab, self.lab.devices['PC1'], '10.2.2.10'), '....')
        policy.action = 'accept'
        policy.status = 'disable'
        self.assertEqual(ping(self.lab, self.lab.devices['PC1'], '10.2.2.10'), '....')

    def test_policies_match_in_table_order(self) -> None:
        objects = self.fgt.firewall.objects
        objects.services['ONLY-ICMP'] = Service('ONLY-ICMP', protocol='ICMP')
        first = allow(self.fgt, service='ONLY-ICMP')
        first.action = 'deny'
        second = allow(self.fgt)
        second.policyid = 2
        self.assertEqual(ping(self.lab, self.lab.devices['PC1'], '10.2.2.10'), '....')
        objects.policies.reverse()  # move 2 before 1
        self.assertTrue(ping(self.lab, self.lab.devices['PC1'], '10.2.2.10').endswith('!!'))

    def test_traceroute_goes_through_with_nat(self) -> None:
        allow(self.fgt)
        hops = trace(self.lab, self.lab.devices['PC1'], '10.2.2.10')
        self.assertEqual(hops, ['192.168.1.99', '203.0.113.1', '10.2.2.10'])

    def test_ping_to_the_fortigate_needs_allowaccess(self) -> None:
        pc1 = self.lab.devices['PC1']
        self.assertEqual(ping(self.lab, pc1, '192.168.1.99'), '....')
        self.assertIn('fw.local-deny', self.notes)
        self.fgt.firewall.allowaccess['port2'] = ('ping',)
        self.assertEqual(ping(self.lab, pc1, '192.168.1.99'), '!!!!')

    def test_the_far_interface_does_not_answer_from_the_lan(self) -> None:
        self.fgt.firewall.allowaccess['port1'] = ('ping',)
        self.fgt.firewall.allowaccess['port2'] = ('ping',)
        self.assertEqual(ping(self.lab, self.lab.devices['PC1'], '203.0.113.2'), '....')

    def test_the_fortigate_pings_out_without_a_policy(self) -> None:
        self.assertEqual(ping(self.lab, self.fgt, '203.0.113.1', count=3), '!!!')

    def test_clearing_the_sessions(self) -> None:
        allow(self.fgt)
        ping(self.lab, self.lab.devices['PC1'], '10.2.2.10')
        self.assertTrue(self.fgt.firewall.live())
        self.fgt.firewall.clear()
        self.assertEqual(self.fgt.firewall.live(), [])

    def test_a_down_port_drops_everything(self) -> None:
        allow(self.fgt)
        self.fgt.set_status('port2', 'down')  # the PC's ARP for its gateway goes unanswered
        self.assertEqual(ping(self.lab, self.lab.devices['PC1'], '10.2.2.10'), 'HHHH')

    def test_factory_reset(self) -> None:
        allow(self.fgt)
        self.fgt.factory_reset()
        self.assertEqual(self.fgt.firewall.objects.policies, [])
        self.assertIsNone(self.fgt.stack.interfaces['port1'].address)


if __name__ == '__main__':
    unittest.main()
