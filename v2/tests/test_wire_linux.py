"""The lab's frames against a real Linux kernel, through a TAP interface.

The kernel answers an ARP request, an echo request or a UDP datagram only when every field
and checksum is right, and the lab must read what the kernel sends back (its ARP replies, its
echoes, its ICMP errors that quote a whole packet, its IPv6). Linux only, run as root: the TAP
interface needs CAP_NET_ADMIN, the raw socket CAP_NET_RAW. Skipped elsewhere.
"""

from __future__ import annotations

import os
import select
import socket
import struct
import sys
import time
import unittest

from helpers import Cmd, Console, cable, pc, router_port

from netlabs.engine.scheduler import SECOND
from netlabs.lab import Lab
from netlabs.net import wire
from netlabs.net.packets import ICMP_ECHO_REPLY, Icmp, Ipv4

TUNSETIFF = 0x400454CA
IFF_TAP, IFF_NO_PI, IFF_UP = 0x0002, 0x1000, 0x1
SIOCGIFFLAGS, SIOCSIFFLAGS, SIOCSIFADDR, SIOCSIFNETMASK = 0x8913, 0x8914, 0x8916, 0x891C
KERNEL = '198.18.77.1'  # RFC 2544's benchmarking range: no real network uses it
NAME = f'nltap{os.getpid() % 100000}'
# set by the CI job that runs them as root: there, a test that cannot run fails, unseen never
REQUIRED = os.environ.get('NETLABS_KERNEL_TESTS') == 'required'


def usable() -> bool:
    if not sys.platform.startswith('linux') or os.geteuid() != 0:
        return False
    return os.path.exists('/dev/net/tun')


def _request(name: str, data: bytes = b'') -> bytes:
    return (name.encode().ljust(16, b'\0') + data).ljust(40, b'\0')


def _address(name: str, address: str) -> bytes:
    family = struct.pack('H', socket.AF_INET)  # sockaddr_in: the family in host order
    return _request(name, family + struct.pack('!H4s', 0, socket.inet_aton(address)))


class Tap:
    """A TAP interface whose other end is a lab port: the lab's frames go to the kernel as
    bytes, and the kernel's come back into the lab, the lab's clock kept to real time."""

    def __init__(self, lab: Lab, port) -> None:
        self.fd = os.open('/dev/net/tun', os.O_RDWR | os.O_NONBLOCK)
        try:
            self._configure()
        except OSError:
            os.close(self.fd)
            raise
        self.lab, self.port, self.clock = lab, port, lab.clock
        self.sent, self.heard = [], []
        lab.fabric.external_ports[port] = self._to_kernel
        self.anchor = (time.monotonic(), self.clock.now)
        self.clock.outside.append(self)

    def _configure(self) -> None:
        import fcntl
        fcntl.ioctl(self.fd, TUNSETIFF, _request(NAME, struct.pack('H', IFF_TAP | IFF_NO_PI)))
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as control:
            fcntl.ioctl(control, SIOCSIFADDR, _address(NAME, KERNEL))
            fcntl.ioctl(control, SIOCSIFNETMASK, _address(NAME, '255.255.255.0'))
            answer = fcntl.ioctl(control, SIOCGIFFLAGS, _request(NAME))
            (flags,) = struct.unpack_from('H', answer, 16)
            fcntl.ioctl(control, SIOCSIFFLAGS, _request(NAME, struct.pack('H', flags | IFF_UP)))

    def close(self) -> None:
        self.clock.outside.remove(self)
        os.close(self.fd)

    def _to_kernel(self, frame, port) -> None:
        data = wire.encode(frame)
        self.sent.append(data)
        os.write(self.fd, data)

    def settle(self, until: int | None, wait: bool = True) -> bool:
        """Keep the lab's clock to real time: until UNTIL comes in real time, take what the
        kernel sends, each frame at the lab time it came."""
        wall, start = self.anchor
        deadline = time.monotonic() if until is None else wall + (until - start) / SECOND
        while True:
            timeout = max(0.0, deadline - time.monotonic()) if wait else 0.0
            if not select.select([self.fd], [], [], timeout)[0]:
                return False
            data = os.read(self.fd, 65536)
            self.heard.append(data)
            frame = wire.decode(data)
            arrived = start + int((time.monotonic() - wall) * SECOND)
            self.clock.call_later(max(0, arrived - self.clock.now), self.port.send, frame)
            return False


class KernelBench(unittest.TestCase):
    """A lab whose cable to LINUX goes to the kernel."""

    def setUp(self):
        self.lab = Lab()
        self.outside = pc(self.lab, 'LINUX', '198.18.77.250/24')  # stands for the kernel
        self.outside.dhcp.enabled = False

    def plug(self, name: str, port: str) -> Tap:
        cable(self.lab, name, port, 'LINUX', 'Ethernet')
        tap = Tap(self.lab, self.lab.port('LINUX', 'Ethernet'))
        self.addCleanup(tap.close)
        self.lab.run(0.2)
        return tap


@unittest.skipUnless(usable() or REQUIRED, 'needs Linux, root and /dev/net/tun')
class KernelTest(KernelBench):
    def test_the_kernel_answers_the_pc(self):
        pc(self.lab, 'PC1', '198.18.77.10/24')
        tap = self.plug('PC1', 'Ethernet')
        text = Cmd(self.lab, 'PC1').type(f'ping -n 2 {KERNEL}')
        self.assertIn(f'Réponse de {KERNEL} : octets=32', text)
        self.assertIn('TTL=64', text)  # Linux's own echo reply
        echoes = [frame.payload.payload for frame in map(wire.decode, tap.heard)
                  if isinstance(frame.payload, Ipv4) and isinstance(frame.payload.payload, Icmp)
                  and frame.payload.payload.type == ICMP_ECHO_REPLY]
        self.assertEqual(len(echoes), 2)
        for echo in echoes:  # the data came back, among what else the kernel sends (IPv6...)
            self.assertEqual(echo.content, b'abcdefghijklmnopqrstuvwabcdefghi')

    def test_the_pc_answers_the_kernel(self):
        pc(self.lab, 'PC1', '198.18.77.10/24')
        self.plug('PC1', 'Ethernet')
        sock = socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_ICMP)
        self.addCleanup(sock.close)
        data = bytes(range(56))
        echo = struct.pack('!BBHHH', 8, 0, 0, 0x4C42, 7) + data
        echo = echo[:2] + struct.pack('!H', _sum(echo)) + echo[4:]
        sock.sendto(echo, ('198.18.77.10', 0))
        reply = self.answer(sock, '198.18.77.10')
        self.assertEqual(reply[0], 0)
        self.assertEqual(_sum(reply), 0)
        self.assertEqual(reply[4:8], echo[4:8])
        self.assertEqual(reply[8:], data)  # the data comes back as it went

    def test_the_kernel_ends_the_router_traceroute(self):
        router = self.lab.add('cisco-2911', 'R1')
        router_port(router, 'GigabitEthernet0/0', '198.18.77.2/24')
        self.plug('R1', 'GigabitEthernet0/0')
        console = Console(self.lab, 'R1')
        console.type('enable')
        self.assertIn('.!!!!', console.type(f'ping {KERNEL}'))  # the first waits for ARP
        text = console.type(f'traceroute {KERNEL}')
        self.assertRegex(text, rf'\n  1 {KERNEL} .*\d+ msec')  # its port unreachable
        self.assertNotIn('\n  2 ', text)

    def answer(self, sock, source: str) -> bytes:
        """The ICMP message SOURCE sends to SOCK, the lab moved on meanwhile."""
        for _ in range(200):
            self.lab.run(0.01)
            if select.select([sock], [], [], 0)[0]:
                packet, (sender, _) = sock.recvfrom(2048)
                if sender == source:
                    return packet[(packet[0] & 0x0F) * 4:]
        self.fail(f'no answer from {source}')


def _sum(data: bytes) -> int:
    """RFC 1071's checksum, written here again so that the test does not trust the lab's."""
    total = 0
    for index in range(0, len(data) - 1, 2):
        total += data[index] << 8 | data[index + 1]
    if len(data) % 2:
        total += data[-1] << 8
    while total > 0xFFFF:
        total = (total >> 16) + (total & 0xFFFF)
    return 0xFFFF - total


if __name__ == '__main__':
    unittest.main()
