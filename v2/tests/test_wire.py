"""Frames as real bytes: real captures come back bit for bit, and the lab's own frames are
what a capture of real devices would show."""

from __future__ import annotations

import struct
import unittest
from dataclasses import replace
from pathlib import Path

from helpers import Cmd, Console, ip, two_lans

from netlabs.devices.acl import ExtendedEntry
from netlabs.engine.events import Hop
from netlabs.lab import Lab
from netlabs.net import pcap, wire, wire_dhcp, wire_tcp
from netlabs.net.dhcp import DISCOVER, Dhcp
from netlabs.net.dns import Dns
from netlabs.net.mac import Mac
from netlabs.net.ospf import (IOS_LLS, PROTO_OSPF, Dbd, Described, Hello, Lsu, Ospf,
                               RouterBody)
from netlabs.net.packets import (ETHERTYPE_IPV4, PROTO_TCP, PROTO_UDP, Frame, Icmp, Ipv4, Raw,
                                 Tcp, Udp, protocol_name, tcp_flags, transport_ports)
from netlabs.project import load

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
# frames of real Alpine and FRRouting machines (the Fusion captures, evidence/*.pcap) and of
# a Linux 6.18 kernel answering a traceroute (tests/test_wire_linux.py)
REAL = pcap.load((HERE / 'captures/real.pcap').read_bytes())
MAC_A, MAC_B = Mac.parse('02:00:00:00:00:0a'), Mac.parse('02:00:00:00:00:0b')


def frames(sample: str, *typed: tuple[str, str], seconds: float = 5) -> list[Frame]:
    """Every frame on a cable while SAMPLE runs and its consoles take TYPED lines."""
    project = load(str(ROOT / 'labs' / sample))
    heard = []
    project.lab.fabric.listeners.append(
        lambda event: heard.append(event.frame) if isinstance(event, Hop) else None)
    project.lab.run(seconds)
    for name, line in typed:
        session = project.systems[name].session()
        if hasattr(session, 'mode'):
            session.mode = 'enable'
        reply = session.execute(line)
        if reply.job is not None:
            project.lab.run_while(lambda: not reply.job.done)
    return heard


class RealCaptureTest(unittest.TestCase):
    def test_every_frame_comes_back_bit_for_bit(self):
        names = set()
        for _, data in REAL:
            frame = wire.decode(data)
            names.add(protocol_name(frame))
            self.assertEqual(wire.encode(frame), data.ljust(60, b'\0'))
            self.assertEqual(frame.size, max(64, len(data) + 4))
        self.assertEqual(names, {'ARP', 'ICMP', 'OSPF', 'UDP', 'DNS', 'TCP', 'IGMP', 'EIGRP',
                                 'LLC'})

    def decoded(self, kind) -> list:
        found = [wire.decode(data) for _, data in REAL]
        return [frame.payload.payload for frame in found if isinstance(frame.payload, Ipv4)
                and isinstance(frame.payload.payload, kind)]

    def test_frr_ospf_is_read(self):
        packets = self.decoded(Ospf)
        hello = next(p.body for p in packets if isinstance(p.body, Hello))
        self.assertEqual((hello.hello, hello.dead, hello.options, hello.lls), (1, 4, 0x02, b''))
        dbds = [p.body for p in packets if isinstance(p.body, Dbd)]
        self.assertEqual(dbds[0].flags & 0x07, 0x07)  # I, M and MS: the first of an exchange
        self.assertTrue(all(isinstance(lsa.body, Described)
                            for dbd in dbds for lsa in dbd.headers))
        update = next(p.body for p in packets if isinstance(p.body, Lsu))
        self.assertIsInstance(update.lsas[0].body, RouterBody)

    def test_what_the_lab_does_not_read_stays_raw(self):
        for _, data in REAL:
            frame = wire.decode(data)
            packet = frame.payload
            if protocol_name(frame) == 'LLC':  # IS-IS, in IEEE 802.3 frames
                self.assertLessEqual(frame.ethertype, 1500)
            if isinstance(packet, Ipv4) and isinstance(packet.payload, Udp):
                self.assertIsInstance(packet.payload.payload, (Raw, Dns, type(None)))  # RIP

    def test_dns_is_read(self):
        messages = [m for m in self.decoded(Udp) if isinstance(m.payload, Dns)]
        self.assertTrue(messages)
        for datagram in messages:
            message = datagram.payload
            self.assertIsNone(message.wire)  # its own bytes, written again the same way
            self.assertEqual(message.questions[0].name, 'portal.test')

    def test_tcp_is_read(self):
        segments = self.decoded(Tcp)
        self.assertEqual([(s.flags, s.window) for s in segments[:1]], [(0x02, 64240)])
        self.assertEqual({s.flags for s in segments}, {0x02, 0x12, 0x04})  # SYN, SYN-ACK, RST
        self.assertEqual(wire_tcp.read_options(segments[0].options).mss, 1460)

    def test_a_linux_error_quotes_the_whole_probe(self):
        errors = [icmp for icmp in self.decoded(Icmp) if icmp.is_error]
        self.assertEqual(len(errors), 2)
        quoted = errors[0].quoted
        self.assertIsInstance(quoted.payload, Udp)
        self.assertGreaterEqual(quoted.payload.dport, 33434)
        self.assertEqual(len(errors[0].quote), quoted.size)  # Linux quotes it all


class LabFramesTest(unittest.TestCase):
    def check(self, heard: list[Frame]) -> set[str]:
        """Each frame's bytes have the lengths its sizes say, and read back the same."""
        names = set()
        for frame in heard:
            data = wire.encode(frame)
            self.assertEqual(len(data), max(60, frame.content))
            again = wire.decode(data)
            self.assertEqual(wire.encode(again), data)
            self.assertEqual(again.payload.size, frame.payload.size)
            names.add(protocol_name(frame))
        return names

    def test_every_sample_frame(self):
        self.assertIn('DHCP', self.check(frames('05-dhcp.netlab', seconds=20)))
        names = self.check(frames('07-vxlan.netlab', ('PC1', 'ping 192.168.10.12')))
        self.assertIn('VXLAN', names)
        names = self.check(frames('09-ospf.netlab', ('R1', 'traceroute 192.168.3.10'),
                                  seconds=70))
        self.assertTrue({'OSPF', 'UDP', 'ICMP'} <= names)

    def test_an_ios_hello_as_a_real_capture_shows_it(self):
        # a real IOS router's Hello, as Wireshark decoded it (PeterLW/ECE461-Internetworking,
        # lab3/exec_6): from its fields, the same lengths and the same three checksums
        hello = Hello(ip('255.255.255.0'), 10, 1, 40, ip('10.0.3.2'), ip('10.0.3.3'),
                      (ip('10.0.4.3'),))
        ospf = Ospf(ip('10.0.3.2'), ip('0.0.0.1'), hello)
        data = wire.ipv4(Ipv4(ip('10.0.3.2'), ip('224.0.0.5'), PROTO_OSPF, ospf, 1, 0x01CA,
                              0xC0))
        self.assertEqual((len(data), data[22:24].hex()), (80, '0030'))
        self.assertEqual((data[10:12].hex(), data[32:34].hex()), ('c9c4', 'b78f'))
        self.assertEqual(data[-12:].hex(), 'fff6000300010004' '00000001')  # LLS: LR
        self.assertEqual(data[-12:], IOS_LLS)
        lab_hello = next(frame for frame in frames('09-ospf.netlab', seconds=12)
                         if protocol_name(frame) == 'OSPF'
                         and isinstance(frame.payload.payload.body, Hello))
        sent = wire.encode(lab_hello)
        self.assertEqual((sent[15], sent[22]), (0xC0, 1))  # precedence 6, TTL 1
        self.assertEqual(sent[14 + 20 + 24 + 6], 0x12)  # options: L and E

    def test_echo_data_as_windows_and_ios_send_it(self):
        lab = Lab()
        router = two_lans(lab)
        heard = []
        lab.fabric.listeners.append(lambda e: heard.append(e.frame) if isinstance(e, Hop) else 0)
        Cmd(lab, 'PC1').type('ping -n 1 192.168.2.10')
        console = Console(lab, router.name)
        console.type('enable', 'ping 192.168.2.10')
        echoes = [f.payload.payload for f in heard if isinstance(f.payload, Ipv4)
                  and isinstance(f.payload.payload, Icmp) and not f.payload.payload.is_error]
        windows = wire.encode(next(f for f in heard if isinstance(f.payload, Ipv4)))
        self.assertIn(b'abcdefghijklmnopqrstuvwabcdefghi', windows)
        self.assertTrue(any(e.content == b'\xab\xcd' * 36 for e in echoes))
        replies = [e for e in echoes if e.type == 0]
        self.assertTrue(all(r.content in (b'abcdefghijklmnopqrstuvwabcdefghi', b'\xab\xcd' * 36)
                            for r in replies))


class CodecTest(unittest.TestCase):
    def test_dhcp_keeps_what_the_lab_does_not_read(self):
        options = bytes([53, 1, 1, 0, 61, 7, 1]) + bytes(6) + bytes([55, 3, 1, 3, 6]) \
            + bytes([12, 0, 255])
        data = struct.pack('!BBBBIHH', 1, 1, 6, 0, 0x1234, 3, 0x8000) + bytes(16) \
            + bytes(16) + bytes(192) + wire_dhcp.COOKIE + options + bytes(9)
        message = wire_dhcp.decode(data)
        self.assertEqual((message.kind, message.client_id, message.secs), (DISCOVER, True, 3))
        self.assertEqual(message.extra, ((55, b'\x01\x03\x06'), (12, b'')))
        self.assertEqual(message.order, (53, 0, 61, 55, 12))
        self.assertEqual(wire_dhcp.encode(message), data)
        self.assertIsNone(wire_dhcp.decode(data[:-1] + b'\x01'))  # bytes after the end

    def test_dhcp_built_by_the_lab(self):
        message = Dhcp(1, DISCOVER, 7, MAC_A, hostname='PC1', client_id=True)
        data = wire_dhcp.encode(message)
        self.assertEqual(len(data), message.size)
        self.assertEqual(data[240:243], bytes([53, 1, 1]))
        back = wire_dhcp.decode(data)
        self.assertEqual(replace(back, order=(), length=0), message)

    def test_a_translated_quote_keeps_a_right_checksum(self):
        def udp(src, sport):
            packet = Ipv4(ip(src), ip('8.8.8.8'), PROTO_UDP, Udp(sport, 33434, 12,
                                                                Raw(b'probe-data!!')))
            return wire.ipv4(packet)

        inside, outside = udp('192.168.1.10', 49152), udp('203.0.113.5', 1024)
        error = Icmp(3, 3, quoted=wire._quoted(outside), quote=outside)
        translated = replace(error, quoted=wire._quoted(inside))
        self.assertEqual(wire._icmp(translated)[8:], inside)  # what the inside host sent

    def test_a_translated_tcp_quote_keeps_a_right_checksum(self):
        def tcp(src, sport):
            return wire.ipv4(Ipv4(ip(src), ip('8.8.8.8'), PROTO_TCP,
                                  Tcp(sport, 80, 1000, 0, 0x02, 64240)))

        inside, outside = tcp('192.168.1.10', 49152), tcp('203.0.113.5', 1024)
        for length in (28, 40):  # what a router quotes, and what Linux does
            error = Icmp(3, 13, quoted=wire._quoted(outside[:length]), quote=outside[:length])
            translated = replace(error, quoted=wire._quoted(inside[:length]))
            self.assertEqual(wire._icmp(translated)[8:], inside[:length])

    def test_ports_and_flags_of_raw_tcp(self):
        segment = struct.pack('!HHIIBBH', 51000, 23, 1, 2, 0x50, 0x10, 512) + bytes(4)
        packet = Ipv4(ip('10.0.0.1'), ip('10.0.0.2'), PROTO_TCP, Raw(segment))
        self.assertEqual((transport_ports(packet), tcp_flags(packet)), ((51000, 23), 0x10))
        telnet = ExtendedEntry(10, False, PROTO_TCP, ip('0.0.0.0'), ip('255.255.255.255'),
                               ip('0.0.0.0'), ip('255.255.255.255'), established=True)
        self.assertTrue(telnet.applies_to(packet))
        later = replace(packet, frag=10)
        self.assertIsNone(transport_ports(later))
        read = replace(packet, payload=Tcp(51000, 23, 1, 2, 0x10, 512))
        self.assertEqual((transport_ports(read), tcp_flags(read)), ((51000, 23), 0x10))
        self.assertTrue(telnet.applies_to(read))
        self.assertFalse(telnet.applies_to(replace(read, payload=Tcp(51000, 23, 1, flags=2))))

    def test_a_segment_the_lab_cannot_read_stays_raw(self):
        segment = Tcp(51000, 80, 0xFFFFFFFF, 7, 0x18, 501, b'GET /', b'\x01\x01\x01\x00', 9, 1)
        data = wire.ipv4(Ipv4(ip('10.0.0.1'), ip('10.0.0.2'), PROTO_TCP, segment))

        def read(changed: bytes):
            body = changed[20:]
            return wire._transport_in(PROTO_TCP, body, ip('10.0.0.1'), ip('10.0.0.2'))

        self.assertEqual(read(data), segment)
        wrong = data[:-1] + b'?'
        self.assertEqual(read(wrong), Raw(wrong[20:]))  # its checksum
        offset = data[:32] + b'\x41' + data[33:]
        self.assertEqual(read(offset), Raw(offset[20:]))  # a header shorter than twenty bytes
        self.assertEqual(read(data[:39]), Raw(data[20:39]))

    def test_broken_options_end_the_reading(self):
        read = wire_tcp.read_options
        self.assertEqual(read(b'\x02\x04\x05\xb4\x03\x00'), wire_tcp.Options(mss=1460))
        self.assertEqual(read(b'\x01\x04\x02\x08\x0a\x00'), wire_tcp.Options(sack=True))
        self.assertEqual(read(b'\x03\x03\x63\x00\x02\x04\x05\xb4'), wire_tcp.Options(scale=14))

    def test_short_and_tagged_frames(self):
        frame = Frame(MAC_A, MAC_B, 0x88CC, Raw(b'lldp'), vlan=20, pcp=0b1010)  # priority 5
        data = wire.encode(frame)
        self.assertEqual(data[12:16], bytes.fromhex('8100a014'))
        self.assertEqual(len(data), 60)
        self.assertEqual(wire.decode(data), replace(frame, payload=Raw(data[18:])))
        self.assertIsNone(wire.decode(b'\0' * 13))
        broken = bytearray(wire.encode(Frame(MAC_A, MAC_B, ETHERTYPE_IPV4, Ipv4(
            ip('10.0.0.1'), ip('10.0.0.2'), PROTO_UDP, Udp(1, 2)))))
        broken[24] ^= 0xFF  # the IP checksum
        self.assertIsInstance(wire.decode(bytes(broken)).payload, Raw)

    def test_pcap_files(self):
        records = [(1_500_000, b'\x01' * 60), (2_000_001, b'\x02' * 70)]
        self.assertEqual(pcap.load(pcap.dump(records)), records)
        swapped = struct.pack('>IHHiIII', pcap.NANOSECONDS, 2, 4, 0, 0, 65535, 1) \
            + struct.pack('>IIII', 1, 500, 2, 2) + b'ab'
        self.assertEqual(pcap.load(swapped), [(1_000_000, b'ab')])
        with self.assertRaises(ValueError):
            pcap.load(b'not a capture at all....')


if __name__ == '__main__':
    unittest.main()
