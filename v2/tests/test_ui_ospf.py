"""OSPF in the simulation's words: each decision and each packet of two routers that become
neighbours, worded without a gap."""

import unittest
from ipaddress import IPv4Interface

from helpers import cable, router_port

from netlabs.devices.ospf.config import Network
from netlabs.engine.events import Hop, Note
from netlabs.lab import Lab
from netlabs.net.ospf import Hello
from netlabs.ui import explain


def _two_routers(lab: Lab, hello: int = 10):
    """R1 Gi0/0 10.0.12.1 - 10.0.12.2 Gi0/0 R2, both in area 0; R2's hellos every HELLO s."""
    for number in (1, 2):
        router = lab.add('cisco-2911', f'R{number}')
        router.add_loopback('Loopback0')
        router.set_address('Loopback0', IPv4Interface(f'{number}.{number}.{number}.{number}/32'))
        router_port(router, 'GigabitEthernet0/0', f'10.0.12.{number}/24')
        settings = router.ospf.add(1)
        settings.networks.append(Network.make(IPv4Interface('0.0.0.0/32').ip,
                                              IPv4Interface('255.255.255.255/32').ip,
                                              IPv4Interface('0.0.0.0/32').ip))
        if number == 2 and hello != 10:
            router.ospf.configure('GigabitEthernet0/0').hello = hello
        router.ospf.changed()
    cable(lab, 'R1', 'GigabitEthernet0/0', 'R2', 'GigabitEthernet0/0')


class OspfWordingTest(unittest.TestCase):

    def _heard(self, hello: int = 10, seconds: float = 60) -> list:
        lab = Lab()
        heard = []
        lab.fabric.listeners.append(heard.append)
        _two_routers(lab, hello)
        lab.run(seconds)
        return heard

    def test_an_adjacency_in_words(self):
        heard = self._heard()
        notes = [explain.note_text(event) for event in heard if isinstance(event, Note)]
        self.assertTrue(all('{' not in text for text in notes))
        self.assertIn('R1 (OSPF 1) : son voisin 2.2.2.2 (10.0.12.2, sur Gi0/0) passe de '
                      'LOADING à FULL : Loading Done.', notes)
        self.assertIn('R2 (OSPF 1) élit les routeurs désignés de Gi0/0 : DR 2.2.2.2, BDR '
                      '1.1.1.1.', notes)
        self.assertTrue(any(text.startswith('R1 (OSPF 1) annonce son LSA router 1.1.1.1')
                            for text in notes))
        kinds = set()
        for hop in (event for event in heard if isinstance(event, Hop)):
            if explain.protocol_of(hop) != 'OSPF':  # ARP, for the packets sent to one router
                continue
            summary = explain.summary(hop.frame)
            kinds.add(summary.split(' 10.0.12.')[0])
            self.assertIn('Protocole : 89 (OSPF)', explain.details(hop.frame))
        self.assertEqual(kinds, {'OSPF Hello', 'OSPF DB Description', 'OSPF LS Request',
                                 'OSPF LS Update', 'OSPF LS Acknowledge'})

    def test_a_hello_in_detail(self):
        hello = next(event for event in self._heard(seconds=1) if isinstance(event, Hop))
        self.assertIsInstance(hello.frame.payload.payload.body, Hello)
        self.assertEqual(explain.summary(hello.frame).split(', DR')[0],
                         f'OSPF Hello {hello.frame.payload.src} → 224.0.0.5, routeur '
                         f'{hello.frame.payload.payload.router}, area 0')
        lines = explain.details(hello.frame).split('\n')
        start = lines.index('OSPF')
        self.assertEqual(lines[start + 1:start + 3], ['  Version : 2', '  Type : 1 (Hello)'])
        self.assertIn('  Intervalle Hello : 10 s', lines)
        self.assertIn('  Intervalle Dead : 40 s', lines)

    def test_hellos_that_disagree_are_dropped(self):
        heard = self._heard(hello=5, seconds=30)
        drops = [event for event in heard
                 if isinstance(event, Note) and event.code in explain.DROPS]
        self.assertTrue(drops)
        self.assertIn('Il faut le même des deux côtés.', explain.note_text(drops[0]))
        self.assertIn('intervalle Hello', explain.note_text(drops[0]))


if __name__ == '__main__':
    unittest.main()
