"""An Ubuntu server in a project file, and in the tables each system needs."""

import os
import tempfile
import unittest
from ipaddress import IPv4Address, IPv4Interface

from netlabs.devices.catalogue import MODELS
from netlabs.project import Project, ProjectError, from_dict, load
from netlabs.ui import consoles, text
from netlabs.ui.art import PICTURES, picture_of


def server_project() -> Project:
    project = Project()
    project.add('cisco-2960', 'SW1', (100, 100))
    server = project.add('ubuntu-server', 'SRV1', (100, 300))
    lab = project.lab
    lab.plug(lab.port('SRV1', 'enp1s0'), lab.port('SW1', 'FastEthernet0/1'))
    server.configure(IPv4Interface('192.168.1.10/24'), IPv4Address('192.168.1.1'),
                     IPv4Address('192.168.1.53'))
    return project


class LinuxProjectTest(unittest.TestCase):
    def test_netplan_the_account_and_the_histories_come_back(self):
        project = server_project()
        system = project.systems['SRV1']
        system.set_account('etudiant', 'secret')
        session = system.session()
        session.start()
        for line in ('sudo -i', 'secret', 'ip route add 10.9.0.0/16 via 192.168.1.1', 'exit',
                     'whoami'):
            session.execute(line)
        session.close()
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'lab.netlab')
            project.save(path)
            again = load(path)
        server, system = again.devices['SRV1'], again.systems['SRV1']
        self.assertEqual((str(server.netplan.address), str(server.netplan.gateway),
                          [str(each) for each in server.netplan.dns]),
                         ('192.168.1.10/24', '192.168.1.1', ['192.168.1.53']))
        self.assertEqual(system.user, 'etudiant')
        self.assertTrue(system.password_matches('secret'))
        self.assertTrue(system.admin_successful)
        self.assertEqual(system.history_files, {
            'etudiant': ['sudo -i', 'whoami'],
            'root': ['ip route add 10.9.0.0/16 via 192.168.1.1', 'exit']})
        again.lab.run(5)
        self.assertNotIn('10.9.0.0/16', [str(route.network) for route in server.table()])

    def test_dhcp_by_default_and_a_broken_entry(self):
        project = Project()
        project.add('ubuntu-server', 'SRV1')
        data = project.to_dict()
        self.assertTrue(data['devices'][0]['linux']['dhcp'])
        self.assertTrue(from_dict(data).devices['SRV1'].netplan.dhcp)
        for key, value in (('user', 'Root'), ('password', 'ubuntu'), ('address', '10.0.0.0/8'),
                           ('history', {'ubuntu': [1]})):
            broken = project.to_dict()
            broken['devices'][0]['linux'].update({key: value, 'dhcp': False})
            with self.assertRaises(ProjectError) as caught:
                from_dict(broken)
            self.assertEqual(caught.exception.code, 'bad-linux', key)


class EverySystemTest(unittest.TestCase):
    def test_each_model_has_its_tables(self):
        project = Project()
        for model in MODELS.values():
            device = project.add(model.id)
            system = project.systems[device.name]
            self.assertIn(model.system, text.INSPECTOR['systems'], model.id)
            self.assertIn(picture_of(model), PICTURES, model.id)
            if hasattr(system, 'session'):
                console = system.session().console
                self.assertIn(console, consoles.CONSOLES, model.id)
                self.assertIn(console, text.ABORT_HINT, model.id)  # theme.CONSOLE: Tk tests


if __name__ == '__main__':
    unittest.main()
