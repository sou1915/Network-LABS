"""The real probes: what the system's answers say, read from bytes and texts made here; then,
where this computer allows it, real probes to itself."""

import socket
import struct
import unittest
from ipaddress import IPv4Address

from netlabs.world.command import read_output
from netlabs.world.probes import (ERROR, EXCEEDED, MOST_AT_ONCE, REPLY, TIMEOUT, UNREACHABLE,
                                  Answer, Nowhere, Unsupported, World, best, checksum,
                                  echo_request)
from netlabs.world.sockets import read_error, read_packet
from netlabs.world.windows import IcmpEchoReply, read_reply

HERE = IPv4Address('127.0.0.1')


def ip_packet(src: str, payload: bytes, ttl: int = 57) -> bytes:
    header = struct.pack('!BBHHHBBH4s4s', 0x45, 0, 20 + len(payload), 0, 0, ttl, 1, 0,
                         socket.inet_aton(src), socket.inet_aton('192.168.0.10'))
    return header + payload


def icmp(kind: int, code: int, rest: bytes) -> bytes:
    return struct.pack('!BBH', kind, code, 0) + rest


class BytesTest(unittest.TestCase):
    def test_an_echo_request_as_windows_fills_it(self):
        message = echo_request(0x1234, 7, 32)
        self.assertEqual(message[:2], b'\x08\x00')
        self.assertEqual(struct.unpack('!HH', message[4:8]), (0x1234, 7))
        self.assertEqual(message[8:], b'abcdefghijklmnopqrstuvwabcdefghi')
        self.assertEqual(checksum(message), 0)  # its checksum is right

    def test_a_received_packet_about_our_echo(self):
        reply = ip_packet('8.8.8.8', icmp(0, 0, struct.pack('!HH', 0x1234, 7) + b'abcd'))
        self.assertEqual(read_packet(reply, 0x1234, 7, 0.012),
                         Answer(REPLY, IPv4Address('8.8.8.8'), 0.012, 57))
        self.assertIsNone(read_packet(reply, 0x1234, 8, 0.012))  # another echo's reply
        quoted = ip_packet('192.168.0.10', echo_request(0x1234, 7, 32))[:28]
        exceeded = ip_packet('10.0.0.1', icmp(11, 0, bytes(4) + quoted), ttl=250)
        self.assertEqual(read_packet(exceeded, 0x1234, 7, 0.003),
                         Answer(EXCEEDED, IPv4Address('10.0.0.1'), 0.003, 250, 0))
        port = ip_packet('8.8.8.8', icmp(3, 3, bytes(4) + quoted))
        self.assertEqual(read_packet(port, 0x1234, 7, 0.01).code, 3)
        self.assertIsNone(read_packet(exceeded, 0x1234, 9, 0.003))  # about another echo
        self.assertIsNone(read_packet(reply[:20], 0x1234, 7, 0.0))

    def test_an_error_from_the_error_queue(self):
        # struct sock_extended_err (errno, origin ICMP, type, code...), then who sent it
        error = struct.pack('=IBBBBII', 113, 2, 11, 0, 0, 0, 0)
        offender = struct.pack('=HH4s8x', socket.AF_INET, 0, socket.inet_aton('10.0.0.1'))
        ancillary = [(socket.IPPROTO_IP, 11, error + offender),
                     (socket.IPPROTO_IP, 2, struct.pack('=i', 250))]
        self.assertEqual(read_error(ancillary, 0.004),
                         Answer(EXCEEDED, IPv4Address('10.0.0.1'), 0.004, 250, 0))
        local = struct.pack('=IBBBBII', 90, 1, 0, 0, 0, 0, 0)  # from this computer itself
        self.assertIsNone(read_error([(socket.IPPROTO_IP, 11, local + offender)], 0.0))


class OutputTest(unittest.TestCase):
    """What `ping -c 1` prints, on Linux and on macOS."""

    def test_a_reply(self):
        text = ('PING 8.8.8.8 (8.8.8.8) 32(60) bytes of data.\n'
                '40 bytes from 8.8.8.8: icmp_seq=1 ttl=117 time=12.3 ms\n')
        self.assertEqual(read_output(text, 0.02), Answer(REPLY, IPv4Address('8.8.8.8'),
                                                         0.0123, 117))
        small = '8 bytes from 8.8.8.8: icmp_seq=1 ttl=117\n'  # too little data for a time
        self.assertEqual(read_output(small, 0.02).rtt, 0.02)

    def test_errors_from_routers(self):
        linux = 'From 192.168.0.1 icmp_seq=1 Time to live exceeded\n'
        macos = '36 bytes from 192.168.0.1: Time to live exceeded\n'
        for text in (linux, macos):
            self.assertEqual(read_output(text, 0.005),
                             Answer(EXCEEDED, IPv4Address('192.168.0.1'), 0.005))
        host = 'From 10.0.0.1 icmp_seq=1 Destination Host Unreachable\n'
        self.assertEqual(read_output(host, 0.1),
                         Answer(UNREACHABLE, IPv4Address('10.0.0.1'), 0.1, code=1))
        self.assertEqual(read_output('1 packets transmitted, 0 received\n', 4.0).kind,
                         TIMEOUT)


class WindowsReplyTest(unittest.TestCase):
    """What IcmpSendEcho leaves in its reply buffer."""

    def reply(self, address: str, status: int, rtt: int = 0, ttl: int = 0) -> IcmpEchoReply:
        reply = IcmpEchoReply(Address=struct.unpack('<I', socket.inet_aton(address))[0],
                              Status=status, RoundTripTime=rtt)
        reply.Options.Ttl = ttl
        return reply

    def test_statuses(self):
        self.assertEqual(read_reply(self.reply('8.8.8.8', 0, 12, 117), 1, 0),
                         Answer(REPLY, IPv4Address('8.8.8.8'), 0.012, 117, 0))
        self.assertEqual(read_reply(self.reply('10.0.0.1', 11013, 3, 254), 1, 0).kind,
                         EXCEEDED)
        self.assertEqual(read_reply(self.reply('0.0.0.0', 0), 0, 11010).kind, TIMEOUT)
        self.assertEqual(read_reply(self.reply('0.0.0.0', 0), 0, 11050).kind, ERROR)


class WorldTest(unittest.TestCase):
    def test_without_a_prober_it_says_why(self):
        world = World(Nowhere(['socket ping (Linux) : Operation not permitted']),
                      threads=False)
        self.assertEqual(world.missing(), 'socket ping (Linux) : Operation not permitted')
        self.assertTrue(world.ask('key', 'udp', IPv4Address('8.8.8.8'), 64, 0, 33434))
        self.assertEqual(world.answers.get_nowait(), ('key', Answer(ERROR,
                                                                    reason='unsupported')))

    def test_it_sends_only_so_many_at_once(self):
        world = World(Nowhere([]), threads=False)
        for _ in range(MOST_AT_ONCE):
            self.assertTrue(world.ask(1, 'echo', IPv4Address('8.8.8.8'), 64, 32))
        self.assertFalse(world.ask(1, 'echo', IPv4Address('8.8.8.8'), 64, 32))
        world.taken()
        self.assertTrue(world.ask(1, 'echo', IPv4Address('8.8.8.8'), 64, 32))

    def test_a_prober_that_breaks_still_answers(self):
        class Broken(Nowhere):
            def echo(self, dst, ttl, size, timeout):
                raise ValueError('bad reply')

        world = World(Broken([]), threads=False)
        world.ask('key', 'echo', IPv4Address('8.8.8.8'), 64, 32)
        self.assertEqual(world.answers.get_nowait(), ('key', Answer(ERROR, reason='bad reply')))


class RealProbeTest(unittest.TestCase):
    """This computer's own prober, to itself: skipped where it cannot send real probes."""

    def setUp(self):
        self.prober = best()
        reason = self.prober.missing()
        if reason is not None:
            self.skipTest(f'no real probes on this computer: {reason}')

    def test_an_echo_to_this_computer(self):
        answer = self.prober.echo(HERE, 64, 32, 2.0)
        self.assertEqual((answer.kind, answer.source), (REPLY, HERE))
        self.assertLess(answer.rtt, 2.0)

    def test_a_udp_probe_to_a_closed_port(self):
        try:
            answer = self.prober.udp(HERE, 33434, 64, 0, 2.0)
        except Unsupported:
            self.skipTest(f'{self.prober.name} sends no UDP probes')
        self.assertEqual((answer.kind, answer.source, answer.code), (UNREACHABLE, HERE, 3))


if __name__ == '__main__':
    unittest.main()
