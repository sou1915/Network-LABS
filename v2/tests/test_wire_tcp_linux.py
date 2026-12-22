"""The lab's TCP against a real Linux kernel's, through a TAP interface (see
test_wire_linux.py: Linux only, run as root)."""

from __future__ import annotations

import errno
import socket
import threading
import unittest
from ipaddress import IPv4Interface

from helpers import Console, ip, router_port
from test_wire_linux import KERNEL, REQUIRED, KernelBench, usable

from netlabs.net import wire
from netlabs.net.packets import TCP_FIN, TCP_RST, TCP_SYN, Ipv4, Tcp

PC1 = '198.18.77.10'
WINDOWS, LINUX = 'pc', 'ubuntu-server'
TEXT = bytes(range(256)) * 200  # 51 200 bytes: many segments, more than one window


def segments(frames: list[bytes]) -> list[Tcp]:
    packets = [frame.payload for frame in map(wire.decode, frames)
               if isinstance(frame.payload, Ipv4)]
    return [packet.payload for packet in packets if isinstance(packet.payload, Tcp)]


@unittest.skipUnless(usable() or REQUIRED, 'needs Linux, root and /dev/net/tun')
class KernelTcpTest(KernelBench):
    def setUp(self):
        super().setUp()
        self.told = []

    def start(self, model: str) -> None:
        """A device of the lab (pc: Windows, linux: Ubuntu) on the kernel's cable."""
        self.pc = self.lab.add(model, 'PC1')
        self.pc.configure(IPv4Interface(f'{PC1}/24'))
        self.tap = self.plug('PC1', self.pc.nic.name)

    def connect(self, port: int):
        return self.pc.tcp.connect(
            ip(KERNEL), port, on_open=lambda c: self.told.append('open'),
            on_data=lambda c, data: self.told.append(data),
            on_close=lambda c, why: self.told.append(why))

    def run_until(self, done, seconds: float = 10) -> None:
        for _ in range(int(seconds / 0.02)):
            if done():
                return
            self.lab.run(0.02)
        self.fail(f'nothing happened in {seconds} s: {self.told[:5]}')

    def server(self) -> socket.socket:
        """A real socket that listens on the kernel's side of the cable."""
        sock = socket.socket()
        self.addCleanup(sock.close)
        sock.bind((KERNEL, 0))
        sock.listen()
        sock.settimeout(10)
        return sock

    def test_windows_talks_to_a_real_server(self):
        self.exchange(WINDOWS)

    def test_ubuntu_talks_to_a_real_server(self):
        self.exchange(LINUX)

    def exchange(self, model: str) -> None:
        """The server sends the text back, reversed, once the lab has finished sending."""
        self.start(model)
        server = self.server()
        received = []

        def serve():
            client, _ = server.accept()
            with client:
                while data := client.recv(65536):
                    received.append(data)
                client.sendall(b''.join(received)[::-1])

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        connection = self.connect(server.getsockname()[1])
        connection.send(TEXT)
        connection.close()
        self.run_until(lambda: connection.why)
        thread.join(5)
        self.assertEqual(b''.join(received), TEXT)
        self.assertEqual((self.told[0], self.told[-1]), ('open', 'closed'))
        self.assertEqual(b''.join(self.told[1:-1]), TEXT[::-1])

    def test_a_closed_port_of_the_kernel(self):
        self.start(LINUX)
        server = self.server()
        port = server.getsockname()[1]
        server.close()
        self.connect(port)
        self.run_until(lambda: self.told)
        self.assertEqual(self.told, ['refused'])

    def test_a_real_client_talks_to_the_lab(self):
        self.start(WINDOWS)
        heard = []

        def accept(connection):
            connection.on_data = lambda c, data: (heard.append(data), c.send(data.upper()))

        self.pc.tcp.listen(7, accept)
        answers = []

        def ask():
            with socket.create_connection((PC1, 7), 10) as client:
                client.sendall(b'bonjour')
                answers.append(client.recv(100))
                client.shutdown(socket.SHUT_WR)
                answers.append(client.recv(100))  # nothing: the lab closed its side too

        thread = threading.Thread(target=ask, daemon=True)
        thread.start()
        self.run_until(lambda: not thread.is_alive())
        self.assertEqual((heard, answers), ([b'bonjour'], [b'BONJOUR', b'']))
        self.lab.run(0.1)
        self.assertEqual(self.pc.tcp.connections, {})  # the kernel closed first, and waits

    def test_the_kernel_is_refused_on_a_closed_port(self):
        self.start(WINDOWS)
        self.assertEqual(self.kernel_connects(81), [errno.ECONNREFUSED])

    def kernel_connects(self, port: int) -> list[int]:
        errors = []

        def ask():
            with socket.socket() as client:
                client.settimeout(10)
                errors.append(client.connect_ex((PC1, port)))

        thread = threading.Thread(target=ask, daemon=True)
        thread.start()
        self.run_until(lambda: not thread.is_alive())
        return errors

    def test_an_access_list_answers_the_kernel(self):
        """The ICMP error a router sends about a SYN: the kernel gives up at once."""
        router = self.lab.add('cisco-2911', 'R1')
        router_port(router, 'GigabitEthernet0/0', f'{PC1}/24')
        self.plug('R1', 'GigabitEthernet0/0')
        Console(self.lab, 'R1').type('enable', 'configure terminal',
                                     'access-list 101 deny tcp any any eq 80',
                                     'interface g0/0', 'ip access-group 101 in')
        errors = self.kernel_connects(80)
        self.assertEqual(errors, [errno.EHOSTUNREACH])

    def test_an_abort_resets_the_real_side(self):
        self.start(WINDOWS)
        server = self.server()
        connection = self.connect(server.getsockname()[1])
        self.run_until(lambda: self.told)
        client, _ = server.accept()
        self.addCleanup(client.close)
        connection.abort()
        self.lab.run(0.05)
        client.settimeout(5)
        with self.assertRaises(ConnectionResetError):
            client.recv(10)
        self.assertEqual(self.told, ['open', 'aborted'])

    def test_the_lab_sends_a_linux_syn_as_the_kernel_does(self):
        self.start(LINUX)
        client = socket.socket()
        self.addCleanup(client.close)
        thread = threading.Thread(target=client.connect_ex, args=((PC1, 81),), daemon=True)
        thread.start()
        server = self.server()
        self.connect(server.getsockname()[1])
        self.run_until(lambda: self.told and not thread.is_alive())
        ours = next(s for s in segments(self.tap.sent) if s.flags == TCP_SYN)
        theirs = next(s for s in segments(self.tap.heard) if s.flags == TCP_SYN)
        # the same options in the same places: MSS, SACK, timestamps; the window scale depends
        # on the kernel's memory settings (net.ipv4.tcp_rmem)
        self.assertEqual(len(ours.options), len(theirs.options))
        self.assertEqual(ours.options[:8], theirs.options[:8])
        self.assertEqual(ours.options[16:19], theirs.options[16:19])
        self.assertEqual(ours.window, theirs.window)
        self.assertFalse(any(s.flags & (TCP_RST | TCP_FIN) for s in segments(self.tap.sent)
                             if s.sport != 81))


if __name__ == '__main__':
    unittest.main()
