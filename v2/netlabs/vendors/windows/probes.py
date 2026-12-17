"""ping and tracert as Windows runs and prints them.

Windows sends 4 echo requests of 32 bytes, one second apart, and waits 4 seconds for each.
Every « Reply from » counts as received, an error message too (Windows' own rule). tracert
sends three ICMP echoes per hop and stops at the first error message.
"""

from __future__ import annotations

from ipaddress import IPv4Address

from ...cli.grammar import is_ipv4
from ...cli.job import OutputJob
from ...cli.reply import Reply
from ...devices.apps import Ping, Traceroute
from ...engine.scheduler import MILLISECOND, SECOND
from ...net.packets import UNREACHABLE_ADMIN
from . import names
from .commands import lab
from .text import lab_line

ANSWERED = ('reply', 'unreachable', 'host-unreachable', 'ttl-exceeded')
UNREACHABLE = {0: 'net_unreachable', 1: 'host_unreachable', 3: 'port_unreachable'}
FOREVER = 1 << 32  # ping -t: until Ctrl+C
PING_DATA = b'abcdefghijklmnopqrstuvwabcdefghi'  # the data of Windows's echo requests


class Lines:
    """An output job written line by line: each line after the first starts a new one."""

    def __init__(self) -> None:
        self.job = OutputJob()
        self.started = False

    def put(self, line: str) -> None:
        self.job.write(('\n' if self.started else '') + line)
        self.started = True

    def add(self, text: str) -> None:
        """More text on the current line."""
        self.job.write(text)
        self.started = True


class Refused(Exception):
    """A line the lab explains instead of running: the key of its sentence and the values."""

    def __init__(self, key: str, **values) -> None:
        super().__init__(key)
        self.key = key
        self.values = values


def _parse(args: list[str], usage: str, flags: tuple[str, ...],
           valued: dict[str, tuple[int, int]]) -> tuple[str, dict]:
    """(target, {option: value}). FLAGS take no value; VALUED map an option to the range its
    number must be in. Raises Refused, with USAGE when there is no target."""
    target, options, index = None, {}, 0
    while index < len(args):
        word = args[index]
        if word[:1] in '-/' and len(word) > 1:
            option = word[1:]
            if option in flags:  # a tuple: '-t4' is not two options
                options[option] = True
            elif option in valued:
                low, high = valued[option]
                if index + 1 == len(args) or not args[index + 1].isdigit():
                    raise Refused('option_number', option=option)
                value = int(args[index + 1])
                if not low <= value <= high:
                    raise Refused('option_range', option=option, low=low, high=high)
                options[option] = value
                index += 1
            else:
                raise Refused('option_unknown', word=word)
        elif target is None:
            target = word
        else:
            raise Refused('one_target', first=target, second=word)
        index += 1
    if target is None:
        raise Refused(usage)
    if not is_ipv4(target) and not any(char.isalpha() for char in target):
        raise Refused('not_ipv4', word=target)
    return target, options


def _milliseconds(probe) -> int:
    return probe.rtt // MILLISECOND


# ---- ping ----

def ping(session, args):
    try:
        target, options = _parse(args, 'ping_usage', flags=('t', '4'), valued={
            'n': (1, 4294967295), 'l': (0, 65500), 'w': (1, 4294967295), 'i': (1, 255)})
    except Refused as refused:
        return lab(refused.key, **refused.values)
    text = session.text
    size = options.get('l', 32)
    out = Lines()

    def begin(address: IPv4Address, name: str | None):
        probe = Ping(session.device.stack, address,
                     count=FOREVER if options.get('t') else options.get('n', 4), data=size,
                     timeout=options.get('w', 4000) * MILLISECOND, interval=SECOND,
                     ttl=options.get('i'), wait_on_failure=False, pattern=PING_DATA,
                     on_probe=lambda done: out.put(ping_line(text, done, size)))
        stopped = []

        def finish() -> None:
            out.put('')
            for line in statistics(text, str(address), probe.probes):
                out.put(line)
            if stopped:
                out.put('Control-C')
                out.put('^C')
            else:
                out.put('')
            out.job.finish()

        def stop() -> None:
            stopped.append(True)
            probe.abort()

        def start() -> None:
            probe.on_done = finish
            out.job.stop = stop
            probe.start()
        if name is None:
            return '\n' + text['pinging'].format(target=target, size=size), start
        return '\n' + text['pinging_name'].format(name=name, address=address, size=size), start
    return _to_target(session, target, out, begin, 'ping_not_found')


def _to_target(session, target: str, out: Lines, begin, not_found: str) -> Reply:
    """TARGET as an address, or a name Windows looks up first. `begin(address, name)` gives
    the header (the name: None for an address) and a function that starts the command."""
    if is_ipv4(target):
        header, start = begin(IPv4Address(target), None)
        start()
        return Reply(header, out.job)
    low = target.lower()
    if low in names.LOCAL or low == session.device.hostname.lower():
        return lab('names_local', name=target)
    if names.asked_name(session.device, target) is None:
        return lab('single_label', name=target)

    def done(name: str | None, address: IPv4Address | None) -> None:
        if address is None:
            text = session.text.get(not_found)
            out.put(text.format(name=target) if text else lab_line(not_found, name=target))
            out.put('')
            out.job.finish()
            return
        header, start = begin(address, name)
        out.job.write(header + '\n')
        start()
    lookup = names.resolve(session, target, done)
    if lookup is not None:
        def stop() -> None:
            lookup.abort()
            out.put('^C')
            out.job.finish()
        out.job.stop = stop
    return Reply('', out.job)


def ping_line(text: dict, probe, size: int) -> str:
    outcome = probe.outcome
    if outcome == 'reply':
        ms = _milliseconds(probe)
        time = '<1ms' if ms < 1 else text['time'].format(ms=ms)
        return text['reply'].format(source=probe.source, size=size, time=time,
                                    ttl=probe.reply_ttl)
    if outcome == 'no-route':
        return text['general_failure']
    if outcome == 'ttl-exceeded':
        return text['from'].format(source=probe.source, message=text['ttl_expired'])
    if outcome in ('unreachable', 'host-unreachable'):
        key = UNREACHABLE.get(probe.code)
        if key is None:
            return unknown_code(probe)
        return text['from'].format(source=probe.source, message=text[key])
    return text['timed_out']


def unknown_code(probe) -> str:
    """An unreachable whose words on Windows are not known: the lab says what came back."""
    if probe.code == UNREACHABLE_ADMIN:
        return lab_line('icmp_admin', source=probe.source)
    return lab_line('icmp_code', code=probe.code)


def statistics(text: dict, target: str, probes) -> list[str]:
    """The lines after the replies. Windows counts error messages as received, and times only
    the echo replies."""
    sent = len(probes)
    received = sum(1 for probe in probes if probe.outcome in ANSWERED)
    lost = sent - received
    lines = [text['statistics'].format(target=target),
             text['packets'].format(sent=sent, received=received, lost=lost,
                                    percent=lost * 100 // sent if sent else 0)]
    times = [_milliseconds(probe) for probe in probes if probe.outcome == 'reply']
    if times:
        lines += [text['round_trip'],
                  text['times'].format(low=min(times), high=max(times),
                                       average=sum(times) // len(times))]
    return lines


# ---- tracert ----

def tracert(session, args):
    try:
        target, options = _parse(args, 'tracert_usage', flags=('d', '4'),
                                 valued={'h': (1, 255), 'w': (1, 4294967295)})
    except Refused as refused:
        return lab(refused.key, **refused.values)
    text = session.text
    hops = options.get('h', 30)
    out = Lines()

    def begin(address: IPv4Address, name: str | None):
        trace = Traceroute(session.device.stack, address, method='icmp', probes=3,
                           max_ttl=hops, timeout=options.get('w', 4000) * MILLISECOND,
                           wait_on_failure=False)
        trace.on_probe = lambda probe: _hop(text, trace, out, probe, target)

        def finish() -> None:
            out.put('')
            out.put(text['trace_complete'])
            out.put('')
            out.job.finish()

        def start() -> None:
            trace.on_done = finish
            out.job.stop = trace.abort
            trace.start()
        if name is None:
            return '\n' + text['tracing'].format(target=target, hops=hops) + '\n', start
        heading = text['tracing_name'].format(name=name, address=address, hops=hops)
        return '\n' + heading + '\n', start
    return _to_target(session, target, out, begin, 'tracert_not_found')


def _hop(text: dict, trace, out: Lines, probe, target: str) -> None:
    """One probe's answer, on its hop's line."""
    mine = [p for p in trace.probes if p.ttl == probe.ttl]
    first = len(mine) == 1
    if probe.outcome in ('unreachable', 'host-unreachable', 'no-route'):
        key = UNREACHABLE.get(probe.code)
        if probe.outcome == 'no-route':
            out.put(lab_line('no_route', target=target))
        elif key is None:
            out.put(unknown_code(probe))
        else:
            report = text['reports'].format(source=probe.source, message=text[key])
            if first:
                out.put(f'{probe.ttl:>3}  {report}')
            else:
                out.add(f'  {report}')
        trace.abort()  # Windows stops at the first error message
        return
    if first:
        out.put(f'{probe.ttl:>3} {trace_cell(probe)}')
    else:
        out.add(' ' + trace_cell(probe))
    if len(mine) == trace.per_hop:
        source = next((p.source for p in mine if p.source is not None), None)
        out.add('  ' + (str(source) if source is not None else text['timed_out']))


def trace_cell(probe) -> str:
    """`   <1 ms`, `   12 ms`, or `    *   ` for a probe that got no answer."""
    if probe.source is None:
        return f'{"*":>5}   '
    ms = _milliseconds(probe)
    return f'{"<1" if ms < 1 else ms:>5} ms'
