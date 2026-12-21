"""execute: ping, ping-options and traceroute, as FortiOS prints them.

    PING 10.11.101.101 (10.11.101.101): 56 data bytes
    64 bytes from 10.11.101.101: icmp_seq=0 ttl=255 time=0.3 ms
    ...
    --- 10.11.101.101 ping statistics ---
    5 packets transmitted, 5 packets received, 0% packet loss
    round-trip min/avg/max = 0.2/0.2/0.3 ms

(FortiOS Administration Guide, Running ping and traceroute.) A name is asked of the DNS
servers of config system dns first.
"""

from __future__ import annotations

from ipaddress import IPv4Address

from ...cli.grammar import is_number
from ...cli.job import OutputJob
from ...cli.reply import Reply
from ...devices.apps import Ping, Traceroute
from ...devices.resolver import Lookup
from ...engine.scheduler import MILLISECOND, SECOND
from ...net.dns import A, NO_ERROR, can_ask
from .commands import lab
from .text import TEXTS, lab_line
from .words import expand, parse_error, value_error

OPTIONS = ('data-size', 'interval', 'repeat-count', 'reset', 'source', 'timeout', 'ttl')
TRACE_HOPS = 32  # traceroute to ..., 32 hops max, 84 byte packets


def run(session, words: list[str]) -> Reply:
    if not words:
        return parse_error('execute')
    command = expand(words[0], ('ping', 'ping-options', 'traceroute'))
    if command is None:
        return lab(TEXTS['command'].format(command=f'execute {words[0]}'))
    if command == 'ping-options':
        return _options(session.system.ping_options, words[1:])
    if len(words) != 2:
        return parse_error(words[2] if len(words) > 2 else command)
    job = OutputJob()
    target = words[1]
    start = _ping if command == 'ping' else _traceroute

    def go(address):
        if address is None:
            job.finish(lab_line('no-address', target=target))
        else:
            start(session, job, target, address)
    _resolve(session, target, job, go)
    return Reply(job=job)


def _resolve(session, name: str, job: OutputJob, done) -> None:
    try:
        done(IPv4Address(name))
        return
    except ValueError:
        pass
    if not can_ask(name):
        job.finish(lab_line('dns-name', name=name))
        return
    device = session.device
    settings = session.cmdb.singles['system dns'].values
    timeout = settings.get('timeout', 5) * SECOND
    servers = list(device.dns)
    tries = settings.get('retry', 2) + 1
    current: list = []

    def ask(index: int) -> None:
        if index == len(servers):
            done(None)
            return
        lookup = Lookup(device.stack, servers[index], name, A, timeouts=(timeout,) * tries,
                        on_done=lambda result: answered(index, result))
        current[:] = [lookup]
        lookup.start()

    def answered(index: int, result) -> None:
        message = result.message
        if result.outcome != 'answer' or message.rcode != NO_ERROR:
            ask(index + 1)
            return
        addresses = [r.data for r in message.answers
                     if r.type == A and isinstance(r.data, IPv4Address)]
        done(addresses[0] if addresses else None)

    def stop() -> None:
        for lookup in current:
            lookup.abort()
        job.finish()
    job.stop = stop
    ask(0)


def _ping(session, job: OutputJob, target: str, address: IPv4Address) -> None:
    options = session.system.ping_options
    job.write(f'PING {target} ({address}): {options.data_size} data bytes')
    times: list[int] = []

    def probe(p) -> None:
        if p.outcome == 'reply':
            times.append(p.rtt)
            job.write(f'\n{options.data_size + 8} bytes from {address}: icmp_seq={p.seq} '
                      f'ttl={p.reply_ttl} time={_ms(p.rtt)} ms')

    def done() -> None:
        sent = len(ping.probes)
        loss = 100 * (sent - len(times)) // sent if sent else 0
        text = (f'\n\n--- {target} ping statistics ---\n'
                f'{sent} packets transmitted, {len(times)} packets received, '
                f'{loss}% packet loss')
        if times:
            average = sum(times) // len(times)
            text += f'\nround-trip min/avg/max = {_ms(min(times))}/{_ms(average)}/' \
                    f'{_ms(max(times))} ms'
        job.finish(text)

    ping = Ping(session.device.stack, address, count=options.repeat_count,
                timeout=options.timeout * SECOND, data=options.data_size,
                interval=options.interval * SECOND, ttl=options.ttl, on_probe=probe)
    ping.on_done = done
    job.stop = ping.abort
    ping.start()


def _traceroute(session, job: OutputJob, target: str, address: IPv4Address) -> None:
    job.write(f'traceroute to {target} ({address}), {TRACE_HOPS} hops max, 84 byte packets')

    def hop(number: int, probes) -> None:
        line = f'\n{number:>2} '
        last = None
        for probe in probes:
            if probe.source is None:
                line += ' *'
                continue
            if probe.source != last:
                line += f' {probe.source} '
                last = probe.source
            line += f' {_ms(probe.rtt, 3)} ms'
        job.write(line)

    trace = Traceroute(session.device.stack, address, max_ttl=TRACE_HOPS, on_hop=hop)
    trace.on_done = lambda: job.finish()
    job.stop = trace.abort
    trace.start()


def _ms(microseconds: int, places: int = 1) -> str:
    return f'{microseconds / MILLISECOND:.{places}f}'


def _options(options, words: list[str]) -> Reply:
    if not words:
        return parse_error('ping-options')
    name = expand(words[0], OPTIONS)
    if name is None:
        return lab(TEXTS['command'].format(command=f'execute ping-options {words[0]}'))
    if name == 'reset':
        for field, value in type(options)().__dict__.items():
            setattr(options, field, value)
        return Reply()
    if len(words) != 2:
        return parse_error(words[2] if len(words) > 2 else name)
    value = words[1]
    if name == 'source':
        try:
            options.source = str(IPv4Address(value)) if value != 'auto' else 'auto'
        except ValueError:
            return value_error(value)
        return lab(TEXTS['ping-source']) if value != 'auto' else Reply()
    limits = {'data-size': (0, 65507), 'interval': (1, 2147483647),
              'repeat-count': (1, 2147483647), 'timeout': (0, 2147483647), 'ttl': (1, 255)}
    low, high = limits[name]
    if not is_number(value) or not low <= int(value) <= high:
        return value_error(value)
    setattr(options, name.replace('-', '_'), int(value))
    return Reply()
