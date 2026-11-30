"""Run with python3 -m unittest experiments.snapshot_cow.test_experiment -v."""
from contextlib import ExitStack
import errno
import mmap
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from network_labs.appliances.guest_startup import vlan_plan
from .benchmark import switch
from .template import image, private_disk, pss_kib, snapshot_mapping


class ExperimentTests(unittest.TestCase):
    def test_disk_copies_are_private(self):
        with tempfile.TemporaryDirectory() as temp:
            base, first, second = [Path(temp) / leaf for leaf in ('base', 'sw1', 'sw2')]
            base.write_bytes(b'guest bytes')
            self.assertIn(private_disk(base, first), ('copy', 'reflink'))
            with patch('fcntl.ioctl', side_effect=OSError(errno.EOPNOTSUPP, 'unsupported')):
                self.assertEqual(private_disk(base, second), 'copy')
            first.write_bytes(b'node one')
            self.assertEqual(base.read_bytes(), second.read_bytes())
            self.assertEqual(len({p.stat().st_ino for p in (base, first, second)}), 3)
            with self.assertRaises(FileExistsError):
                private_disk(base, first)

    def test_linux_private_memory(self):
        with tempfile.TemporaryDirectory() as temp, ExitStack() as stack:
            path = Path(temp) / 'switch.mem'
            path.write_bytes(bytes(2 * mmap.PAGESIZE))
            src = stack.enter_context(path.open('rb'))
            view = stack.enter_context(mmap.mmap(src.fileno(), 0, access=mmap.ACCESS_COPY))
            self.assertEqual(snapshot_mapping(os.getpid(), path)['mapped_kib'], path.stat().st_size // 1024)
            peer = stack.enter_context(mmap.mmap(src.fileno(), 0, access=mmap.ACCESS_COPY))
            view[0] = 42
            self.assertEqual(peer[0], 0)
            self.assertEqual(path.read_bytes()[0], 0)

    def test_pss_uses_proportional_total(self):
        with tempfile.TemporaryDirectory() as temp:
            process = Path(temp) / '21'
            process.mkdir()
            (process / 'smaps_rollup').write_text('Rss: 900 kB\nPss: 215 kB\nPss_File: 100 kB\n')
            self.assertEqual(pss_kib(21, Path(temp)), 215)

    def test_vlan_pair(self):
        first, second = switch('SW1'), switch('SW2')
        first['switchports']['eth1']['vlan'] = 20
        self.assertEqual(vlan_plan(first), {('eth0', 10, 'pvid'), ('eth1', 20, 'pvid')})
        self.assertEqual(vlan_plan(second), {('eth0', 10, 'pvid'), ('eth1', 10, 'pvid')})

    @unittest.skipUnless(all(shutil.which(t) for t in ('busybox', 'debugfs', 'mke2fs', 'gcc')), 'image tools needed')
    def test_guest_image(self):
        with tempfile.TemporaryDirectory() as temp:
            disk = image(shutil.which('busybox'), Path(temp))
            def read(path):
                return subprocess.check_output(['debugfs', '-R', 'cat ' + path, disk], stderr=subprocess.DEVNULL)
            self.assertIn(b'NL_COW_WAITING', read('/sbin/cow-init'))
            self.assertNotIn(b'NL_COW_WAITING', read('/sbin/init'))
            self.assertIn(b'/sbin/network-labs-agent', read('/etc/inittab'))
            self.assertEqual(read('/sbin/network-labs-agent')[:4], b'\x7fELF')
