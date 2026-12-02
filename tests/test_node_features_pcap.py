"""Record boundaries and 802.1Q probe correlation for the campus capture viewer."""
import socket
import struct
import tempfile
from pathlib import Path
import unittest

from experiments.node_features.pcap import WireLog, check_trunk, ethernet


def syn(tag, client_port, reply=False):
    client, server = socket.inet_aton(f'192.168.{tag}.10'), socket.inet_aton('172.16.0.10')
    source, target = (server, client) if reply else (client, server)
    sport, dport = (443, client_port) if reply else (client_port, 443)
    ip = struct.pack('!BBHHHBBH4s4s', 0x45, 0, 40, 1, 0, 64, 6, 0, source, target)
    tcp = struct.pack('!HHIIHHHH', sport, dport, 0, 0, 0x5012 if reply else 0x5002, 1024, 0, 0)
    return bytes(12) + struct.pack('!HHH', 0x8100, tag, 0x0800) + ip + tcp


class CaptureTest(unittest.TestCase):
    def test_window_excludes_a_partial_earlier_record_and_preserves_bytes(self):
        for endian in ('<', '>'):
            with self.subTest(endian=endian), tempfile.TemporaryDirectory() as folder:
                header = struct.pack(endian + 'IHHIIII', 0xa1b2c3d4, 2, 4, 0, 0, 65536, 1)
                frame = syn(10, 54000)
                record = struct.pack(endian + 'IIII', 73, 180, len(frame), len(frame)) + frame
                path = Path(folder) / 'trunk.pcap'
                path.write_bytes(header + record[:12])
                wire = WireLog(path)
                mark = wire.mark()
                self.assertEqual(wire.since(mark).data, header)
                with path.open('ab') as out:
                    out.write(record[12:] + record + record[:-1])
                captured = wire.since(mark)
                self.assertEqual(captured.data, header + record)
                self.assertEqual(len(captured.frames), 1)
                metadata = captured.frames[0]
                self.assertEqual((metadata['time_us'], metadata['vlan'], metadata['flags']), (73000180, 10, ['SYN']))
                with path.open('ab') as out:
                    out.write(record[-1:])
                self.assertEqual(wire.since(wire.mark()).frames, [])

    def test_https_return_must_match_client_port_and_vlan(self):
        probes = [ethernet(syn(10, 50001)), ethernet(syn(10, 50001, True)), ethernet(syn(20, 50002))]
        check_trunk(probes, 'block')
        with self.assertRaises(RuntimeError):
            check_trunk(probes + [ethernet(syn(20, 50100, True))], 'allow')
        replies = probes + [ethernet(syn(20, 50002, True))]
        check_trunk(replies, 'allow')
        with self.assertRaises(RuntimeError):
            check_trunk(replies, 'block')
        replies[-1]['vlan'] = 10
        with self.assertRaises(RuntimeError):
            check_trunk(replies, 'allow')
