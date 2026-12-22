"""diagnose: the packet sniffer, debug flow, and the session table.

    FGT # diagnose sniffer packet port1 none 1 3
    interfaces=[port1]
    filters=[none]
    0.545306 172.20.120.17.52989 -> 172.20.120.141.443: psh 3177924955 ack 1854307757

    FGT # diagnose debug flow filter addr 10.1.1.10
    FGT # diagnose debug flow trace start 10
    FGT # diagnose debug enable
    id=20085 trace_id=1 msg="vd-root:0 received a packet(proto=1, ...) from port2. ..."

(FortiOS Administration Guide: Performing a sniffer trace, Debugging the packet flow.)
"""

from __future__ import annotations

from ipaddress import IPv4Address

from ...cli.grammar import is_number
from ...cli.job import OutputJob
from ...cli.reply import Reply
from ...engine.events import Hop
from ...engine.scheduler import SECOND
from ...net.packets import PROTO_TCP
from .commands import lab
from .sniffer import Filter, FilterError, summary
from .text import TEXTS, lab_line
from .words import expand, parse_error, value_error


def run(session, words: list[str]) -> Reply:
    if not words:
        return parse_error('diagnose')
    first = expand(words[0], ('sniffer', 'debug', 'sys'))
    if first == 'sniffer' and len(words) > 1 and expand(words[1], ('packet',)):
        return sniff(session, words[2:])
    if first == 'debug':
        return debug(session.system, words[1:])
    if first == 'sys' and len(words) > 1 and expand(words[1], ('session',)):
        return sessions(session.system, words[2:])
    return lab(TEXTS['command'].format(command='diagnose ' + ' '.join(words)))


# ---- diagnose debug ----

def debug(system, words: list[str]) -> Reply:
    if not words:
        return parse_error('debug')
    word = expand(words[0], ('enable', 'disable', 'reset', 'flow'))
    if word == 'enable':
        system.debug = True
    elif word == 'disable':
        system.debug = False
    elif word == 'reset':
        system.debug = False
        system.flow.filters.clear()
        system.flow.remaining = 0
    elif word == 'flow':
        return _flow(system.flow, words[1:])
    else:
        return lab(TEXTS['command'].format(command=f'diagnose debug {words[0]}'))
    return Reply()


def _flow(flow, words: list[str]) -> Reply:
    if not words:
        return parse_error('flow')
    word = expand(words[0], ('filter', 'trace', 'show'))
    if word == 'filter' and len(words) >= 2:
        kind = expand(words[1], ('addr', 'saddr', 'daddr', 'proto', 'clear'))
        if kind == 'clear':
            flow.filters.clear()
            return Reply()
        if kind is None or len(words) != 3:
            return lab(TEXTS['command'].format(
                command=f'diagnose debug flow filter {words[1]}'))
        try:
            flow.filters[kind] = int(words[2]) if kind == 'proto' else IPv4Address(words[2])
        except ValueError:
            return value_error(words[2])
        return Reply()
    if word == 'trace' and len(words) >= 2:
        action = expand(words[1], ('start', 'stop'))
        if action == 'stop':
            flow.remaining = 0
            return Reply()
        if action == 'start':
            count = words[2] if len(words) > 2 else '100'
            if not is_number(count):
                return value_error(count)
            flow.remaining = int(count)
            return Reply()
    if word == 'show':
        return lab(TEXTS['flow-show'])
    return parse_error(words[-1])


# ---- diagnose sys session ----

def sessions(system, words: list[str]) -> Reply:
    firewall = system.device.firewall
    word = expand(words[0], ('list', 'clear', 'filter')) if words else None
    if word == 'list':
        return Reply(session_list(system))
    if word == 'clear':
        firewall.clear()
        return Reply()
    return lab(TEXTS['session-filter'])


def session_list(system) -> str:
    device = system.device
    numbers = {name: index for index, name in enumerate(device.ports, 1)}
    lines = []
    now = device.clock.now
    for s in device.firewall.live():
        inside, outside = numbers.get(s.inbound, 0), numbers.get(s.outbound, 0)
        state = s.tcp.state if s.proto == PROTO_TCP else 0
        lines += [
            '',
            f'session info: proto={s.proto} proto_state={state:02d} '
            f'duration={(now - s.started) // SECOND} expire={(s.expires - now) // SECOND} '
            'timeout=0 flags=00000000',
            f'orgin->sink: org pre->post, reply pre->post dev={inside}->{outside}/'
            f'{outside}->{inside} gwy={s.gateway or "0.0.0.0"}/{s.src}',
        ]
        if s.nat_ip is not None:
            lines.append(f'hook=post dir=org act=snat {s.src}:{s.sport}->{s.dst}:{s.dport}'
                         f'({s.nat_ip}:{s.nat_port})')
            lines.append(f'hook=pre dir=reply act=dnat {s.dst}:{s.dport}->{s.nat_ip}:'
                         f'{s.nat_port}({s.src}:{s.sport})')
        else:
            lines.append(f'hook=pre dir=org act=noop {s.src}:{s.sport}->{s.dst}:{s.dport}'
                         '(0.0.0.0:0)')
        lines.append(f'misc=0 policy_id={s.policy} auth_info=0 chk_client_info=0 vd=0')
        lines.append(f'serial={s.serial:08x} tos=ff/ff app_list=0 app=0 url_cat=0')
    lines.append(f'total session {len(device.firewall.sessions)}')
    return '\n'.join(lines).lstrip('\n')


# ---- diagnose sniffer packet ----

class Sniffer:
    """A running `diagnose sniffer packet`: one line per frame on the chosen interfaces."""

    def __init__(self, session, interfaces: list[str], test: Filter, verbose: int, count: int,
                 absolute: bool) -> None:
        self.session = session
        self.system = session.system
        self.device = session.device
        self.interfaces = interfaces
        self.test = test
        self.verbose = verbose
        self.count = count
        self.absolute = absolute
        self.seen = 0
        self.job = OutputJob()
        self.job.stop = self.abort
        self.started = self.device.clock.now
        self.device.fabric.listeners.append(self._event)
        self.system.jobs.append(self)

    def abort(self) -> None:
        self._stop()

    def _stop(self) -> None:
        if self._event in self.device.fabric.listeners:
            self.device.fabric.listeners.remove(self._event)
        if self in self.system.jobs:
            self.system.jobs.remove(self)
        if not self.job.done:
            self.job.finish(f'\n\n{self.seen} packets received by filter\n'
                            '0 packets dropped by kernel')

    def _event(self, event) -> None:
        if not isinstance(event, Hop):
            return
        if event.sender.device is self.device and not event.lost:
            self._frame(event.frame, event.sender.name, 'out', event.sent)
        if event.receiver.device is self.device and not event.lost:
            self._frame(event.frame, event.receiver.name, 'in', event.arrives)

    def _frame(self, frame, interface: str, direction: str, when: int) -> None:
        if self.job.done or (self.interfaces and interface not in self.interfaces):
            return
        if not self.test.admits(frame):
            return
        text = summary(frame)
        if text is None:
            return
        self.seen += 1
        if self.absolute:
            stamp = f'{self.system.now():%Y-%m-%d %H:%M:%S}.{(when // 1000) % 1000:03d}'
        else:
            stamp = f'{(when - self.started) / SECOND:.6f}'
        where = f' {interface} {direction}' if self.verbose >= 4 else ''
        self.job.write(f'\n{stamp}{where} {text}')
        if self.count and self.seen >= self.count:
            self._stop()


def sniff(session, words: list[str]) -> Reply:
    """diagnose sniffer packet INTERFACE ['FILTER'] [VERBOSE] [COUNT] [TSFORMAT]."""
    if not words:
        return parse_error('packet')
    name = words[0]
    if name != 'any' and name not in session.device.ports:
        return lab(TEXTS['sniff-interface'].format(name=name))
    text = words[1] if len(words) > 1 else 'none'
    try:
        test = Filter(text)
    except FilterError as error:
        return lab(TEXTS['sniff-filter'].format(error=error))
    numbers = words[2:4]
    if any(not is_number(word) for word in numbers):
        return parse_error(next(word for word in numbers if not is_number(word)))
    verbose = int(numbers[0]) if numbers else 1
    count = int(numbers[1]) if len(numbers) > 1 else 0
    if not 1 <= verbose <= 6:
        return value_error(str(verbose))
    absolute = len(words) > 4 and words[4] in ('a', 'l')
    sniffer = Sniffer(session, [] if name == 'any' else [name], test, verbose, count, absolute)
    head = f'interfaces=[{name}]\nfilters=[{text}]'
    if verbose not in (1, 4):
        head += '\n' + lab_line('sniff-verbose')
    sniffer.job.write(head)
    return Reply(job=sniffer.job)
