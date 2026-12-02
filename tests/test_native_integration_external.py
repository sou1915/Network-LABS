"""Opt-in real OCI tests: a lab port joined to this computer. NAT: a lab PC reaches a network the lab has no route
back from, only through the computer's masquerading. Bridge: a lab PC reaches a stand-in for a virt-manager VM on the
same Linux bridge. Stop leaves the computer as it was: no rule, no interface, IP forwarding as before.

Run as test_native_integration says (NETWORK_LABS_NATIVE_TESTS=1, on a disposable Linux host with sudo).
"""
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from network_labs.appliances.external import FORWARDING
from network_labs.appliances.runtime import Manager, RuntimeFailure, run, static_busybox_rootfs

from test_external import outside, ours
from test_native_integration import NATIVE, RealContainerCase


def lab(name, rootfs, address, gateway, exit_):
    return {'version': 1, 'name': name, 'links': [], 'external': [exit_],
            'nodes': [{'name': 'PC1', 'runtime': 'oci', 'rootfs': str(rootfs), 'interfaces': {'eth0': address},
                       **({'gateway': gateway} if gateway else {})}]}


@unittest.skipUnless(NATIVE, 'Opt-in privileged native test')
class ExternalTests(RealContainerCase):
    def test_nat_reaches_a_network_with_no_route_back_and_stop_restores_the_computer(self):
        tag = str(os.getpid() % 100000)
        internet = 'nlinet' + tag
        forwarding = FORWARDING.read_text()
        with tempfile.TemporaryDirectory() as folder:
            rootfs = static_busybox_rootfs(shutil.which('busybox'), Path(folder) / 'rootfs')
            host = outside(internet, '198.18.7.2/24', peer='198.18.7.1/24')
            spec = lab('external-nat-' + tag, rootfs, '10.250.7.2/24', '10.250.7.1',
                       {'name': 'Internet', 'node': 'PC1', 'port': 'eth0', 'mode': 'nat', 'address': '10.250.7.1/24'})
            manager = Manager(spec['name'])
            try:
                with manager.locked():
                    manager.start(spec)
                    status = manager.status()
                self.assertEqual(status['external'][0]['mode'], 'nat')
                self.assertEqual(status['external'][0]['address'], '10.250.7.1/24')
                self.assertEqual(FORWARDING.read_text().strip(), '1')
                ping = lambda address: manager.ns(0, 'busybox', 'ping', '-c', '2', '-W', '1', address, check=False)
                self.assertEqual(ping('10.250.7.1').returncode, 0)  # the computer's side of the port
                # The outside namespace has no route to 10.250.7.0/24: only the masqueraded echo gets an answer.
                reply = ping('198.18.7.2')
                self.assertEqual(reply.returncode, 0, reply.stdout + reply.stderr)
                self.assertEqual(len(ours()), 5)  # masquerading, forwarding both ways, DHCP and DNS in
            finally:
                with manager.locked():
                    if manager.directory.exists():
                        manager.stop()
                run(['ip', 'netns', 'delete', internet], check=False)
                run(['ip', 'link', 'delete', host], check=False)
            self.assertEqual(ours(), [])
            self.assertEqual(FORWARDING.read_text(), forwarding)
            self.assertFalse(any(Path('/sys/class/net').glob('nl*x0')))

    def test_nat_exit_hands_out_an_address_and_resolves_through_this_computer(self):
        """As behind a home router: the PC takes a lease from the exit (dnsmasq on this computer), and its DNS server, the
        exit, forwards to this computer's resolver (here, a stand-in for the Internet's DNS)."""
        import time
        from unittest.mock import patch
        from network_labs.appliances import external
        tag = str(os.getpid() % 100000)
        internet = 'nlinetd' + tag
        with tempfile.TemporaryDirectory() as folder:
            rootfs = static_busybox_rootfs(shutil.which('busybox'), Path(folder) / 'rootfs')
            host = outside(internet, '198.18.8.2/24', peer='198.18.8.1/24')
            pidfile = Path(folder) / 'upstream.pid'
            run(['ip', 'netns', 'exec', internet, 'dnsmasq', '--conf-file=/dev/null', '--no-resolv', '--no-hosts',
                 '--listen-address=198.18.8.2', '--bind-interfaces', '--host-record=example.test,198.18.8.2', f'--pid-file={pidfile}'])
            Path(folder).chmod(0o755)  # dnsmasq reads its resolvers as its own user
            resolv = Path(folder) / 'resolv.conf'
            resolv.write_text('nameserver 198.18.8.2\n')
            resolv.chmod(0o644)
            spec = lab('external-dhcp-' + tag, rootfs, '', None,
                       {'name': 'Internet', 'node': 'PC1', 'port': 'eth0', 'mode': 'nat', 'address': '10.250.8.1/24'})
            spec['nodes'][0]['dhcp_clients'] = ['eth0']
            manager = Manager(spec['name'])
            try:
                with patch.object(external, 'RESOLV', str(resolv)), manager.locked():
                    manager.start(spec)
                deadline, address = time.monotonic() + 20, ''
                while time.monotonic() < deadline and 'inet ' not in address:
                    address = manager.ns(0, 'ip', '-4', 'addr', 'show', 'dev', 'eth0').stdout
                    time.sleep(.2)
                self.assertRegex(address, r'inet 10\.250\.8\.1\d\d/24')  # .100 to .199: the exit's range
                with manager.locked():
                    state = manager.read()
                self.assertEqual(len(external.leases(state)), 1)
                served = state['external'][0]['dnsmasq']
                self.assertTrue(external._is_dnsmasq(served))
                answer = manager.ns(0, 'busybox', 'nslookup', '-type=a', 'example.test', '10.250.8.1', check=False, timeout=10)
                self.assertEqual(answer.returncode, 0, answer.stdout + answer.stderr)
                self.assertIn('198.18.8.2', answer.stdout.split('Name:')[-1])
            finally:
                with manager.locked():
                    if manager.directory.exists():
                        manager.stop()
                if pidfile.exists():
                    run(['kill', pidfile.read_text().strip()], check=False)
                run(['ip', 'netns', 'delete', internet], check=False)
                run(['ip', 'link', 'delete', host], check=False)
            self.assertEqual(ours(), [])
            self.assertFalse(external._is_dnsmasq(served))  # the exit's DHCP and DNS stopped with the lab

    def test_a_subnet_already_used_on_the_computer_is_refused_before_anything_starts(self):
        tag = str(os.getpid() % 100000)
        internet = 'nlinet' + tag
        with tempfile.TemporaryDirectory() as folder:
            rootfs = static_busybox_rootfs(shutil.which('busybox'), Path(folder) / 'rootfs')
            host = outside(internet, '198.18.9.2/24', peer='198.18.9.1/24')
            spec = lab('external-clash-' + tag, rootfs, '198.18.9.20/24', None,
                       {'name': 'Internet', 'node': 'PC1', 'port': 'eth0', 'mode': 'nat', 'address': '198.18.9.10/24'})
            manager = Manager(spec['name'])
            try:
                with manager.locked(), self.assertRaisesRegex(RuntimeFailure, '198.18.9.0/24 overlaps'):
                    manager.start(spec)
                self.assertFalse(manager.directory.exists())
                self.assertEqual(ours(), [])
            finally:
                run(['ip', 'netns', 'delete', internet], check=False)
                run(['ip', 'link', 'delete', host], check=False)

    def test_bridge_joins_a_vm_on_the_computer_and_keeps_a_bridge_others_still_use(self):
        tag = str(os.getpid() % 100000)
        bridge, vm = 'nlbr' + tag, 'nlvm' + tag
        with tempfile.TemporaryDirectory() as folder:
            rootfs = static_busybox_rootfs(shutil.which('busybox'), Path(folder) / 'rootfs')
            exit_ = {'name': 'VMs', 'node': 'PC1', 'port': 'eth0', 'mode': 'bridge', 'bridge': bridge}
            spec = lab('external-bridge-' + tag, rootfs, '10.251.7.2/24', None, exit_)
            manager = Manager(spec['name'])
            host = None
            try:
                with manager.locked():
                    manager.start(spec)
                self.assertTrue(Path('/sys/class/net', bridge, 'bridge').is_dir())  # created by the lab
                host = outside(vm, '10.251.7.50/24', bridge=bridge)  # a virt-manager VM's tap, joining the bridge
                reply = manager.ns(0, 'busybox', 'ping', '-c', '2', '-W', '1', '10.251.7.50', check=False)
                self.assertEqual(reply.returncode, 0, reply.stdout + reply.stderr)
                with manager.locked():
                    manager.stop()
                self.assertTrue(Path('/sys/class/net', bridge).exists())  # the VM still uses it
                run(['ip', 'netns', 'delete', vm])
                run(['ip', 'link', 'delete', host], check=False)
                host = None
                # Started again with nothing else on its bridge: the lab created it, the lab removes it.
                with manager.locked():
                    manager.start(spec)
                    manager.stop()
                self.assertFalse(Path('/sys/class/net', bridge).exists())
            finally:
                with manager.locked():
                    if manager.directory.exists():
                        manager.stop()
                run(['ip', 'netns', 'delete', vm], check=False)
                if host:
                    run(['ip', 'link', 'delete', host], check=False)
                run(['ip', 'link', 'delete', bridge], check=False)


if __name__ == '__main__':
    unittest.main()
