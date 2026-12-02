"""Read a probe's complete Ethernet records from an append-only QEMU capture."""
from dataclasses import dataclass
import os
from pathlib import Path
import socket
import struct


def ethernet(frame):
    """Decode only fields present in the captured frame, keeping opaque traffic intact."""
    info = {'source': '', 'destination': '', 'protocol': 'Ethernet', 'vlan': None}
    if len(frame) < 14:
        return info
    info['source'] = info['source_mac'] = frame[6:12].hex(':')
    info['destination'] = info['destination_mac'] = frame[:6].hex(':')
    kind = int.from_bytes(frame[12:14], 'big')
    pos = 14
    if kind == 0x8100 and len(frame) >= 18:
        tci, kind = struct.unpack_from('!HH', frame, pos)
        info['vlan'] = tci & 0xfff
        pos += 4
    if kind == 0x0806:
        info['protocol'] = 'ARP'
    if kind == 0x86dd:
        info['protocol'] = 'IPv6'
    if kind != 0x0800 or len(frame) < pos + 20 or frame[pos] >> 4 != 4:
        return info
    length = (frame[pos] & 15) * 4
    if length < 20 or len(frame) < pos + length:
        return info
    protocol = frame[pos + 9]
    info.update(source=socket.inet_ntoa(frame[pos + 12:pos + 16]),
                destination=socket.inet_ntoa(frame[pos + 16:pos + 20]),
                protocol={1: 'ICMP', 6: 'TCP', 17: 'UDP', 50: 'ESP'}.get(protocol, 'IPv4'))
    fragment = struct.unpack_from('!H', frame, pos + 6)[0] & 0x1fff
    ip_length = struct.unpack_from('!H', frame, pos + 2)[0]
    body = frame[pos + length:pos + ip_length]
    if fragment:
        return info
    if protocol in (6, 17) and len(body) >= 4:
        info['sport'], info['dport'] = struct.unpack_from('!HH', body)
    if protocol == 6 and len(body) >= 20:
        info['flags'] = [name for bit, name in enumerate(('FIN', 'SYN', 'RST', 'PSH', 'ACK', 'URG', 'ECE', 'CWR'))
                         if body[13] & (1 << bit)]
    if protocol == 50 and len(body) >= 8:
        spi, info['sequence'] = struct.unpack_from('!II', body)
        info['spi'] = f'0x{spi:08x}'
    if protocol == 1 and len(body) >= 8:
        info['icmp_type'] = body[0]
        if body[0] in (0, 8):
            info['sequence'] = struct.unpack_from('!H', body, 6)[0]
    return info


@dataclass
class Capture:
    data: bytes
    frames: list


class WireLog:
    def __init__(self, path):
        self.path = Path(path)
        self.offset = 24

    def mark(self):
        return self.path.stat().st_size

    def since(self, start):
        """Exclude records that started before the probe or were unfinished when it ended."""
        with self.path.open('rb') as source:
            end = os.fstat(source.fileno()).st_size
            header = source.read(24)
            endian = {b'\xd4\xc3\xb2\xa1': '<', b'\xa1\xb2\xc3\xd4': '>'}.get(header[:4])
            if len(header) != 24 or endian is None:
                raise ValueError('Invalid QEMU PCAP header')
            major, minor, _, _, snaplen, link = struct.unpack(endian + 'HHIIII', header[4:])
            if (major, minor, link) != (2, 4, 1) or not snaplen:
                raise ValueError('Expected Ethernet PCAP 2.4')
            result = bytearray(header)
            frames = []
            source.seek(self.offset)
            while self.offset + 16 <= end:
                record = source.read(16)
                sec, usec, size, original = struct.unpack(endian + 'IIII', record)
                if size > snaplen or size > original or usec >= 1000000:
                    raise ValueError('Invalid QEMU packet record')
                next_record = self.offset + 16 + size
                if next_record > end:
                    break
                if self.offset >= start:
                    frame = source.read(size)
                    frames.append(dict(ethernet(frame), number=len(frames)+1, time_us=sec*1000000+usec,
                                       length=original, captured_length=size))
                    result.extend(record)
                    result.extend(frame)
                else:
                    source.seek(size, 1)
                self.offset = next_record
        return Capture(bytes(result), frames)


def check_trunk(frames, policy):
    """Match each client SYN to the return SYN/ACK on its specific tagged flow."""
    server = '172.16.0.10'
    for tag in (10, 20):
        client = f'192.168.{tag}.10'
        packets = [f for f in frames if f['protocol'] == 'TCP' and f['vlan'] == tag and 'SYN' in f.get('flags', ())]
        sent = {f['sport'] for f in packets if f['source'] == client and f['destination'] == server
                and f['dport'] == 443 and 'ACK' not in f['flags']}
        replied = any(f['source'] == server and f['destination'] == client and f['sport'] == 443
                      and f['dport'] in sent and 'ACK' in f['flags'] for f in packets)
        if not sent or replied != (tag == 10 or policy == 'allow'):
            raise RuntimeError(f'Trunk verification failed on VLAN {tag}: SYN ports={sorted(sent)}, SYN/ACK={replied}')
