"""What the TCP tests share: a lab with one device of each system, and the owner of a
connection that keeps what it hears."""

from __future__ import annotations

import unittest
from ipaddress import IPv4Interface

from helpers import cable, ip, two_lans

from netlabs.engine.events import Hop, Note
from netlabs.engine.scheduler import SECOND
from netlabs.lab import Lab
from netlabs.net.packets import Ipv4, Tcp


class Talk:
    """What a connection's owner heard."""

    def __init__(self) -> None:
        self.opened = False
        self.data = b''
        self.why = None
        self.at = None  # the lab time it ended
        self.connection = None

    def handlers(self) -> dict:
        return {'on_open': self._open, 'on_data': self._data, 'on_close': self._close}

    def accept(self, connection) -> None:
        self.connection = connection
        connection.on_data, connection.on_close = self._data, self._close
        self.opened = True

    def _open(self, connection) -> None:
        self.opened = True

    def _data(self, connection, data: bytes) -> None:
        self.data += data

    def _close(self, connection, why: str) -> None:
        self.why, self.at = why, connection.clock.now


class Bench(unittest.TestCase):
    """PC1 (Windows) - SW1 - R1 - SW2 - PC2, and an Ubuntu server on PC1's switch."""

    def setUp(self) -> None:
        self.lab = Lab()
        self.router = two_lans(self.lab)
        self.windows, self.far = self.lab.devices['PC1'], self.lab.devices['PC2']
        self.linux = self.lab.add('ubuntu-server', 'LINUX')
        self.linux.configure(IPv4Interface('192.168.1.20/24'), ip('192.168.1.1'))
        cable(self.lab, 'LINUX', 'enp1s0', 'SW1', 'FastEthernet0/2')
        self.lab.run(40)  # the switches' ports forward
        self.frames, self.notes = [], []
        self.lab.fabric.listeners.append(self.hear)
        self.client, self.server = Talk(), Talk()

    def hear(self, event) -> None:
        if isinstance(event, Note):
            self.notes.append((event.code, event.device.name))
        if isinstance(event, Hop) and isinstance(event.frame.payload, Ipv4):
            self.frames.append((event.sender.device.name, event.frame.payload))

    def sent(self, name: str) -> list[Tcp]:
        """The segments device NAME put on its cable."""
        return [packet.payload for who, packet in self.frames
                if who == name and isinstance(packet.payload, Tcp)]

    def connect(self, device, dst: str, port: int = 80, seconds: float = 0):
        self.start = self.lab.clock.now
        connection = device.tcp.connect(ip(dst), port, **self.client.handlers())
        if seconds:
            self.lab.run(seconds)
        return connection

    def seconds(self) -> float:
        return round((self.client.at - self.start) / SECOND, 1)
