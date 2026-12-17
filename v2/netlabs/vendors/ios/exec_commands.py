"""EXEC commands: logging in, enable, ping, traceroute, saving, erasing and reloading."""

from __future__ import annotations

from ipaddress import IPv4Address

from ...cli.grammar import is_ipv4
from ...cli.job import OutputJob
from ...cli.reply import Reply, fail
from ...devices.apps import Ping, Traceroute
from ...engine.scheduler import MILLISECOND, SECOND
from . import dns_lookup as dns
from .handlers import command
from .passwords import check_type5, reveal7

UNKNOWN_HOST = '% Unrecognized host or address, or protocol not running.'
CONFIGURE = 'Enter configuration commands, one per line.  End with CNTL/Z.'
MARKS = {'reply': '!', 'unreachable': 'U', 'host-unreachable': 'U', 'ttl-exceeded': '&'}
FLAGS = {0: '!N', 1: '!H', 2: '!P', 13: '!A'}
TRIES = 3  # passwords IOS asks before giving up
PING_DATA = b'\xab\xcd'  # the default data pattern of an echo ("Data pattern [0xABCD]:")


def idle(session) -> str:
    """What the console shows once its session has ended."""
    name = session.device.hostname
    return f'\n{name} con0 is now available\n\n\n\n\n\nPress RETURN to get started.'


def greeting(session) -> Reply:
    """The console after Return: the MOTD banner, then the password when the line asks one."""
    parts = []
    if session.settings.banner_motd is not None:
        parts.append(session.settings.banner_motd)
    console = session.settings.lines[('con', 0)]
    if console.login and console.password is not None:
        parts += ['', 'User Access Verification', '']
        _console_password(session, 1)
    return Reply('\n'.join(parts))


def _console_password(session, attempt: int) -> Reply:
    def answer(typed: str):
        if line_password_matches(session.settings.lines[('con', 0)], typed):
            return ''
        if attempt == TRIES:
            return Reply('% Bad passwords\n' + idle(session), closed=True)
        return _console_password(session, attempt + 1)
    return session.ask('Password: ', answer, hidden=True)


def line_password_matches(line, typed: str) -> bool:
    stored = reveal7(line.password) if line.encrypted else line.password
    return typed == stored


@command
def logout(session, parsed):
    session.enter('user')
    return Reply(idle(session), closed=True)


@command
def enable(session, parsed):
    settings = session.settings
    if session.mode == 'enable':
        return ''
    if settings.enable_secret is None and settings.enable_password is None:
        session.enter('enable')
        return ''
    return _enable_password(session, 1)


def _enable_password(session, attempt: int) -> Reply:
    def answer(typed: str):
        if _enable_matches(session.settings, typed):
            session.enter('enable')
            return ''
        if attempt == TRIES:
            return '% Bad secrets'
        return _enable_password(session, attempt + 1)
    return session.ask('Password: ', answer, hidden=True)


def _enable_matches(settings, typed: str) -> bool:
    if settings.enable_secret is not None:  # the secret wins over the password
        return check_type5(typed, settings.enable_secret)
    stored = settings.enable_password
    if settings.enable_password_encrypted:
        stored = reveal7(stored)
    return typed == stored


@command
def disable(session, parsed):
    session.enter('user')


@command
def configure(session, parsed):
    if 'terminal' in parsed.keywords:
        session.enter('config')
        return CONFIGURE

    def answer(typed: str):
        word = typed.strip().lower()
        if 'terminal'.startswith(word):
            session.enter('config')
            return CONFIGURE
        if 'memory'.startswith(word):
            return _merge_startup(session)
        return ''
    return session.ask('Configuring from terminal, memory, or network [terminal]? ', answer)


# ---- ping and traceroute ----

def to_target(session, target: str, begin) -> Reply:
    """A command aimed at TARGET: an address, a name IOS knows (ip host, or DNS before), or a
    name it asks its name servers for. `begin(session, address, name, job)` gives the
    command's header and a function that starts it."""
    job = OutputJob()
    if is_ipv4(target):
        header, start = begin(session, IPv4Address(target), target, job)
        start()
        return Reply(header, job)
    addresses = dns.known(session.system, target)
    if addresses is not None:
        header, start = begin(session, addresses[0], target, job)
        start()
        return Reply(header, job)
    if not session.settings.domain_lookup:
        return fail(UNKNOWN_HOST)

    def done(address) -> None:
        if address is None:
            job.finish('\n' + UNKNOWN_HOST)
            return
        header, start = begin(session, address, dns.qualified(session.settings, target), job)
        job.write('\n\n' + header + '\n')
        start()
    dns.translate(session, target, job, done, lead='\n')
    return Reply('', job)


@command
def ping(session, parsed):
    return to_target(session, parsed.args['target'], _ping)


def _ping(session, address: IPv4Address, name: str, job):
    probe = Ping(session.device.stack, address, pattern=PING_DATA,
                 on_probe=lambda done: job.write(MARKS.get(done.outcome, '.')))
    probe.on_done = lambda: job.finish('\n' + success_rate(probe.probes))
    header = ('Type escape sequence to abort.\n'
              f'Sending {probe.count}, {probe.data + 28}-byte ICMP Echos to {address}, '
              f'timeout is {probe.timeout // SECOND} seconds:')

    def start() -> None:
        job.stop = probe.abort
        probe.start()
    return header, start


def success_rate(probes) -> str:
    finished = [p for p in probes if p.outcome != 'pending']
    good = [p for p in finished if p.outcome == 'reply']
    percent = 100 * len(good) // len(finished) if finished else 0
    text = f'Success rate is {percent} percent ({len(good)}/{len(finished)})'
    if good:
        times = [_milliseconds(p) for p in good]
        average = sum(times) // len(times)
        text += f', round-trip min/avg/max = {min(times)}/{average}/{max(times)} ms'
    return text


def _milliseconds(probe) -> int:
    """IOS counts in whole milliseconds of its clock."""
    return probe.received // MILLISECOND - probe.sent // MILLISECOND


@command
def terminal_length(session, parsed):
    session.length = parsed.args['lines']


@command
def traceroute(session, parsed):
    return to_target(session, parsed.args['target'], _traceroute)


def _traceroute(session, address: IPv4Address, name: str, job):
    shown = []

    def hop(ttl: int, probes) -> None:
        job.write(('\n' if shown else '') + hop_line(ttl, probes))
        shown.append(ttl)
    trace = Traceroute(session.device.stack, address, on_hop=hop)
    trace.on_done = job.finish
    target = str(address) if name == str(address) else f'{name} ({address})'
    header = '\n'.join(['Type escape sequence to abort.', f'Tracing the route to {target}',
                        'VRF info: (vrf in name/id, vrf out name/id)'])

    def start() -> None:
        job.stop = trace.abort
        trace.start()
    return header, start


def hop_line(ttl: int, probes) -> str:
    """  2 10.0.0.2 4 msec *  0 msec: the address once, then each probe."""
    address = next((p.source for p in probes if p.source is not None), None)
    if address is None:
        return f'{ttl:>3}  *  *  *'
    parts = []
    for probe in probes:
        flag = None
        if probe.outcome in ('unreachable', 'host-unreachable'):
            flag = FLAGS.get(probe.code)
        if flag is not None:
            parts.append(flag + ' ')
        elif probe.source is None:
            parts.append('* ')
        else:
            parts.append(f'{_milliseconds(probe)} msec')
    return f'{ttl:>3} {address} ' + ' '.join(parts).rstrip()


# ---- saving, erasing, reloading ----

def _save(session) -> str:
    session.system.save()
    return 'Building configuration...\n[OK]'


@command
def write_memory(session, parsed):
    return _save(session)


@command
def copy_running_startup(session, parsed):
    def answer(typed: str):
        return _save(session) if typed.strip() in ('', 'startup-config') else ''
    return session.ask('Destination filename [startup-config]? ', answer)


@command
def copy_startup_running(session, parsed):
    def answer(typed: str):
        return _merge_startup(session) if typed.strip() in ('', 'running-config') else ''
    return session.ask('Destination filename [running-config]? ', answer)


def _merge_startup(session):
    system = session.system
    if system.startup is None:
        return fail('%Error opening nvram:/startup-config (No such file or directory)')
    system.apply(system.startup)
    system.log('%SYS-5-CONFIG_I: Configured from memory by console')
    return ''


@command
def erase_startup(session, parsed):
    def answer(typed: str):
        if typed.strip().lower().startswith('n'):
            return ''
        system = session.system
        system.startup = None
        system.saved_at = None
        system.log('%SYS-7-NV_BLOCK_INIT: Initialized the geometry of nvram')
        return '[OK]\nErase of nvram: complete'
    return session.ask('Erasing the nvram filesystem will remove all configuration files! '
                       'Continue? [confirm]', answer)


@command
def reload(session, parsed):
    if session.system.dirty:
        return _ask_save(session)
    return _confirm_reload(session)


def _ask_save(session) -> Reply:
    def answer(typed: str):
        word = typed.strip().lower()
        if word and 'yes'.startswith(word):
            text = _save(session)
            _confirm_reload(session)
            return text
        if word and 'no'.startswith(word):
            return _confirm_reload(session)
        _ask_save(session)
        return "% Please answer 'yes' or 'no'."
    return session.ask('System configuration has been modified. Save? [yes/no]: ', answer)


def _confirm_reload(session) -> Reply:
    def answer(typed: str):
        if typed.strip().lower().startswith('n'):
            return ''
        system = session.system
        system.log('%SYS-5-RELOAD: Reload requested by console. Reload Reason: Reload Command.')
        text = '\n'.join(session.take_log())
        system.boot(system.startup)
        return Reply(text + '\n\n\nPress RETURN to get started!', closed=True)
    return session.ask('Proceed with reload? [confirm]', answer)
