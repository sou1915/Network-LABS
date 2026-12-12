"""ipconfig: the card's settings (`/all` for every line), and DHCP's `/renew` and `/release`.

`/renew` and `/release` follow ipconfig's own code (Windows Server 2003, whose source is public):
ipconfig checks the card, asks the DHCP client and waits for it, then prints its title and
either an error or the settings as plain `ipconfig` shows them. The errors of a French Windows
are not known: the lab says them in its own words.
"""

from __future__ import annotations

from fnmatch import fnmatchcase

from ...cli.job import OutputJob
from ...cli.reply import Reply
from ...engine.scheduler import SECOND
from .commands import ADAPTER, DESCRIPTION, lab, options
from .text import CONTINUATION, field, lab_line, long_date

ENDLESS = 0xFFFFFFFF  # seconds: Windows dates the end of an endless lease 2^32 - 1 s on


def ipconfig(session, args):
    words = options(args)
    if words in ([], ['/all']):
        return Reply(ipconfig_text(session, full=bool(words)) + '\n')
    if words[0] in ('/renew', '/release') and len(words) <= 2:
        adapter = words[1].strip('"') if len(words) == 2 else None
        if words[0] == '/renew':
            return renew(session, adapter)
        return release(session, adapter)
    return lab('ipconfig')


def ipconfig_text(session, full: bool) -> str:
    text, language, device = session.text, session.language, session.device
    dhcp = device.dhcp
    lease = dhcp.lease if dhcp.enabled else None
    suffix = (lease.domain or '') if lease is not None else ''

    def line(key: str, value: str = '') -> str:
        return field(language, key, value)

    lines = ['', text['ip_configuration'], '']
    if full:
        lines += [line('host', device.hostname), line('primary_suffix'),
                  line('node_type', text['hybrid']), line('routing', text['no']),
                  line('wins', text['no'])]
        if suffix:
            lines.append(line('search_list', suffix))
    lines += ['', text['adapter'].format(name=ADAPTER), '']
    card = [line('description', DESCRIPTION), line('physical', device.nic.mac.windows()),
            line('dhcp', text['yes'] if dhcp.enabled else text['no']),
            line('autoconfig', text['yes'])] if full else []
    if not device.nic.is_up:
        lines += [line('media', text['disconnected']), line('suffix', suffix)] + card
        return '\n'.join(lines)
    lines += [line('suffix', suffix)] + card
    address = device.address
    if address is not None:
        preferred = text['preferred'] if full else ''
        lines += [line('ipv4', f'{address.ip}{preferred}'), line('mask', str(address.netmask))]
        if full and lease is not None:
            ends = lease.obtained + (lease.seconds or ENDLESS) * SECOND
            lines += [line('lease_obtained', _date(session, lease.obtained)),
                      line('lease_expires', _date(session, ends))]
    if lease is not None:
        gateways, servers = lease.routers, lease.dns
    else:
        gateways = (device.gateway,) if device.gateway is not None else ()
        servers = (device.dns,) if device.dns is not None else ()
    lines += _entries(line('gateway', _first(gateways)), gateways)
    if full:
        if lease is not None:
            lines.append(line('dhcp_server', str(lease.server)))
        if servers:
            lines += _entries(line('dns', _first(servers)), servers)
        lines.append(line('netbios', text['enabled']))
    if dhcp.enabled and dhcp.unanswered:
        lines += ['', lab_line('apipa')]
    return '\n'.join(lines)


def _first(values) -> str:
    return str(values[0]) if values else ''


def _entries(first: str, values) -> list[str]:
    """A line with the first value, then one line for each other value, under it."""
    return [first] + [CONTINUATION + str(value) for value in values[1:]]


def _date(session, when: int) -> str:
    return long_date(session.language, session.system.now(when))


# ---- /renew and /release ----

def renew(session, adapter: str | None) -> Reply:
    """Ask the DHCP server again (a new lease, or the same one for longer)."""
    problem = _problem(session, adapter, releasing=False)
    if problem is not None:
        return problem
    job = _job()

    def done(success: bool) -> None:
        if success:
            _finish(job, ipconfig_text(session, full=False) + '\n')
        else:
            _finish(job, _title(session) + _message(session, 'renew_failed') + '\n')
    session.device.dhcp.renew(done)
    return Reply('', job)


def release(session, adapter: str | None) -> Reply:
    """Give the address back to the DHCP server; the card has none afterwards."""
    problem = _problem(session, adapter, releasing=True)
    if problem is not None:
        return problem
    job = _job()
    session.device.dhcp.release(
        lambda: _finish(job, ipconfig_text(session, full=False) + '\n'))
    return Reply('', job)


def _problem(session, adapter: str | None, releasing: bool) -> Reply | None:
    """What ipconfig prints instead of asking DHCP, checked in its order, or None. A card
    with a fixed address is skipped when no card is named (« no adapter … »)."""
    device = session.device
    if adapter is not None and not fnmatchcase(ADAPTER.lower(), adapter.lower()):
        key = 'no_match'
    elif not device.dhcp.enabled:
        key = 'no_match' if adapter is None else 'not_dhcp'
    elif not device.nic.is_up:
        key = 'media_sense'
    elif releasing and device.address is None:
        key = 'zero_address'
    else:
        return None
    return Reply(_title(session) + _message(session, key) + '\n', failed=True)


def _message(session, key: str) -> str:
    """Windows' message, or the lab's sentence where a French Windows' one is not known."""
    message = session.text.get(key)
    if message is None:
        return lab_line(key, name=ADAPTER)
    return message.format(name=ADAPTER)


def _title(session) -> str:
    return '\n' + session.text['ip_configuration'] + '\n\n'


def _job() -> OutputJob:
    """ipconfig waits for the DHCP client and prints everything at the end; Ctrl+C stops it
    (DHCP goes on)."""
    job = OutputJob()
    job.stop = lambda: _finish(job, '^C')
    return job


def _finish(job: OutputJob, text: str) -> None:
    if not job.done:
        job.finish(text)
