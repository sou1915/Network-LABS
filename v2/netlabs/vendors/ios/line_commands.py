"""Line configuration: `line con 0` and `line vty`."""

from __future__ import annotations

from ...cli.reply import fail
from .handlers import command
from .passwords import is_type7, type7
from .system import DEFAULT_TIMEOUT


def _lines(session):
    kind, numbers = session.target
    return [session.settings.lines[(kind, number)] for number in numbers]


@command
def line_password(session, parsed):
    if 'hidden' in parsed.args:
        if not is_type7(parsed.args['hidden']):
            return fail(session.marker(parsed.starts[-1]))
        text, encrypted = parsed.args['hidden'], True
    elif session.settings.password_encryption:
        text, encrypted = type7(parsed.args['password'], session.system.rng.randrange(16)), True
    else:
        text, encrypted = parsed.args['password'], False
    for line in _lines(session):
        line.password, line.encrypted = text, encrypted


@command
def no_line_password(session, parsed):
    for line in _lines(session):
        line.password, line.encrypted = None, False


@command
def login(session, parsed):
    kind, numbers = session.target
    warnings = []
    for number, line in zip(numbers, _lines(session)):
        line.login = True
        absolute = _absolute(session, kind, number)
        if line.password is None and absolute is not None:
            warnings.append(f"% Login disabled on line {absolute}, until 'password' is set")
    return '\n'.join(warnings)


def _absolute(session, kind: str, number: int) -> int | None:
    """The line's number in `show line`: the console is 0; a 2960's vty lines follow it."""
    if kind == 'con':
        return 0
    return number + 1 if session.device.kind == 'switch' else None


@command
def no_login(session, parsed):
    for line in _lines(session):
        line.login = False


@command
def exec_timeout(session, parsed):
    value = (parsed.args['minutes'], parsed.args.get('seconds', 0))
    for line in _lines(session):
        line.exec_timeout = None if value == DEFAULT_TIMEOUT else value


@command
def no_exec_timeout(session, parsed):
    for line in _lines(session):
        line.exec_timeout = None


@command
def logging_synchronous(session, parsed):
    for line in _lines(session):
        line.logging_synchronous = True


@command
def no_logging_synchronous(session, parsed):
    for line in _lines(session):
        line.logging_synchronous = False


@command
def transport_input(session, parsed):
    for line in _lines(session):
        line.transport_input = parsed.keywords[-1]


@command
def stopbits(session, parsed):
    """One stop bit, the default: an IOS XE router writes it under `line con 0`."""
