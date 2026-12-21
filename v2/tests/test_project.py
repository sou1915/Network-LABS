"""Saving a project to a .netlab file and opening it again."""

from __future__ import annotations

import json
import os
import re
import tempfile
import unittest
from ipaddress import IPv4Address, IPv4Interface
from pathlib import Path

from netlabs.project import FORMAT, Project, ProjectError, from_dict, load
from netlabs.ui.text import ERRORS, error_text

STAMP = '! Last configuration change at '  # the clock restarts when a project opens


def typed(project: Project, name: str, *lines: str) -> None:
    session = project.systems[name].session()
    session.start()
    for line in lines:
        session.execute(line)
    session.close()


def two_networks() -> Project:
    """PC1 - SW1 - R1 - PC2, configured from the CLI; R1 saved, then changed again."""
    project = Project()
    project.add('pc', 'PC1', (100, 300))
    project.add('pc', 'PC2', (500, 300), language='en')
    project.add('cisco-2960', 'SW1', (100, 150))
    project.add('cisco-2911', 'R1', (300, 50.5))
    lab = project.lab
    lab.plug(lab.port('PC1', 'Ethernet'), lab.port('SW1', 'FastEthernet0/1'))
    lab.plug(lab.port('R1', 'GigabitEthernet0/0'), lab.port('SW1', 'GigabitEthernet0/1'))
    lab.plug(lab.port('PC2', 'Ethernet'), lab.port('R1', 'GigabitEthernet0/1'))
    project.devices['PC1'].configure(IPv4Interface('192.168.1.10/24'),
                                     IPv4Address('192.168.1.1'))
    project.devices['PC2'].configure(IPv4Interface('192.168.2.10/24'),
                                     IPv4Address('192.168.2.1'), IPv4Address('192.168.2.53'))
    typed(project, 'R1', 'enable', 'configure terminal', 'hostname R1', 'interface g0/0',
          'ip address 192.168.1.1 255.255.255.0', 'no shutdown', 'interface g0/1',
          'ip address 192.168.2.1 255.255.255.0', 'no shutdown', 'end', 'write memory',
          'configure terminal', 'banner motd #Acces reserve#', 'end')
    typed(project, 'SW1', 'enable', 'configure terminal', 'hostname SW1', 'vlan 10',
          'name ETUDIANTS', 'exit', 'interface fastEthernet 0/5', 'switchport access vlan 10',
          'end')
    lab.run(5)
    return project


def without_stamps(data: dict) -> dict:
    """DATA without the last-change line (and the `!` it brought)."""
    for device in data['devices']:
        if 'ios' in device:
            lines = []
            for line in device['ios']['running']:
                if not line.startswith(STAMP) and not (line == '!' and lines[-1:] == ['!']):
                    lines.append(line)
            device['ios']['running'] = lines
    return data


class RoundTripTest(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.folder.name, 'lab.netlab')

    def tearDown(self) -> None:
        self.folder.cleanup()

    def test_what_is_saved_comes_back(self):
        project = two_networks()
        project.save(self.path)
        again = load(self.path)
        self.assertEqual(again.refused, [])
        self.assertEqual(without_stamps(again.to_dict()), without_stamps(project.to_dict()))
        self.assertEqual(again.lab.positions['R1'], (300, 50.5))
        self.assertEqual(again.devices['PC1'].nic.mac, project.devices['PC1'].nic.mac)
        self.assertEqual(again.systems['PC2'].language, 'en')
        self.assertEqual(str(again.devices['PC2'].dns), '192.168.2.53')
        self.assertEqual(again.devices['SW1'].vlans[10], 'ETUDIANTS')
        router = again.systems['R1']
        self.assertTrue(router.dirty)  # the banner came after `write memory`
        self.assertEqual(router.startup, project.systems['R1'].startup)
        self.assertEqual(router.saved_at, project.systems['R1'].saved_at)
        self.assertEqual(router.settings.methods, project.systems['R1'].settings.methods)

    def test_an_opened_lab_works(self):
        two_networks().save(self.path)
        again = load(self.path)
        session = again.systems['PC1'].session()
        reply = session.execute('ping 192.168.2.10')
        again.lab.run_while(lambda: not reply.job.done)
        self.assertIn('reçus = 3', reply.job.take())  # the router asks ARP for PC2 first

    def test_the_file_is_utf8_json(self):
        two_networks().save(self.path)
        data = json.loads(Path(self.path).read_text(encoding='utf-8'))
        self.assertEqual((data['format'], data['version']), (FORMAT, 5))
        self.assertFalse(os.path.exists(self.path + '.tmp'))

    def test_a_pc_on_dhcp_asks_again_when_the_lab_opens(self):
        project = Project()
        project.add('pc', 'PC1', (100, 300))
        project.add('cisco-2911', 'R1', (300, 50))
        lab = project.lab
        lab.plug(lab.port('PC1', 'Ethernet'), lab.port('R1', 'GigabitEthernet0/0'))
        typed(project, 'R1', 'enable', 'configure terminal', 'interface g0/0',
              'ip address 192.168.1.1 255.255.255.0', 'no shutdown', 'exit',
              'ip dhcp excluded-address 192.168.1.1 192.168.1.99', 'ip dhcp pool LAN',
              'network 192.168.1.0 255.255.255.0', 'default-router 192.168.1.1', 'end')
        project.devices['PC1'].use_dhcp()
        lab.run(30)
        self.assertEqual(str(project.devices['PC1'].address), '192.168.1.100/24')
        project.save(self.path)
        data = json.loads(Path(self.path).read_text(encoding='utf-8'))
        windows = data['devices'][0]['windows']
        self.assertEqual(windows, {'language': 'fr', 'dhcp': True, 'address': None,
                                   'gateway': None, 'dns': None})
        again = load(self.path)
        pc = again.devices['PC1']
        self.assertTrue(pc.dhcp.enabled)
        self.assertIsNone(pc.address)  # until the router answers
        again.lab.run(30)
        self.assertEqual(str(pc.address), '192.168.1.100/24')
        self.assertEqual(str(pc.gateway), '192.168.1.1')

    def test_a_file_from_version_1_still_opens(self):
        data = two_networks().to_dict()
        data['version'] = 1
        for device in data['devices']:
            if 'windows' in device:
                del device['windows']['dhcp']
        again = from_dict(data)
        self.assertEqual(str(again.devices['PC1'].address), '192.168.1.10/24')
        self.assertFalse(again.devices['PC1'].dhcp.enabled)

    def test_saved_mac_addresses_stay_after_a_device_is_removed(self):
        project = two_networks()
        project.remove('PC1')
        project.add('pc', 'PC3')
        macs = {name: device.macs() for name, device in project.devices.items()}
        project.save(self.path)
        again = load(self.path)
        self.assertEqual({name: device.macs() for name, device in again.devices.items()}, macs)

    def test_lines_ios_refuses_are_reported(self):
        data = two_networks().to_dict()
        router = next(device for device in data['devices'] if device['name'] == 'R1')
        router['ios']['running'].insert(5, 'ip routing bogus')
        again = from_dict(data)
        self.assertEqual(again.refused, [('R1', 'ip routing bogus')])

    def test_a_fortigate_keeps_its_configuration_and_password(self):
        project = Project()
        project.add('fortigate-vm', 'FGT1', (200, 100))
        session = project.systems['FGT1'].session()
        session.start()
        for line in ('admin', '', 'secret', 'secret', 'config system interface',
                     'edit port2', 'set ip 192.168.1.99/24', 'set allowaccess ping', 'end',
                     'config firewall address', 'edit LAN', 'set subnet 192.168.1.0/24', 'end'):
            session.execute(line)
        project.save(self.path)
        again = load(self.path)
        self.assertEqual(again.refused, [])
        system = again.systems['FGT1']
        self.assertEqual(system.config_lines(), project.systems['FGT1'].config_lines())
        self.assertEqual(str(again.devices['FGT1'].interface('port2').address),
                         '192.168.1.99/24')
        self.assertIn('LAN', again.devices['FGT1'].firewall.objects.addresses)
        self.assertTrue(system.password_matches('secret'))
        self.assertFalse(system.password_matches(''))

    def test_lines_fortios_refuses_are_reported(self):
        project = Project()
        project.add('fortigate-vm', 'FGT1')
        data = project.to_dict()
        data['devices'][0]['fortios']['config'].append('set bogus 1')
        self.assertEqual(from_dict(data).refused, [('FGT1', 'set bogus 1')])
        data['devices'][0]['fortios']['password'] = 12
        with self.assertRaises(ProjectError) as caught:
            from_dict(data)
        self.assertEqual(caught.exception.code, 'bad-fortios')

    def test_renaming_a_pc_renames_its_computer(self):
        project = two_networks()
        before = list(project.devices)
        project.rename('PC1', 'Poste-1')
        self.assertEqual(project.devices['Poste-1'].hostname, 'Poste-1')
        renamed = ['Poste-1' if name == 'PC1' else name for name in before]
        self.assertEqual(list(project.devices), renamed)  # in its place in the file
        self.assertEqual(list(project.systems), renamed)
        self.assertEqual(list(project.lab.positions), renamed)


class BrokenFileTest(unittest.TestCase):
    def error(self, data) -> ProjectError:
        with self.assertRaises(ProjectError) as caught:
            from_dict(data)
        return caught.exception

    def valid(self) -> dict:
        return two_networks().to_dict()

    def test_files_that_are_not_projects(self):
        self.assertEqual(self.error([]).code, 'not-a-project')
        self.assertEqual(self.error({'format': 'other'}).code, 'not-a-project')
        self.assertEqual(self.error({'format': FORMAT, 'version': 9}).code, 'too-new')
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'broken.netlab')
            Path(path).write_text('{\n"format": ', encoding='utf-8')
            with self.assertRaises(ProjectError) as caught:
                load(path)
            error = caught.exception
            self.assertEqual((error.code, error.data), ('bad-json', {'line': 2}))
            with self.assertRaises(ProjectError) as caught:
                load(os.path.join(folder, 'missing.netlab'))
            self.assertEqual(caught.exception.code, 'unreadable')

    def test_bad_devices(self):
        data = self.valid()
        data['devices'][0]['model'] = 'cisco-9999'
        self.assertEqual(self.error(data).code, 'unknown-model')
        data = self.valid()
        data['devices'][1]['name'] = 'PC1'
        self.assertEqual(self.error(data).code, 'name-taken')
        data = self.valid()
        del data['devices'][2]['x']
        self.assertEqual(self.error(data).data, {'number': 3, 'field': 'x'})
        data = self.valid()
        data['devices'][0]['windows']['address'] = '192.168.1.0/24'
        self.assertEqual(self.error(data).code, 'bad-pc-address')
        for name in ('', ' '):
            data = self.valid()
            data['devices'][2]['name'] = name
            self.assertEqual(self.error(data).data, {'number': 3, 'field': 'name'})
        for windows in (True, 1, 'fr', ['fr']):
            data = self.valid()
            data['devices'][0]['windows'] = windows
            self.assertEqual(self.error(data).code, 'bad-windows')
        data = self.valid()
        data['devices'][0]['macs'] = data['devices'][1]['macs']
        self.assertEqual(self.error(data).code, 'mac-taken')
        data = self.valid()
        data['devices'][2]['macs'].pop()
        self.assertEqual(self.error(data).code, 'mac-count')

    def test_bad_cables(self):
        data = self.valid()
        data['links'][0][3] = 'FastEthernet0/99'
        self.assertEqual(self.error(data).code, 'link-port')
        data = self.valid()
        data['links'][1][2] = 'SW9'
        self.assertEqual(self.error(data).code, 'link-device')
        data = self.valid()
        data['links'].append(['PC1', 'Ethernet', 'R1', 'GigabitEthernet0/2'])
        self.assertEqual(self.error(data).code, 'port-taken')

    def test_every_error_has_a_french_sentence(self):
        root = Path(__file__).resolve().parent.parent / 'netlabs'
        codes = set()
        for path in root.rglob('*.py'):
            text = path.read_text(encoding='utf-8')
            codes |= set(re.findall(r"(?:Lab|Project)Error\('([a-z-]+)'", text))
        self.assertTrue(codes)
        self.assertEqual(codes - set(ERRORS), set())
        error = ProjectError('link-port', number=2, name='SW1', port='Fa0/99')
        self.assertEqual(error_text(error), 'Câble n° 2 : « SW1 » n’a pas de port « Fa0/99 ».')


if __name__ == '__main__':
    unittest.main()
