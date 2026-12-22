"""The parts of the workbench that need no screen: wording, pictures, the PC form, stepping."""

from __future__ import annotations

import os
import struct
import tempfile
import unittest
import zlib
from ipaddress import IPv4Address, IPv4Interface, IPv4Network
from pathlib import Path
from unittest import mock

from helpers import cable, pc, two_lans

from netlabs.devices.apps import Ping, Traceroute
from netlabs.devices.catalogue import MODELS
from netlabs.engine.events import Hop, Note
from netlabs.lab import Lab
from netlabs.net import pcap, wire
from netlabs.net.mac import Mac
from netlabs.net.packets import protocol_name
from netlabs.ui import art, explain, icons, preferences
from netlabs.ui.pc_settings import FormError, classful_mask, read_settings

# What each decision carries, as the engine sends it.
SAMPLE_DATA = {
    'arp.request': {'target': IPv4Address('10.0.0.2'), 'interface': 'GigabitEthernet0/0'},
    'arp.reply': {'ip': IPv4Address('10.0.0.2'), 'to': IPv4Address('10.0.0.1'),
                  'proxy': False},
    'arp.proxy': None,
    'arp.learn': {'ip': IPv4Address('10.0.0.2'), 'mac': Mac(0xE04C000001),
                  'interface': 'Ethernet'},
    'arp.drop': {'target': IPv4Address('10.0.0.2'), 'dst': IPv4Address('10.0.0.2')},
    'arp.failed': {'target': IPv4Address('10.0.0.2')},
    'ip.forward': {'dst': IPv4Address('10.0.1.2'), 'network': '10.0.1.0/24',
                   'interface': 'GigabitEthernet0/1', 'next_hop': None},
    'ip.no-route': {'dst': IPv4Address('10.9.9.9')},
    'ip.not-mine': {'dst': IPv4Address('10.9.9.9')},
    'ip.no-address': {'dst': IPv4Address('10.0.0.2'), 'interface': 'GigabitEthernet0/0'},
    'ip.ttl-expired': {'dst': IPv4Address('10.9.9.9')},
    'icmp.echo-reply': {'to': IPv4Address('10.0.0.1')},
    'icmp.error': {'kind': 3, 'code': 1, 'to': IPv4Address('10.0.0.1')},
    'icmp.rate-limited': {'dst': IPv4Address('10.0.0.1')},
    'switch.learn': {'mac': Mac(0xE04C000001), 'vlan': 1, 'port': 'FastEthernet0/1'},
    'switch.forward': {'port': 'FastEthernet0/2', 'dst': Mac(0xE04C000002)},
    'switch.flood': {'vlan': 1, 'ports': ['FastEthernet0/2'], 'dst': Mac(0xE04C000002)},
    'switch.broadcast': None,
    'switch.filter': {'port': 'FastEthernet0/1'},
    'switch.loop': {'port': 'FastEthernet0/1'},
    'switch.wrong-vlan': {'port': 'FastEthernet0/1', 'vlan': 20},
    'router.no-interface': {'port': 'GigabitEthernet0/0', 'vlan': 30},
    'nic.tagged': {'vlan': 10},
    'nic.not-mine': {'dst': Mac(0xE04C000009)},
    'port.up': {'port': 'Ethernet', 'admin': False},
    'port.down': {'port': 'Ethernet', 'admin': False},
    'dhcp.received': {'message': 'DHCPDISCOVER', 'client': Mac(0xE04C000001),
                      'interface': 'GigabitEthernet0/0'},
    'dhcp.no-pool': {'interface': 'GigabitEthernet0/0', 'network': IPv4Network('10.0.0.0/24')},
    'dhcp.ping': {'ip': IPv4Address('10.0.0.11')},
    'dhcp.conflict': {'ip': IPv4Address('10.0.0.11')},
    'dhcp.exhausted': {'pool': 'LAN'},
    'dhcp.sent': {'message': 'DHCPOFFER', 'client': Mac(0xE04C000001),
                  'ip': IPv4Address('10.0.0.11')},
    'dhcp.released': {'ip': IPv4Address('10.0.0.11')},
    'dhcp.expired': {'ip': IPv4Address('10.0.0.11')},
    'dhcp.bound': {'ip': IPv4Address('10.0.0.11'), 'server': IPv4Address('10.0.0.1')},
    'dhcp.no-answer': {},
    'dhcp.refused': {},
    'dhcp.lease-ended': {},
    'nat.out': {'local': IPv4Address('192.168.1.10'), 'translated': IPv4Address('203.0.113.2')},
    'nat.in': {'translated': IPv4Address('203.0.113.2'), 'local': IPv4Address('192.168.1.10')},
    'nat.exhausted': {'local': IPv4Address('192.168.1.12'), 'pool': 'PUBLIC'},
    'nat.no-pool': {'pool': 'PUBLIC'},
    'nat.no-address': {'interface': 'GigabitEthernet0/1'},
    'ip.loopback': {'dst': IPv4Address('172.16.1.5'), 'interface': 'Loopback1'},
    'acl.deny': {'acl': '101', 'interface': 'GigabitEthernet0/0', 'direction': 'in',
                 'src': IPv4Address('192.168.1.10'), 'dst': IPv4Address('192.168.2.10')},
    'fw.accept': {'policy': 1, 'src': IPv4Address('192.168.1.10'),
                  'dst': IPv4Address('10.2.2.10'), 'nat': IPv4Address('203.0.113.2'),
                  'inbound': 'port2', 'outbound': 'port1'},
    'fw.deny': {'policy': 0, 'src': IPv4Address('192.168.1.10'),
                'dst': IPv4Address('10.2.2.10')},
    'fw.no-session': {'src': IPv4Address('192.168.1.10'), 'dst': IPv4Address('10.2.2.10')},
    'fw.local-deny': {'interface': 'port2', 'dst': IPv4Address('192.168.1.99'),
                      'owner': 'port2', 'service': 'ping', 'port': None},
    'bridge.learn': {'mac': Mac(0xE04C000001), 'domain': 10, 'where': 'GigabitEthernet2.EFP1'},
    'bridge.forward': {'dst': Mac(0xE04C000002), 'where': 'VTEP 2.2.2.2 (VNI 6001)'},
    'bridge.flood': {'dst': Mac(0xE04C000002), 'domain': 10, 'ports': ['VTEP 2.2.2.2']},
    'bridge.broadcast': None,
    'bridge.filter': {'where': 'GigabitEthernet2.EFP1', 'vtep': False},
    'bridge.split-horizon': None,
    'bridge.no-domain': {'port': 'GigabitEthernet2', 'number': 1},
    'vxlan.out': {'vni': 6001, 'peer': IPv4Address('2.2.2.2'), 'src': IPv4Address('1.1.1.1')},
    'vxlan.in': {'vni': 6001, 'peer': IPv4Address('1.1.1.1'), 'domain': 10},
    'vxlan.down': {'nve': 'nve1'},
    'vxlan.no-source': {'nve': 'nve1', 'interface': 'Loopback0'},
    'vxlan.not-source': {'dst': IPv4Address('9.9.9.9')},
    'vxlan.unknown-vni': {'vni': 7001, 'src': IPv4Address('1.1.1.1')},
    'ospf.adjacency': {'process': 1, 'neighbor': IPv4Address('2.2.2.2'), 'logged': True,
                       'address': IPv4Address('10.0.12.2'), 'interface': 'GigabitEthernet0/0',
                       'old': 'LOADING', 'new': 'FULL', 'reason': 'Loading Done'},
    'ospf.dr': {'process': 1, 'interface': 'GigabitEthernet0/0', 'dr': IPv4Address('2.2.2.2'),
                'bdr': IPv4Address('0.0.0.0')},
    'ospf.mismatch': {'process': 1, 'interface': 'GigabitEthernet0/0', 'what': 'hello',
                      'router': IPv4Address('2.2.2.2'), 'source': IPv4Address('10.0.12.2'),
                      'theirs': 5, 'mine': 10},
    'ospf.wrong-area': {'process': 1, 'interface': 'GigabitEthernet0/0',
                        'source': IPv4Address('10.0.12.2'), 'area': IPv4Address('0.0.0.1'),
                        'mine': IPv4Address('0.0.0.0')},
    'ospf.duplicate-id': {'process': 1, 'interface': 'GigabitEthernet0/0',
                          'source': IPv4Address('10.0.12.2'), 'router': IPv4Address('1.1.1.1')},
    'ospf.no-router-id': {'process': 1},
    'ospf.spf': {'process': 1, 'routes': 4},
    'ospf.originate': {'process': 1, 'kind': 1, 'id': IPv4Address('1.1.1.1'),
                       'seq': 0x80000001},
    'ospf.flush': {'process': 1, 'kind': 3, 'id': IPv4Address('10.0.0.0'), 'seq': 0x80000002},
    'tcp.connect': {'dst': IPv4Address('10.0.0.2'), 'port': 23},
    'tcp.open': {'peer': IPv4Address('10.0.0.2'), 'port': 23, 'local': 51000},
    'tcp.again': {'dst': IPv4Address('10.0.0.2'), 'port': 23, 'number': 1},
    'tcp.closed-port': {'src': IPv4Address('10.0.0.1'), 'port': 81},
    'tcp.not-simulated': {'src': IPv4Address('10.0.0.1'), 'port': 23, 'service': 'Telnet'},
    'tcp.end': {'peer': IPv4Address('10.0.0.2'), 'port': 23, 'why': 'refused'},
    'internet.out': {'dst': IPv4Address('8.8.8.8'), 'ttl': 126},
    'internet.out-as-echo': {'dst': IPv4Address('8.8.8.8'), 'ttl': 3},
    'internet.back': {'source': IPv4Address('8.8.8.8'), 'dst': IPv4Address('203.0.113.2'),
                      'rtt': '12,3'},
    'internet.private-source': {'src': IPv4Address('192.168.1.10'),
                                'network': IPv4Network('203.0.113.0/24')},
    'internet.no-way-back': {'src': IPv4Address('198.51.100.7'),
                             'network': IPv4Network('203.0.113.0/24')},
    'internet.not-public': {'dst': IPv4Address('10.1.1.1')},
    'internet.not-relayed': {'dst': IPv4Address('8.8.8.8')},
    'internet.offline': {'reason': 'commande ping : programme ping introuvable'},
    'internet.busy': {'dst': IPv4Address('8.8.8.8')},
    'internet.datagram': {'dst': IPv4Address('8.8.8.8'), 'dport': 53},
    'internet.silent': {'dst': IPv4Address('8.8.8.8'), 'seconds': '4'},
    'internet.failed': {'dst': IPv4Address('8.8.8.8'), 'reason': 'Network is unreachable'},
}


class Device:
    name = 'R1'


class WordingTest(unittest.TestCase):

    def test_every_decision_has_a_sentence(self):
        for code, data in SAMPLE_DATA.items():
            if data is None:
                continue  # a variant of another code
            text = explain.note_text(Note(0, Device(), code, data))
            self.assertTrue(text.startswith('R1'), text)
            self.assertNotIn('{', text)
        self.assertEqual(set(SAMPLE_DATA), set(explain.NOTES))

    def test_what_the_lab_does_not_read_in_words(self):
        records = pcap.load((Path(__file__).parent / 'captures/real.pcap').read_bytes())
        said = {}
        for _, data in records:
            frame = wire.decode(data)
            said.setdefault(protocol_name(frame), (explain.summary(frame), explain.details(frame)))
        summary, details = said['TCP']
        self.assertRegex(summary, r'^TCP [\d.]+:\d+ → [\d.]+:8080 \[SYN\], séquence \d+$')
        self.assertIn('\n  Drapeaux : SYN\n  Fenêtre : 64240\n  Option MSS : 1460 octets\n',
                      details)
        summary, details = said['LLC']
        self.assertRegex(summary, r'^LLC : \d+ octets que le labo transporte sans les lire$')
        self.assertIn('(IEEE 802.3)', details)
        self.assertTrue(said['IGMP'][0].startswith('IGMP '))

    def test_a_dhcp_exchange_in_words(self):
        lab = Lab()
        heard = []
        lab.fabric.listeners.append(heard.append)
        router = lab.add('cisco-2911', 'R1')
        lab.add('cisco-2960', 'SW1')
        host = lab.add('pc', 'PC1')
        cable(lab, 'R1', 'GigabitEthernet0/0', 'SW1', 'GigabitEthernet0/1')
        cable(lab, 'PC1', 'Ethernet', 'SW1', 'FastEthernet0/1')
        router.set_address('GigabitEthernet0/0', IPv4Interface('10.0.0.1/24'))
        router.ports['GigabitEthernet0/0'].shutdown = False
        router.dhcp.set_network(router.dhcp.pool('LAN'), IPv4Network('10.0.0.0/24'))
        host.use_dhcp()
        lab.run(10)
        notes = [explain.note_text(event) for event in heard if isinstance(event, Note)]
        self.assertTrue(all('{' not in text for text in notes))
        self.assertIn('PC1 prend l’adresse 10.0.0.2, donnée par le serveur DHCP 10.0.0.1.',
                      notes)
        dhcp = [event for event in heard
                if isinstance(event, Hop) and explain.protocol_of(event) == 'DHCP']
        names = [explain.summary(hop.frame).split()[0] for hop in dhcp]
        self.assertEqual([name for i, name in enumerate(names) if name not in names[:i]],
                         ['DHCPDISCOVER', 'DHCPOFFER', 'DHCPREQUEST', 'DHCPACK'])
        offer = next(hop for hop in dhcp if explain.summary(hop.frame).startswith('DHCPOFFER'))
        details = explain.details(offer.frame)
        self.assertIn('  Adresse donnée : 10.0.0.2\n', details)
        self.assertIn('  Durée du bail : 86400 s\n', details)

    def test_variants(self):
        proxy = Note(0, Device(), 'arp.reply', {**SAMPLE_DATA['arp.reply'], 'proxy': True})
        self.assertIn('proxy ARP', explain.note_text(proxy))
        broadcast = {**SAMPLE_DATA['switch.flood'], 'dst': Mac.parse('ffff.ffff.ffff')}
        self.assertIn('diffuse', explain.note_text(Note(0, Device(), 'switch.flood',
                                                        broadcast)))
        no_port = {**SAMPLE_DATA['switch.flood'], 'ports': []}
        self.assertIn('(aucun)', explain.note_text(Note(0, Device(), 'switch.flood', no_port)))
        via = {**SAMPLE_DATA['ip.forward'], 'next_hop': IPv4Address('10.0.1.254')}
        self.assertIn('via 10.0.1.254', explain.note_text(Note(0, Device(), 'ip.forward', via)))
        broadcast = {**SAMPLE_DATA['bridge.flood'], 'dst': Mac.parse('ffff.ffff.ffff')}
        self.assertEqual(explain.note_text(Note(0, Device(), 'bridge.flood', broadcast)),
                         'R1 diffuse la trame dans le bridge-domain 10 (VTEP 2.2.2.2).')
        split = {'where': 'VTEP 3.3.3.3 (VNI 6001)', 'vtep': True}
        self.assertIn('ne repart jamais vers un VTEP',
                      explain.note_text(Note(0, Device(), 'bridge.filter', split)))
        learned = explain.note_text(Note(0, Device(), 'bridge.learn',
                                         SAMPLE_DATA['bridge.learn']))
        self.assertEqual(learned, 'R1 apprend que 00:e0:4c:00:00:01 est derrière Gi2.EFP1 '
                                  '(bridge-domain 10).')

    def test_what_a_real_lab_says(self):
        """A ping, a traceroute and a host that does not answer, worded without a gap."""
        lab = Lab()
        heard = []
        lab.fabric.listeners.append(heard.append)
        two_lans(lab)
        for target in ('192.168.2.10', '192.168.1.99'):
            job = Ping(lab.devices['PC1'].stack, IPv4Address(target), count=2).start()
            lab.run_while(lambda: not job.done)
        trace = Traceroute(lab.devices['PC1'].stack, IPv4Address('192.168.2.10')).start()
        lab.run_while(lambda: not trace.done)
        codes = set()
        for event in heard:
            if isinstance(event, Note):
                codes.add(event.code)
                self.assertNotIn('{', explain.note_text(event))
            else:
                self.assertTrue(explain.summary(event.frame))
                self.assertIn('Taille sur le câble', explain.details(event.frame))
        for code in ('arp.request', 'arp.reply', 'arp.learn', 'arp.drop', 'arp.failed',
                     'ip.forward', 'ip.ttl-expired', 'icmp.echo-reply', 'icmp.error',
                     'switch.learn', 'switch.flood', 'switch.forward', 'port.up'):
            self.assertIn(code, codes)

    def test_frame_lines(self):
        lab = Lab()
        heard = []
        lab.fabric.listeners.append(heard.append)
        two_lans(lab)
        job = Ping(lab.devices['PC1'].stack, IPv4Address('192.168.2.10'), count=1).start()
        lab.run_while(lambda: not job.done)
        hops = [event for event in heard if isinstance(event, Hop)]
        first = hops[0]
        self.assertEqual(explain.where(first), 'PC1 Ethernet → SW1 Fa0/1')
        self.assertEqual(explain.summary(first.frame),
                         'Qui a 192.168.1.1 ? Répondre à 192.168.1.10')
        self.assertIn('Destination : ff:ff:ff:ff:ff:ff (diffusion)',
                      explain.details(first.frame))
        echoes = [hop for hop in hops if explain.protocol_of(hop) == 'ICMP']
        self.assertTrue(explain.summary(echoes[0].frame).startswith(
            'Demande d’écho 192.168.1.10 → 192.168.2.10, TTL 128'))

    def test_short_names_and_times(self):
        self.assertEqual(explain.short('GigabitEthernet0/1'), 'Gi0/1')
        self.assertEqual(explain.short('FastEthernet0/24'), 'Fa0/24')
        self.assertEqual(explain.short('GigabitEthernet0/0.10'), 'Gi0/0.10')
        self.assertEqual(explain.short('Ethernet'), 'Ethernet')
        self.assertEqual(explain.milliseconds(1_234), '1,234 ms')


class PictureTest(unittest.TestCase):

    def test_png_files(self):
        for name, picture in art.PICTURES.items():
            data = icons.png(name, 44)
            self.assertEqual(data[:8], b'\x89PNG\r\n\x1a\n')
            width, height = struct.unpack('>II', data[16:24])
            self.assertEqual((width, height), (44, icons.height_of(picture, 44)))
        self.assertEqual(icons.height_of(art.PICTURES['router'], 110), 90)

    def test_soft_edges(self):
        rows = icons.render(art.PICTURES['router'], 55)
        self.assertEqual(rows[0][0][3], 0)  # a corner outside the drawing is transparent
        self.assertEqual(rows[22][27][3], 255)  # the router's middle is opaque
        alphas = {pixel[3] for row in rows for pixel in row}
        self.assertTrue(any(0 < alpha < 255 for alpha in alphas))  # partly covered edges

    def test_pixels_survive_encoding(self):
        rows = icons.render(art.PICTURES['pc'], 16)
        data = icons.encode(rows)
        raw = zlib.decompress(data[data.index(b'IDAT') + 4:-16])
        self.assertEqual(len(raw), len(rows) * (1 + 16 * 4))
        self.assertEqual(tuple(raw[1:5]), rows[0][0])

    def test_every_model_has_a_picture(self):
        for model in MODELS.values():
            self.assertIn(art.picture_of(model), art.PICTURES)


class PreferencesTest(unittest.TestCase):

    def test_preferences(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'deep' / 'settings.json'
            with mock.patch.dict(os.environ, {'NETLABS_SETTINGS': str(target)}):
                self.assertEqual(preferences.load(), {})
                preferences.save(theme='dark')
                preferences.save(other=1)
                self.assertEqual(preferences.load(), {'theme': 'dark', 'other': 1})
                target.write_text('[not, json', encoding='utf-8')
                self.assertEqual(preferences.load(), {})
        with mock.patch.dict(os.environ, {'NETLABS_SETTINGS': ''}):
            self.assertEqual(preferences.path().name, 'settings.json')


class PcSettingsTest(unittest.TestCase):

    def test_read(self):
        values = {'address': '192.168.1.10', 'mask': '255.255.255.0',
                  'gateway': '192.168.1.1', 'dns': ' 8.8.8.8 '}
        address, gateway, dns = read_settings(values)
        self.assertEqual(address, IPv4Interface('192.168.1.10/24'))
        self.assertEqual(gateway, IPv4Address('192.168.1.1'))
        self.assertEqual(dns, IPv4Address('8.8.8.8'))
        self.assertEqual(read_settings({}), (None, None, None))

    def test_refused(self):
        cases = {
            ('192.168.1.300', '255.255.255.0'): 'address',
            ('192.168.1.10', ''): 'mask-missing',
            ('192.168.1.10', '24'): 'mask',
            ('192.168.1.10', '0.0.0.255'): 'mask',
            ('192.168.1.10', '255.0.255.0'): 'mask',
        }
        for (address, mask), code in cases.items():
            with self.assertRaises(FormError) as caught:
                read_settings({'address': address, 'mask': mask})
            self.assertEqual(caught.exception.code, code, (address, mask))
        with self.assertRaises(FormError) as caught:
            read_settings({'gateway': 'routeur'})
        self.assertEqual((caught.exception.code, caught.exception.data),
                         ('gateway', {'value': 'routeur'}))

    def test_class_masks(self):
        self.assertEqual(classful_mask('10.1.2.3'), '255.0.0.0')
        self.assertEqual(classful_mask('172.16.0.1'), '255.255.0.0')
        self.assertEqual(classful_mask('192.168.1.10'), '255.255.255.0')
        self.assertEqual(classful_mask('224.0.0.5'), '')
        self.assertEqual(classful_mask('PC2'), '')


class StepTest(unittest.TestCase):
    """Simulation mode's step: up to the next frames on a cable."""

    def test_steps_follow_the_frames(self):
        lab = Lab()
        pc(lab, 'PC1', '10.0.0.1/24')
        pc(lab, 'PC2', '10.0.0.2/24')
        lab.add('cisco-2960', 'SW1')
        cable(lab, 'PC1', 'Ethernet', 'SW1', 'FastEthernet0/1')
        cable(lab, 'PC2', 'Ethernet', 'SW1', 'FastEthernet0/2')
        lab.run(1)
        heard = []
        lab.fabric.listeners.append(heard.append)
        job = Ping(lab.devices['PC1'].stack, IPv4Address('10.0.0.2'), count=1).start()
        self.assertEqual(len([e for e in heard if isinstance(e, Hop)]), 1)  # ARP request
        trips = []
        while lab.step_frames():
            hops = [e for e in heard if isinstance(e, Hop)]
            trips.append(f'{hops[-1].sender.device.name}>{hops[-1].receiver.device.name}')
        self.assertEqual(trips, ['SW1>PC2', 'PC2>SW1', 'SW1>PC1', 'PC1>SW1', 'SW1>PC2',
                                 'PC2>SW1', 'SW1>PC1'])
        self.assertTrue(job.done)
        self.assertEqual(job.probes[0].outcome, 'reply')
        self.assertFalse(lab.step_frames())

    def test_frames_sent_at_once_come_together(self):
        lab = Lab()
        for number in (1, 2, 3):
            pc(lab, f'PC{number}', f'10.0.0.{number}/24')
        lab.add('cisco-2960', 'SW1')
        for number in (1, 2, 3):
            cable(lab, f'PC{number}', 'Ethernet', 'SW1', f'FastEthernet0/{number}')
        lab.run(1)
        heard = []
        lab.fabric.listeners.append(heard.append)
        Ping(lab.devices['PC1'].stack, IPv4Address('10.0.0.3'), count=1).start()
        heard.clear()
        self.assertTrue(lab.step_frames())
        receivers = sorted(e.receiver.device.name for e in heard if isinstance(e, Hop))
        self.assertEqual(receivers, ['PC2', 'PC3'])  # the switch floods both at once


if __name__ == '__main__':
    unittest.main()
