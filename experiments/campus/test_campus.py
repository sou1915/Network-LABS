import json
from pathlib import Path
import socket
import struct
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from . import lab
from .tarit import call


class PingEvidence(unittest.TestCase):
    def test_missing_probe_and_command_errors_cannot_pass_isolation(self):
        for code, out in [(1, ''), (2, '1 packets transmitted, 0 received'),
                          (1, '1 packets transmitted, 1 received')]:
            with self.subTest(code=code), patch.object(lab, 'command', return_value=
                    subprocess.CompletedProcess(['ping'], code, stdout=out, stderr='')):
                with self.assertRaises(RuntimeError):
                    lab.observe([])

    def test_linux_and_busybox_packet_summaries(self):
        for code, received, text in [(1, 0, '1 packets transmitted, 0 received, 100% packet loss'),
                                     (0, 1, '1 packets transmitted, 1 packets received, 0% packet loss')]:
            with self.subTest(code=code), patch.object(lab, 'command', return_value=
                    subprocess.CompletedProcess(['ping'], code, stdout=text, stderr='')):
                self.assertEqual(lab.observe([])['received'], received)


class TaritWire(unittest.TestCase):
    def exchange(self, reply):
        with tempfile.TemporaryDirectory() as tmp, socket.socket(socket.AF_UNIX) as server:
            path = Path(tmp) / 'test.sock'
            server.bind(str(path))
            server.listen(1)
            requests = []

            def respond():
                with server.accept()[0] as conn, conn.makefile('rb') as stream:
                    length, = struct.unpack('>I', stream.read(4))
                    requests.append(json.loads(stream.read(length)))
                    for chunk in reply:
                        conn.sendall(chunk)

            worker = threading.Thread(target=respond)
            worker.start()
            try:
                return call(path, 'status', 'vm_status')
            finally:
                worker.join(3)
                self.assertEqual(requests, [{'op': 'status'}])

    def test_framed_response_and_truncation(self):
        msg = b'{"status":"vm_status"}'
        prefix = struct.pack('>I', len(msg))
        self.assertEqual(self.exchange([prefix[:1], prefix[1:], msg[:2], msg[2:]])['status'], 'vm_status')
        with self.assertRaisesRegex(RuntimeError, 'tronquée'):
            self.exchange([prefix, msg[:-1]])

    def test_vmm_error_is_reported(self):
        msg = b'{"status":"err","msg":"KVM unavailable"}'
        with self.assertRaisesRegex(RuntimeError, 'KVM unavailable'):
            self.exchange([struct.pack('>I', len(msg)), msg])
