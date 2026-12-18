"""tracepath as iputils 20240117 runs it on Ubuntu (tracepath.c), step by step.

It sends UDP datagrams to port 44444 and up (one port per probe), the TTL going up from 1,
and reads what comes back in the socket's error queue (IP_RECVERR):

- its first datagram is as big as an IPv4 packet can be (65535 bytes): the card's MTU refuses
  it at once, " 1?: [LOCALHOST]  pmtu 1500", and the probes go on at 1500 bytes; as the MTU
  changed, the first hop is probed once more, so it shows twice;
- each answer gives a line: the hop, the name of who answered (`-n`: its address; ??? when
  the name could not be looked up), the time since the probe left, and "reached" (port
  unreachable), "!N" or "!H" (network or host unreachable), "asymm N" when the answer came
  back over another number of hops;
- a probe waits 1 s for an answer, three probes per hop: then " N:  no reply";
- without a route the datagram cannot leave: ten tries, then " 1:  send failed";
- the end: "Resume: pmtu P", with "hops N back M" once the target was reached.

How the kernel turns an ICMP unreachable into an error (net/ipv4/icmp.c, icmp_err_convert):
codes 0, 6, 9, 11 network unreachable (!N); 1, 10, 12 to 15 host unreachable (!H); 3 the port
(reached).
"""

from __future__ import annotations

from dataclasses import dataclass
from ipaddress import IPv4Address

from ...cli.grammar import is_ipv4
from ...cli.job import Stream
from ...cli.reply import Reply, fail
from ...engine.scheduler import SECOND
from ...net.packets import ICMP_TIME_EXCEEDED, ICMP_UNREACHABLE, PROTO_UDP, Icmp, Udp
from . import names
from .options import Bad, getopt, number
from .text import NAME_ERRORS, TRACEPATH_USAGE, lab_line

BASE_PORT = 44444
HISTORY = 64  # ports in use, one per probe
MAX_PROBES = 10  # tries of a datagram that cannot leave
FIRST_MTU = 65535
OVERHEAD = 28  # the IPv4 and UDP headers
CARD_MTU = 1500
LOOPBACK_MTU = 65536
HOST_COLUMN = 52
NET_CODES = (0, 6, 9, 11)
HOST_CODES = (1, 10, 12, 13, 14, 15)
SOURCE_PORT = 33000  # the lab's: the kernel picks an ephemeral one


@dataclass
class Error:
    """What the error queue holds: a local refusal (MTU), or an ICMP error message."""

    port: int
    source: IPv4Address | None = None  # None: the local refusal
    kind: int = 0
    code: int = 0
    ttl: int = 0  # the TTL the message arrived with
    mtu: int = 0


def tracepath(session, args: list[str]) -> Reply:
    try:
        options, targets = getopt(args, flags='n4', valued='m', program='tracepath')
        hops = number(options, 'm', int, 1, 255, 30)
    except Bad as bad:
        return fail(lab_line(bad.key, **bad.values) + '\n')
    if len(targets) != 1:
        return fail(TRACEPATH_USAGE + '\n')
    target = targets[0]
    device = session.device
    out = Stream()
    numeric = 'n' in options
    if is_ipv4(target):
        Trace(device, IPv4Address(target), hops, numeric, out).start()
        return Reply('', out.job)
    why = names.local(device, target)
    if why is not None:
        return fail(lab_line(why, name=target) + '\n')

    def found(canonical, address, error) -> None:
        if address is None:
            text = NAME_ERRORS.get(error)  # iputils: error(1, 0, "%s: %s", host, gai_strerror())
            line = f'tracepath: {target}: {text}' if text else lab_line(error, name=target)
            out.write(line + '\n')
            out.job.finish()
            return
        Trace(device, address, hops, numeric, out).start()
    lookup = names.address_of(device, target, found)
    if lookup is not None:
        out.job.stop = lambda: (lookup.abort(), out.write('^C'), out.job.finish())
    return Reply('', out.job)


class Trace:
    """One tracepath under way, as a generator that waits for lab time to pass."""

    def __init__(self, device, address: IPv4Address, hops: int, numeric: bool,
                 out: Stream) -> None:
        self.device = device
        self.stack = device.stack
        self.address = address
        self.max_hops = hops
        self.numeric = numeric
        self.out = out
        self.mtu = FIRST_MTU
        self.ttl = 1
        self.port_index = 0
        self.sent: dict[int, tuple[int, int]] = {}  # port: (TTL, when)
        self.queue: list[Error] = []
        self.hops_to = self.hops_from = -1
        self.steps = None
        self.waiting = None  # the timer of a wait for the error queue
        self.lookup = None
        self.done = False

    @property
    def clock(self):
        return self.stack.clock

    def write(self, text: str) -> None:
        self.out.write(text)

    def start(self) -> None:
        self.stack.listeners.append(self._listen)
        self.out.job.stop = self.stop
        self.steps = self._run()
        self._resume(None)

    def stop(self) -> None:
        """Ctrl+C: the shell shows ^C, tracepath ends."""
        self.write('^C')
        self._end()

    # ---- driving the generator ----

    def _resume(self, value) -> None:
        """Run the steps until they wait: for an answer (or a second), or for a name."""
        self.waiting = self.lookup = None
        if self.done:
            return
        try:
            request = self.steps.send(value)
        except StopIteration:
            self._end()
            return
        kind, argument = request
        if kind == 'name':  # the answer may come at once (_gateway), while this runs
            lookup = names.name_of(self.device, argument, self._resume)
            if lookup is not None and not lookup.done:
                self.lookup = lookup
        elif self.queue:
            self._resume(None)
        else:
            self.waiting = self.clock.call_later(argument, self._resume, None)

    def _listen(self, packet) -> bool:
        icmp = packet.payload
        if self.done or not isinstance(icmp, Icmp) or icmp.quoted is None:
            return False
        if icmp.type not in (ICMP_UNREACHABLE, ICMP_TIME_EXCEEDED):
            return False
        datagram = icmp.quoted.payload
        if (not isinstance(datagram, Udp) or datagram.sport != SOURCE_PORT
                or datagram.dport not in self.sent or icmp.quoted.dst != self.address):
            return False
        self.queue.append(Error(datagram.dport, packet.src, icmp.type, icmp.code, packet.ttl))
        if self.waiting is not None:  # select() returns: something is in the queue
            self.waiting.cancel()
            self._resume(None)
        return True

    def _end(self) -> None:
        if self.done:
            return
        self.done = True
        if self.waiting is not None:
            self.waiting.cancel()
        if self.lookup is not None:
            self.lookup.abort()
        if self._listen in self.stack.listeners:
            self.stack.listeners.remove(self._listen)
        self.out.job.finish()

    # ---- tracepath.c ----

    def _run(self):
        for ttl in range(1, self.max_hops + 1):
            self.ttl = ttl
            result = -1
            tries = 0
            while tries < 3:
                old_mtu = self.mtu
                result = yield from self._probe_ttl()
                if self.mtu != old_mtu:
                    tries = 0  # goto restart
                    continue
                if result == 0:
                    break
                tries += 1
                if result > 0:
                    break
            if result == 0:
                break
            if result < 0:
                self.write(f'{ttl:2d}:  no reply\n')
        else:
            self.write(f'     Too many hops: pmtu {self.mtu}\n')
        resume = f'     Resume: pmtu {self.mtu} '
        if self.hops_to >= 0:
            resume += f'hops {self.hops_to} '
        if self.hops_from >= 0:
            resume += f'back {self.hops_from} '
        self.write(resume + '\n')

    def _probe_ttl(self):
        tries = 0
        while tries < MAX_PROBES:
            port = BASE_PORT + self.port_index
            self.sent[port] = (self.ttl, self.clock.now)
            if self._send(port):
                break
            result = yield from self._read_errors()
            self.sent.pop(port, None)
            if result == 0:
                return 0
            tries = 0 if result > 0 else tries + 1
        self.port_index = (self.port_index + 1) % HISTORY
        if tries == MAX_PROBES:
            self.write(f'{self.ttl:2d}:  send failed\n')
            return 0
        yield ('wait', SECOND)  # data_wait: select() for 1 s
        return (yield from self._read_errors())

    def _send(self, port: int) -> bool:
        """sendto(): whether the datagram left. Too big for the route's MTU, it is refused
        and the error queue says the MTU; without a route, it is refused, nothing queued."""
        stack, address = self.stack, self.address
        local = address.is_loopback or stack.owner(address) is not None
        if not local and stack.table.lookup(address) is None:
            return False
        limit = LOOPBACK_MTU if local else CARD_MTU
        if self.mtu > limit:
            self.queue.append(Error(port, mtu=limit))
            return False
        datagram = Udp(SOURCE_PORT, port, self.mtu - OVERHEAD)
        return stack.send(address, PROTO_UDP, datagram, ttl=self.ttl) != 'no-route'

    def _read_errors(self):
        """recverr(): a line for each error in the queue. 0 when the trace ends here; else the
        MTU once an error was read, -1 when there was none."""
        progress = -1
        while self.queue:
            error = self.queue.pop(0)
            now = self.clock.now
            progress = self.mtu
            if error.source is None:
                self.write(f'{self.ttl:2d}?: {"[LOCALHOST]":<32} pmtu {error.mtu}\n')
                self.mtu = progress = error.mtu
                continue
            hops, when = self.sent.get(error.port, (-1, None))
            self.write(f'{hops:2d}:  ' if hops > 0 else f'{self.ttl:2d}?: ')
            if self.numeric:
                shown = str(error.source)
            else:
                name = yield ('name', error.source)
                shown = '???' if name is False else name or str(error.source)
            self.write(shown + ' ' * (HOST_COLUMN - min(len(shown), HOST_COLUMN - 1)))
            if when is not None:
                elapsed = now - when
                self.write(f'{elapsed // 1000:3d}.{elapsed % 1000:03d}ms ')
            back = _hops_back(error.ttl)
            if error.kind == ICMP_TIME_EXCEEDED:
                if error.code == 0:
                    if back != (hops if hops >= 0 else self.ttl):
                        self.write(f'asymm {back:2d} ')
                    self.write('\n')
                    continue
                self.write('!H\n')
                return 0
            return self._unreachable(error, hops, back)
        return progress

    def _unreachable(self, error: Error, hops: int, back: int) -> int:
        if error.code == 3:
            self.write('reached\n')
            self.hops_to = hops if hops >= 0 else self.ttl
            self.hops_from = back
        elif error.code in NET_CODES:
            self.write('!N\n')
        elif error.code in HOST_CODES:
            self.write('!H\n')
        else:
            self.write('\n' + lab_line('icmp_code', code=error.code) + '\n')
        return 0


def _hops_back(ttl: int) -> int:
    """How many hops the answer came over, guessed from the TTL it arrived with."""
    if ttl <= 64:
        return 65 - ttl
    if ttl <= 128:
        return 129 - ttl
    return 256 - ttl
