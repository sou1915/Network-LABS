import hashlib
import shutil
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from xml.etree import ElementTree as ET

from .access import Access
from .desktop import profile, target
from . import tunnel


class IntegrationsTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('sysrepocfg') and shutil.which('sysrepoctl'), 'requires sysrepo 3')
    def test_datastore_isolation_and_schema(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            first, second = Access(Path(a)), Access(Path(b))
            first.init()
            second.init()
            first.set(20)
            first.init()
            self.assertEqual(first.desired(), 20)
            self.assertEqual(second.desired(), 10)
            with self.assertRaises(ValueError):
                first.set(4095)
            self.assertEqual(first.desired(), 20)
            self.assertIsNone(first.status()['observed'])

    @unittest.skipUnless(shutil.which('sysrepocfg') and shutil.which('sysrepoctl'), 'requires sysrepo 3')
    def test_guest_reconciliation_after_interrupted_update(self):
        with tempfile.TemporaryDirectory() as temp:
            store = Access(Path(temp), Path(temp) / 'guest.vsock')
            store.init()
            vlans = {10: 'pvid untagged'}

            def guest(_socket, command, **args):
                if command == 'bridge-ports':
                    return 'eth0 eth1'
                if command == 'bridge-vlans':
                    return '\n'.join(f'eth1 {vid} {flags}' for vid, flags in vlans.items())
                if command == 'bridge-vlan-add':
                    for vid in vlans:
                        vlans[vid] = 'untagged'
                    vlans[args['vlan']] = 'pvid untagged'
                elif command == 'bridge-vlan-delete':
                    del vlans[args['vlan']]
                else:
                    self.fail(command)
                return ''

            with patch('experiments.integrations.access.query', side_effect=OSError('guest offline')):
                with self.assertRaises(OSError):
                    store.set(20)
            with patch('experiments.integrations.access.query', side_effect=guest):
                self.assertEqual(store.set()['observed'], 20)
                self.assertEqual(vlans, {20: 'pvid untagged'})
                vlans[30] = ''
                with self.assertRaisesRegex(ValueError, 'tagué'):
                    store.set(40)
                self.assertEqual(set(vlans), {20, 30})

    @unittest.skipUnless(shutil.which('wg'), 'requires wireguard-tools')
    def test_peer_identity_and_plan(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            first, second = Path(a), Path(b)
            public = tunnel.identity(first)
            self.assertEqual(tunnel.identity(first), public)
            self.assertEqual((first / 'wireguard.key').stat().st_mode & 0o777, 0o600)
            peer = tunnel.identity(second)
            self.assertNotEqual(peer, public)
            left = tunnel.config('A', 'labbr', '198.51.100.2', peer, 51820)
            right = tunnel.config('B', 'labbr', '198.51.100.1', public, 51820)
            self.assertEqual(tunnel.addresses(left), tunnel.addresses(right)[::-1])
            self.assertNotIn((first / 'wireguard.key').read_text().strip(), str(tunnel.plan(left, first)))
            for address in ('::1', '0.0.0.0', '10.203.0.2'):
                with self.assertRaises(ValueError):
                    tunnel.config('A', 'labbr', address, peer, 51820)

    def test_rdp_profile_and_rotation(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            password = profile(folder, 'windows.lab', 3389, 'operator')
            xml = (folder / 'guacamole/user-mapping.xml').read_text()
            self.assertNotIn(password, xml)
            auth = ET.fromstring(xml).find('authorize')
            self.assertEqual(auth.get('password'), hashlib.sha256(password.encode()).hexdigest())
            params = {p.get('name'): p.text for p in auth.findall('connection/param')}
            self.assertEqual((params['security'], params['ignore-cert']), ('nla', 'false'))
            self.assertNotIn('password', params)
            self.assertEqual(target(folder), 'windows.lab:3389')
            self.assertNotEqual(password, profile(folder, 'other.lab', 3390, 'operator'))
            self.assertEqual(target(folder), 'other.lab:3390')
