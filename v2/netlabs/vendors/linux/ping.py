"""ping as iputils 20240117 runs it on Ubuntu (ping/ping.c, ping/ping_common.c).

- An echo request leaves every interval (1 s), whatever is still unanswered; icmp_seq counts
  from 1; the data is 56 bytes (a timestamp, then bytes counting up).
- Without a route to the target, ping stops before it starts: "ping: connect: Network is
  unreachable".
- It stops when every request got its reply or its error message; after the last request it
  waits twice the longest round trip (at least the interval) if a reply came, else 10 s
  (-W changes the 10 s). Ctrl+C stops it too.
- An error message prints "From ADDRESS icmp_seq=N" and what it says; the statistics count
  errors apart ("+N errors") and say "pipe N" when N requests were unanswered at once.
- A target given by name shows the names of the addresses that answer, when they have one.
"""

from __future__ import annotations

import itertools
import struct
from ipaddress import IPv4Address
from math import isqrt

from ...cli.grammar import is_ipv4
from ...cli.job import Lines
from ...cli.reply import Reply, fail
from ...engine.scheduler import SECOND
from ...net.packets import (
    ICMP_ECHO_REPLY, ICMP_ECHO_REQUEST, ICMP_TIME_EXCEEDED, ICMP_UNREACHABLE, PROTO_ICMP, Icmp,
)
from . import names
from .options import Bad, getopt, number
from .text import NAME_ERRORS, PING_USAGE, lab_line

UNREACHABLE = {0: 'Destination Net Unreachable', 1: 'Destination Host Unreachable',
               2: 'Destination Protocol Unreachable', 3: 'Destination Port Unreachable',
               9: 'Destination Net Prohibited', 10: 'Destination Host Prohibited',
               13: 'Packet filtered'}
EXCEEDED = {0: 'Time to live exceeded', 1: 'Frag reassembly time exceeded'}
TIMEVAL = 16  # the timestamp at the start of the data (struct timeval)
_IDENTS = itertools.count(0x5A00)  # the echo identifiers, the same every run


def ping(session, args: list[str]) -> Reply:
    try:
        options, targets = getopt(args, flags='nq4', valued='ciWst')
        settings = _settings(options)
    except Bad as bad:
        return fail(lab_line(bad.key, **bad.values) + '\n')
    if not targets:
        return fail(PING_USAGE + '\n')
    if len(targets) > 1:
        return fail(lab_line('ping_targets') + '\n')
    target = targets[0]
    device = session.device
    out = Lines()
    if is_ipv4(target):
        return _start(session, IPv4Address(target), target, True, settings, out)
    why = names.local(device, target)
    if why is not None:
        return fail(lab_line(why, name=target) + '\n')

    def found(canonical, address, error) -> None:
        if address is None:
            text = NAME_ERRORS.get(error)
            line = f'ping: {target}: {text}' if text else lab_line(error, name=target)
            out.put(line)
            out.job.finish()
            return
        reply = _start(session, address, canonical, settings['n'], settings, out)
        if reply.job is None:  # it stopped at once
            out.put(reply.text.rstrip('\n'))
            out.job.finish()
    lookup = names.address_of(device, target, found)
    if lookup is not None:
        out.job.stop = lambda: (lookup.abort(), out.put('^C'), out.job.finish())
    return Reply('', out.job)


def _settings(options: dict) -> dict:
    return {
        'count': number(options, 'c', int, 1, 2 ** 63 - 1),
        'interval': round(number(options, 'i', float, 0.002, 2 ** 31 / 1000, 1.0) * SECOND),
        'linger': round(number(options, 'W', float, 0.001, 2 ** 31 / 1000, 10.0) * SECOND),
        'size': number(options, 's', int, 0, 65507, 56),
        'ttl': number(options, 't', int, 1, 255),
        'n': 'n' in options, 'q': 'q' in options,
    }


def _start(session, address: IPv4Address, shown: str, numeric: bool, settings: dict,
           out: Lines) -> Reply:
    """Ping ADDRESS (SHOWN: what the header names). The Reply carries the job, or the error
    that stopped ping before it started."""
    if not _routed(session.device, address):
        return fail('ping: connect: Network is unreachable\n')
    run = Run(session.device, address, shown, numeric, settings, out)
    out.put(run.header())
    run.start()
    return Reply('', out.job)


def _routed(device, address: IPv4Address) -> bool:
    stack = device.stack
    return (address.is_loopback or stack.owner(address) is not None
            or stack.table.lookup(address) is not None)


class Run:
    """One ping under way."""

    def __init__(self, device, address, shown, numeric, settings, out: Lines) -> None:
        self.device = device
        self.stack = device.stack
        self.address = address
        self.shown = shown
        self.numeric = numeric
        self.settings = settings
        self.out = out
        self.ident = next(_IDENTS) & 0xFFFF
        self.sent: dict[int, int] = {}  # seq: when
        self.answered: set[int] = set()
        self.received = self.errors = 0
        self.times: list[int] = []  # round trips, microseconds
        self.pipe = 1
        self.start_time = self.last_send = 0
        self.timer = self.exit_timer = None
        self.last: tuple | None = None  # pr_addr: the last address shown, and how
        self.waiting: list[tuple] = []  # lines waiting for the name of their address
        self.lookup = None  # the name being looked up
        self.ending = False  # finished, once the waiting lines are out
        self.done = False

    @property
    def clock(self):
        return self.stack.clock

    def header(self) -> str:
        size = self.settings['size']
        return f'PING {self.shown} ({self.address}) {size}({size + 28}) bytes of data.'

    def start(self) -> None:
        self.start_time = self.clock.now
        self.stack.listeners.append(self._listen)
        self.out.job.stop = lambda: self.finish(stopped=True)
        self._send()

    # ---- sending ----

    def _send(self) -> None:
        self.timer = None
        if self.done or self.ending:
            return
        seq = len(self.sent) + 1
        now = self.clock.now
        self.sent[seq] = now
        self.last_send = now
        echo = Icmp(ICMP_ECHO_REQUEST, 0, self.ident, seq & 0xFFFF, self.settings['size'],
                    content=self._data(now))
        status = self.stack.send(self.address, PROTO_ICMP, echo, ttl=self.settings['ttl'])
        if status == 'no-route':
            self.out.put('ping: sendmsg: Network is unreachable')
        count = self.settings['count']
        if count is None or len(self.sent) < count:
            self.timer = self.clock.call_later(self.settings['interval'], self._send)
        else:
            wait = self.settings['linger']
            if self.received:
                wait = max(2 * max(self.times, default=0), self.settings['interval'])
            self.exit_timer = self.clock.call_later(wait, self.finish)

    def _data(self, now: int) -> bytes:
        size = self.settings['size']
        data = bytes(index & 0xFF for index in range(size))
        if size < TIMEVAL:
            return data
        stamp = struct.pack('<qq', now // SECOND, now % SECOND)
        return stamp + data[TIMEVAL:]

    # ---- what comes back ----

    def _listen(self, packet) -> bool:
        icmp = packet.payload
        if self.done or not isinstance(icmp, Icmp):
            return False
        if icmp.type == ICMP_ECHO_REPLY:
            if icmp.ident != self.ident or packet.src != self.address or icmp.seq not in self.sent:
                return False
            self._reply(packet, icmp.seq)
            return True
        quoted = icmp.quoted.payload if icmp.quoted is not None else None
        if (icmp.type in (ICMP_UNREACHABLE, ICMP_TIME_EXCEEDED) and isinstance(quoted, Icmp)
                and quoted.type == ICMP_ECHO_REQUEST and quoted.ident == self.ident
                and quoted.seq in self.sent):
            self._error(packet, icmp, quoted.seq)
            return True
        return False

    def _reply(self, packet, seq: int) -> None:
        rtt = self.clock.now - self.sent[seq]
        self.received += 1
        self._acknowledge(seq)
        timed = self.settings['size'] >= TIMEVAL
        if timed:
            self.times.append(rtt)
        if not self.settings['q']:
            size = self.settings['size'] + 8
            line = f'{size} bytes from {{}}: icmp_seq={seq} ttl={packet.ttl}'
            self._print(packet.src, line + (f' time={_time(rtt)} ms' if timed else ''))
        self._check()

    def _error(self, packet, icmp, seq: int) -> None:
        self.errors += 1
        self._acknowledge(seq)
        if icmp.type == ICMP_UNREACHABLE:
            what = UNREACHABLE.get(icmp.code, f'Dest Unreachable, Bad Code: {icmp.code}')
        else:
            what = EXCEEDED.get(icmp.code, f'Time exceeded, Bad Code: {icmp.code}')
        if not self.settings['q']:
            self._print(packet.src, f'From {{}} icmp_seq={seq} {what}')
        self._check()

    def _acknowledge(self, seq: int) -> None:
        self.pipe = max(self.pipe, len(self.sent) - seq + 1)
        self.answered.add(seq)

    def _check(self) -> None:
        count = self.settings['count']
        if count is not None and self.received + self.errors >= count:
            self.finish()

    def _print(self, address: IPv4Address, line: str) -> None:
        """LINE, its {} replaced by ADDRESS as pr_addr shows it: with its name first when the
        target was a name and the address has one. Lines keep their order while a name is
        looked up."""
        self.waiting.append((address, line))
        if len(self.waiting) == 1:
            self._next_line()

    def _next_line(self) -> None:
        while self.waiting:
            address, line = self.waiting[0]
            if self.numeric:
                shown = str(address)
            elif self.last is not None and self.last[0] == address:
                shown = self.last[1]
            else:
                lookup = names.name_of(self.device, address, self._named)
                if lookup is not None and not lookup.done:  # else answered already
                    self.lookup = lookup
                return
            self.waiting.pop(0)
            self.out.put(line.format(shown))
        if self.ending:
            self.finish()

    def _named(self, name) -> None:
        self.lookup = None
        if not self.waiting:
            return  # stopped meanwhile
        address = self.waiting[0][0]
        self.last = (address, f'{name} ({address})' if name else str(address))
        self._next_line()

    # ---- the end ----

    def finish(self, stopped: bool = False) -> None:
        """The statistics; after the lines still waiting for a name, unless Ctrl+C stopped
        ping (then they show the address alone)."""
        if self.done:
            return
        if self.waiting and not stopped:
            self.ending = True
            return
        self.done = True
        for timer in (self.timer, self.exit_timer, self.lookup):
            if timer is not None:
                (timer.abort if timer is self.lookup else timer.cancel)()
        if self._listen in self.stack.listeners:
            self.stack.listeners.remove(self._listen)
        out = self.out
        for address, line in self.waiting:
            out.put(line.format(address))
        self.waiting = []
        out.put('^C' if stopped else '')
        for line in self.statistics():
            out.put(line)
        out.job.finish()

    def statistics(self) -> list[str]:
        sent = len(self.sent)
        elapsed = (self.last_send - self.start_time + 500) // 1000
        parts = [f'{sent} packets transmitted', f'{self.received} received']
        if self.errors:
            parts.append(f'+{self.errors} errors')
        loss = (sent - self.received) * 100 / sent
        parts += [f'{loss:g}% packet loss', f'time {elapsed}ms']
        lines = [f'--- {self.shown} ping statistics ---', ', '.join(parts)]
        tail = []
        if self.times:
            tail.append('rtt min/avg/max/mdev = ' + _rtt(self.times))
        if self.pipe > 1:
            tail.append(f'pipe {self.pipe}')
        lines.append(', '.join(tail))
        return lines


def _time(rtt: int) -> str:
    """The round trip as gather_statistics prints it (RTT in microseconds)."""
    if rtt >= 100000 - 50:
        return str((rtt + 500) // 1000)
    if rtt >= 10000 - 5:
        return f'{(rtt + 50) // 1000}.{(rtt + 50) % 1000 // 100}'
    if rtt >= 1000:
        return f'{(rtt + 5) // 1000}.{(rtt + 5) % 1000 // 10:02d}'
    return f'{rtt // 1000}.{rtt % 1000:03d}'


def _rtt(times: list[int]) -> str:
    """min/avg/max/mdev, as finish() computes them (integers, microseconds)."""
    total, count = sum(times), len(times)
    average = total // count
    variance = (sum(time * time for time in times) - total * total // count) // count
    values = (min(times), average, max(times), isqrt(max(variance, 0)))
    return '/'.join(f'{value // 1000}.{value % 1000:03d}' for value in values) + ' ms'
