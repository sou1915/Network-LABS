"""Real micro-VMs and the lab's ways out: VM1 reaches, through this computer's NAT, a network that has no route back
to the lab; VM2 reaches a stand-in for a virt-manager VM on the bridge nlbr0. Stop leaves no rule, interface or
forwarding change behind."""
import os
from pathlib import Path
import shutil
import tempfile
import time
import unittest
from unittest.mock import patch

from network_labs.appliances.external import FORWARDING
from network_labs.appliances.guest_control import request
from network_labs.appliances.guest_image import build
from network_labs.appliances.guest_startup import query
from network_labs.appliances.microvm import external_example
from network_labs.appliances.runtime import Manager, run

from tests.test_external import outside, ours


@unittest.skipUnless(os.environ.get('NETWORK_LABS_MICROVM_TESTS') == '1', 'Opt-in real KVM test')
class ExternalGuestTests(unittest.TestCase):
    def test_nat_to_a_network_with_no_route_back_and_a_bridge_shared_with_a_vm(self):
        self.assertEqual(os.geteuid(), 0)
        self.assertTrue(Path('/dev/kvm').exists(), 'KVM required, no fallback')
        kernel = Path(os.environ['NETWORK_LABS_MICROVM_KERNEL'])
        forwarding = FORWARDING.read_text()
        with tempfile.TemporaryDirectory(prefix='nlext-') as temporary:
            root = Path(temporary)
            build(shutil.which('busybox'), root / 'base.ext4', with_agent=True)
            spec = external_example(kernel, root / 'base.ext4')
            internet = outside('nlinetvm', '198.18.8.2/24', peer='198.18.8.1/24')
            vm = None
            with patch('network_labs.appliances.runtime.STATE_ROOT', root / 'state'), \
                    patch('network_labs.appliances.runtime.CONFIG_ROOT', root / 'config'):
                manager = Manager(spec['name'])
                try:
                    with manager.locked():
                        manager.start(spec)
                        vm = outside('nlvmvm', '10.251.0.50/24', bridge='nlbr0')  # joins the bridge the lab created
                        sockets = {n['name']: manager.directory / n['name'] / 'guest.vsock' for n in spec['nodes']}
                        for name in sockets:
                            deadline = time.monotonic() + 40
                            while True:
                                try:
                                    query(sockets[name], 'ready')
                                    break
                                except (ValueError, OSError):
                                    if time.monotonic() >= deadline:
                                        raise
                                    time.sleep(.1)

                        def reaches(name, destination, attempts=5):
                            for _ in range(attempts):  # the first echo of a fresh path can go to ARP
                                result = request(sockets[name], 'ping', destination=destination)
                                if result['exit_code'] == 0:
                                    return result
                            self.fail(f'{name} -> {destination}: {result}')

                        reaches('VM1', '10.250.0.1')  # this computer's side of the NAT exit
                        reaches('VM1', '198.18.8.2')  # no route back to 10.250.0.0/24 there: only masquerading answers
                        reaches('VM2', '10.251.0.50')  # the VM on the bridge
                        self.assertEqual(len(ours()), 3)
                        self.assertEqual(FORWARDING.read_text().strip(), '1')
                        manager.stop()
                finally:
                    with manager.locked():
                        if manager.directory.exists():
                            manager.stop()
                    run(['ip', 'netns', 'delete', 'nlinetvm'], check=False)
                    run(['ip', 'link', 'delete', internet], check=False)
                    run(['ip', 'netns', 'delete', 'nlvmvm'], check=False)
                    if vm:
                        run(['ip', 'link', 'delete', vm], check=False)
                    run(['ip', 'link', 'delete', 'nlbr0'], check=False)
            self.assertEqual(ours(), [])
            self.assertEqual(FORWARDING.read_text(), forwarding)


if __name__ == '__main__':
    unittest.main()
