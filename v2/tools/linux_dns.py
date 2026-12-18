"""The DNS server of tools/capture_linux.py: it answers A questions for RECORDS, and « no such
name » to anything else (PTR questions too).

    python3 tools/linux_dns.py ADDRESS
"""

from __future__ import annotations

import socket
import struct
import sys

RECORDS = {'pc2.lab.test': '10.2.2.10'}


def dns_server(address: str) -> None:
    """Answer A queries for RECORDS; anything else: no such name (PTR included)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((address, 53))
    while True:
        data, peer = sock.recvfrom(512)
        position, labels = 12, []
        while data[position]:
            length = data[position]
            labels.append(data[position + 1:position + 1 + length].decode())
            position += 1 + length
        kind = struct.unpack('!H', data[position + 1:position + 3])[0]
        question = data[12:position + 5]
        name = '.'.join(labels).lower()
        found = name in RECORDS
        answer = b''
        if found and kind == 1:
            answer = (b'\xc0\x0c' + struct.pack('!HHIH', 1, 1, 300, 4)
                      + socket.inet_aton(RECORDS[name]))
        flags = 0x8180 | (0 if found else 3)
        head = data[:2] + struct.pack('!HHHHH', flags, 1, 1 if answer else 0, 0, 0)
        sock.sendto(head + question + answer, peer)


if __name__ == '__main__':
    dns_server(sys.argv[1])
