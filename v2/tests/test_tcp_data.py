"""TCP's data between the lab's devices: whole and in order whatever is lost on the way, within
the window the other side offers, and the ways a connection ends."""

from __future__ import annotations

import random
import unittest
from ipaddress import IPv4Interface

from helpers import cable, ip
from tcp_bench import Bench, Talk

from netlabs.devices.tcp_sender import MODULUS
from netlabs.engine.scheduler import SECOND
from netlabs.net.packets import TCP_ACK, TCP_FIN, TCP_PSH, TCP_RST, Ipv4, Tcp

TEXT = bytes(range(256)) * 80  # 20 480 bytes


def _near_the_end(first: int, end: int | None = None) -> int:
    """In place of random.randrange: sequence numbers that soon go round."""
    return first - 3000 if end is None else first


class DataTest(Bench):
    def exchange(self, client, server, dst: str, seconds: float = 60) -> None:
        """CLIENT sends the text and finishes; the server sends it back, reversed."""
        self.client, self.server = Talk(), Talk()

        def finish(connection) -> None:
            connection.send(self.server.data[::-1])
            connection.close()

        def accept(connection) -> None:
            self.server.accept(connection)
            connection.on_finish = finish

        server.tcp.listen(80, accept)
        connection = self.connect(client, dst)
        connection.send(TEXT)
        connection.close()
        self.lab.run(seconds)
        self.assertEqual((self.client.why, self.server.why), ('closed', 'closed'))
        self.assertEqual((self.server.data, self.client.data), (TEXT, TEXT[::-1]))

    def test_both_ways_then_the_two_ends(self):
        self.exchange(self.windows, self.linux, '192.168.1.20', seconds=5)
        sent = self.sent('PC1')
        self.assertLessEqual(max(len(s.data) for s in sent), 1460)
        last = next(s for s in sent if s.flags & TCP_FIN)
        self.assertEqual(last.flags, TCP_FIN | TCP_PSH | TCP_ACK)  # with the end of the text
        self.assertEqual(self.linux.tcp.connections, {})
        waiting, = self.windows.tcp.connections.values()  # the first to close waits (2 MSL)
        self.assertEqual(waiting.state, 'TIME_WAIT')
        self.lab.run(130)
        self.assertEqual(self.windows.tcp.connections, {})

    def test_the_window_of_a_router_is_never_overrun(self):
        self.exchange(self.linux, self.router, '192.168.1.1', seconds=10)
        ahead, acknowledged = 0, None
        for who, packet in self.frames:
            segment = packet.payload
            if not isinstance(segment, Tcp):
                continue
            if who == 'R1' and segment.flags & TCP_ACK:
                acknowledged = segment.ack
            elif who == 'LINUX' and acknowledged is not None and segment.data:
                ahead = max(ahead, (segment.seq + len(segment.data) - acknowledged) % MODULUS)
        self.assertLessEqual(ahead, 4128)
        self.assertGreater(ahead, 2000)

    def test_whatever_frame_is_lost(self):
        """The nth segment on the client's cable is lost, for every n, one at a time."""
        interface = self.linux.interface
        for receives in (False, True):
            lost = 0
            while True:
                count = self.lose(interface, lost, receives)
                self.exchange(self.linux, self.windows, '192.168.1.10', seconds=70)
                if count() <= lost:
                    break  # there was no such segment: they were all tried
                lost += 1
            self.assertGreater(lost, 10)

    def lose(self, interface, number: int, receives: bool):
        """Lose segment NUMBER of those INTERFACE sends (or receives); returns their count."""
        seen = [0]

        def passes(frame) -> bool:
            if isinstance(frame.payload, Ipv4) and isinstance(frame.payload.payload, Tcp):
                seen[0] += 1
                return seen[0] != number + 1
            return True

        device = self.linux
        if receives:
            interface._transmit = device.nic.send
            device.receive = lambda frame, port: \
                type(device).receive(device, frame, port) if passes(frame) else None
        else:
            interface._transmit = lambda frame: device.nic.send(frame) if passes(frame) else True
        return lambda: seen[0]

    def test_one_loss_in_five(self):
        interface, seen = self.linux.interface, [0]

        def transmit(frame) -> bool:
            seen[0] += 1
            return True if seen[0] % 5 == 0 else self.linux.nic.send(frame)

        interface._transmit = transmit
        self.exchange(self.linux, self.windows, '192.168.1.10', seconds=300)

    def test_both_talk_over_a_cable_that_loses_and_mixes(self):
        """Both sides send at once; segments are lost, doubled or late, at random (the same
        ones every run). An acknowledgment sent while old data goes again must still count."""
        for seed in range(40):
            chance = random.Random(seed)
            self.client, self.server = Talk(), Talk()
            self.unsteady(self.linux, chance)
            self.unsteady(self.windows, chance)
            self.windows.tcp.listen(80, self.server.accept)
            connection = self.connect(self.linux, '192.168.1.10')
            connection.send(TEXT)
            self.lab.run(30)
            self.server.connection.send(TEXT[::-1])
            connection.send(TEXT)
            self.lab.run(200)
            self.assertEqual(self.server.data, TEXT * 2, seed)
            self.assertEqual(self.client.data, TEXT[::-1], seed)
            connection.close()
            self.server.connection.close()
            self.lab.run(200)
            self.assertEqual((self.client.why, self.server.why), ('closed', 'closed'), seed)

    def test_acknowledgments_lost_both_ways(self):
        """Both sides send again what the other already has. Their acknowledgments must bear
        the highest number, or each takes the other's for a late segment, for ever."""
        self.linux.tcp.listen(80, self.server.accept)
        connection = self.connect(self.windows, '192.168.1.20', seconds=1)
        until = self.lab.clock.now + 350_000
        for device in (self.linux, self.windows):
            def transmit(frame, device=device) -> bool:
                lost = self.lab.clock.now < until and not frame.payload.payload.data
                return True if lost else device.nic.send(frame)
            device.interface._transmit = transmit
        connection.send(TEXT[:4000])
        self.server.connection.send(TEXT[:4000])
        self.lab.run(3)
        self.assertEqual((self.client.data, self.server.data), (TEXT[:4000], TEXT[:4000]))
        self.assertFalse(connection.sender.waiting())
        self.assertFalse(self.server.connection.sender.waiting())

    def test_timestamps_tell_the_delay_after_a_loss(self):
        """Everything still to acknowledge was sent twice: without the timestamps, the wait
        that doubled at each try would stay as long until the end."""
        server = self.lab.add('ubuntu-server', 'LINUX2')
        server.configure(IPv4Interface('192.168.1.21/24'), ip('192.168.1.1'))
        cable(self.lab, 'LINUX2', 'enp1s0', 'SW1', 'FastEthernet0/3')
        self.lab.run(40)
        server.tcp.listen(80, self.server.accept)
        connection = self.connect(self.linux, '192.168.1.21', seconds=1)
        until = self.lab.clock.now + 20 * SECOND
        send = self.linux.nic.send
        self.linux.interface._transmit = \
            lambda frame: True if self.lab.clock.now < until else send(frame)
        connection.send(TEXT[:14_000])
        self.lab.run(30)
        self.assertEqual(self.server.data, TEXT[:14_000])
        self.assertLess(connection.sender.rto, SECOND)

    def unsteady(self, device, chance: random.Random) -> None:
        def transmit(frame) -> bool:
            luck = chance.random()
            if luck > 0.95:
                return True  # lost
            if luck > 0.85:
                self.lab.clock.call_later(chance.randrange(1, 30_000), device.nic.send, frame)
            return device.nic.send(frame) if luck < 0.9 else True  # on time, or late

        device.interface._transmit = transmit

    def test_the_other_side_may_talk_long_after_us(self):
        self.linux.tcp.listen(80, self.server.accept)
        connection = self.connect(self.windows, '192.168.1.20', seconds=1)
        self.server.connection.on_finish = lambda c: None
        connection.close()
        self.lab.run(600)
        self.server.connection.send(b'enfin')
        self.server.connection.close()
        self.lab.run(1)
        self.assertEqual((self.client.data, self.client.why), (b'enfin', 'closed'))

    def test_sequence_numbers_go_round(self):
        for device in (self.linux, self.windows):
            device.tcp.random.randrange = _near_the_end
        self.exchange(self.linux, self.windows, '192.168.1.10', seconds=70)
        numbers = [s.seq for s in self.sent('LINUX')]
        self.assertTrue(min(numbers) < 100_000 and max(numbers) > MODULUS - 4000)

    def test_a_lost_segment_goes_again_before_the_timeout(self):
        """Three acknowledgments of the same byte are enough (fast retransmit)."""
        self.lose(self.linux.interface, 4, False)
        self.exchange(self.linux, self.windows, '192.168.1.10', seconds=70)
        again = [note for note in self.notes if note == ('tcp.again', 'LINUX')]
        self.assertEqual(len(again), 1)
        self.assertLess(self.server.at - self.start, 0.15 * SECOND)

    def test_nobody_acknowledges_any_more(self):
        self.linux.tcp.listen(80, self.server.accept)
        connection = self.connect(self.windows, '192.168.1.20', seconds=1)
        self.linux.tcp.reset()
        self.linux.stack.protocols.clear()
        self.frames.clear()
        connection.send(b'allo')
        self.lab.run(60)
        self.assertEqual(self.client.why, 'timeout')
        self.assertEqual(len(self.sent('PC1')), 6)  # once, then five times again

    def test_an_rst_cuts_it(self):
        self.linux.tcp.listen(80, self.server.accept)
        connection = self.connect(self.windows, '192.168.1.20', seconds=1)
        self.server.connection.abort()
        self.lab.run(1)
        self.assertEqual((self.server.why, self.client.why), ('aborted', 'reset'))
        self.assertRaises(ValueError, connection.send, b'trop tard')

    def test_a_restarted_machine_refuses_the_old_connection(self):
        self.linux.tcp.listen(80, self.server.accept)
        connection = self.connect(self.windows, '192.168.1.20', seconds=1)
        self.linux.tcp.reset()
        connection.send(b'allo')
        self.lab.run(1)
        self.assertEqual((self.client.why, self.server.why), ('reset', None))
        self.assertEqual(self.sent('LINUX')[-1].flags, TCP_RST)

    def test_both_close_at_once(self):
        self.linux.tcp.listen(80, self.server.accept)
        connection = self.connect(self.windows, '192.168.1.20', seconds=1)
        connection.close()
        self.server.connection.close()
        self.lab.run(1)
        self.assertEqual((self.client.why, self.server.why), ('closed', 'closed'))
        self.lab.run(130)
        self.assertEqual((self.linux.tcp.connections, self.windows.tcp.connections), ({}, {}))

    def test_a_window_that_shuts_then_opens(self):
        self.linux.tcp.listen(80, self.server.accept)
        connection = self.connect(self.windows, '192.168.1.20', seconds=1)
        self.server.connection._room = 0
        self.server.connection._acknowledge()
        self.lab.run(1)
        connection.send(b'patience')
        self.lab.run(20)
        self.assertEqual((self.server.data, self.client.why), (b'', None))
        self.server.connection.send(b'je lis bientot')
        self.lab.run(1)
        self.assertEqual(self.client.data, b'je lis bientot')
        self.assertFalse(self.server.connection.sender.waiting())
        self.server.connection._room = 65160
        self.server.connection._acknowledge()
        self.lab.run(1)
        self.assertEqual(self.server.data, b'patience')

    def test_a_device_that_leaves_the_lab_stops(self):
        self.connect(self.linux, '192.168.1.99')
        self.lab.remove('LINUX')
        self.frames.clear()
        self.lab.run(10)
        self.assertEqual((self.sent('LINUX'), self.client.why), ([], None))


if __name__ == '__main__':
    unittest.main()
