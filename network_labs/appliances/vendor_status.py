"""The first commands typed on a router or a firewall, as each brand prints them: Huawei « display version », MikroTik
« /system identity print », « /system resource print » and « /system clock print », FortiGate « get system status », Palo
Alto « show system info » and « show clock », Juniper « show system uptime » (Cisco and Arista « show version »:
ios_exec.version).

The node's own values fill them: its name, its model, its memory, the clock (moved by « clock set » as on IOS) and the
time since its terminal opened (IOS's « uptime is »). The software version is the one the CLI copies, marked as Network
LABS's; nothing else is made up (no serial number, licence, load or counter): the lines that would need one are left out.
"""
import datetime
import time

COMMANDS = {'vrp': ('display version',), 'routeros': ('/system identity print', '/system resource print', '/system clock print'),
            'fortios': ('get system status',), 'panos': ('show system info', 'show clock'), 'junos': ('show system uptime',)}
NOTE = 'Network LABS : micro-VM Linux, CLI {} (sous-ensemble).'


ROUTEROS_VERSION = '6.49.10 (long-term)'  # what the MikroTik nodes say they run

def wanted(syntax, command):
    """The command COMMAND stands for in SYNTAX, None for another one. All but PAN-OS take the start of each word
    (« dis ver », « /sys res pr », « get sys stat », « show sys up »)."""
    typed = command.lower().split()
    for known in COMMANDS.get(syntax, ()):
        full = known.split()
        if typed == full or syntax != 'panos' and len(typed) == len(full) and all(f.startswith(w) for w, f in zip(typed, full)):
            return known
    return None


def answer(console, command):
    """The console's reply to COMMAND; None when COMMAND is not one of these."""
    known = wanted(console.syntax, command)
    if known is None:
        return None
    seconds = max(0, int(time.monotonic() - console.started))
    now = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=console.clock_offset)
    return PRINTERS[known](console.node(), seconds, now)


def _model(node):
    from .native_models import MODELS
    return MODELS.get(node.get('model'), {}).get('model', '')


def _plural(count, unit, bsd=False):
    """VRP writes « 0 week, 1 day, 2 hours »; FreeBSD's w(1) every count but one in the plural (« 0 secs »)."""
    return f'{count} {unit}' + ('s' if (count != 1 if bsd else count > 1) else '')


def _ctime(now):
    """« Sun Dec  6 01:33:56 2026 », as C's ctime() writes it."""
    return now.strftime('%a %b ') + f'{now.day:>2}' + now.strftime(' %H:%M:%S %Y')


def vrp_version(node, seconds, now):
    """« display version »: the AR router's or S switch's VRP banner and its uptime in weeks, days, hours, minutes."""
    product = _model(node).split()[-1] if _model(node) else 'AR6120'
    switch = node.get('role') == 'switch'
    minutes = seconds // 60
    weeks, days, hours = minutes // 10080, minutes // 1440 % 7, minutes // 60 % 24
    span = ', '.join(_plural(n, unit) for n, unit in ((weeks, 'week'), (days, 'day'), (hours, 'hour'), (minutes % 60, 'minute')))
    release = 'V200R011C10' if switch else 'V300R021C10'
    return '\n'.join(['Huawei Versatile Routing Platform Software',
                      f'VRP (R) software, Version 5.170 ({product} {release}, modèle Network LABS)',
                      'Copyright (C) 2000-2021 HUAWEI TECH CO., LTD',
                      f'HUAWEI {product} Routing Switch uptime is {span}' if switch else f'Huawei {product} Router uptime is {span}',
                      NOTE.format('VRP')])


def _ros_span(seconds):
    """RouterOS' duration: « 5m12s », « 1h0m3s », « 2w1d3h4m5s »."""
    parts, started = [], False
    for unit, size in (('w', 604800), ('d', 86400), ('h', 3600), ('m', 60)):
        count, seconds = divmod(seconds, size)
        started = started or count > 0
        if started:
            parts.append(f'{count}{unit}')
    return ''.join(parts) + f'{seconds}s'


def _ros_items(pairs):
    """RouterOS' « print » of one item: each key right-aligned on the longest."""
    width = max(len(key) for key, _ in pairs) + 2
    return '\n'.join(f'{key:>{width}}: {value}' for key, value in pairs)


def ros_identity(node, seconds, now):
    return _ros_items([('name', node['name'])])


def ros_resource(node, seconds, now):
    board = _model(node).split(' /')[0] or 'CCR'
    board = {'Cloud Hosted Router': 'CHR'}.get(board, board)
    return _ros_items([('uptime', _ros_span(seconds)), ('version', ROUTEROS_VERSION),
                       ('total-memory', f'{float(node.get("memory_mib") or 128):.1f}MiB'), ('board-name', board),
                       ('platform', 'MikroTik')])


def ros_clock(node, seconds, now):
    """« /system clock print »: the time and the date (« dec/06/2026 »), on UTC as the lab's clock is."""
    return _ros_items([('time', now.strftime('%H:%M:%S')), ('date', now.strftime('%b/%d/%Y').lower()),
                       ('time-zone-autodetect', 'yes'), ('time-zone-name', 'manual'), ('gmt-offset', '+00:00'),
                       ('dst-active', 'no')])


def forti_status(node, seconds, now):
    """« get system status »: the firmware line of a FortiGate VM, the name, the mode, the clock."""
    return '\n'.join(['Version: FortiGate-VM64 v7.2.5,build1517,230606 (GA.F)', f'Hostname: {node["name"]}',
                      'Operation Mode: NAT', 'Current virtual domain: root', 'Current HA mode: standalone',
                      'System time: ' + now.strftime('%a %b %d %H:%M:%S %Y'), NOTE.format('FortiOS')])


def panos_info(node, seconds, now):
    """« show system info »: a blank line, then « key: value » lines (a PA-VM's family and model)."""
    days, rest = divmod(seconds, 86400)
    uptime = f'{days} days, {rest // 3600}:{rest // 60 % 60:02d}:{rest % 60:02d}'
    return '\n'.join(['', f'hostname: {node["name"]}', f'time: {_ctime(now)}', f'uptime: {uptime}', 'family: vm',
                      'model: PA-VM', 'sw-version: 10.2.4', 'operational-mode: normal', NOTE.format('PAN-OS')])


def panos_clock(node, seconds, now):
    """« show clock », as date(1) prints it: « Sun Dec  6 01:33:56 UTC 2026 »."""
    text = _ctime(now)
    return text[:-5] + ' UTC' + text[-5:]


def junos_uptime(node, seconds, now):
    """« show system uptime »: the clock, the boot time and how long ago, then FreeBSD's « w » line (no load averages:
    the lab does not measure them)."""
    booted = now - datetime.timedelta(seconds=seconds)
    days, rest = divmod(seconds, 86400)
    ago = (f'{days // 7}w' if days >= 7 else '') + (f'{days % 7}d ' if days else '') + \
        f'{rest // 3600:02d}:{rest // 60 % 60:02d}' + ('' if days else f':{rest % 60:02d}')
    days, rest = divmod(seconds + 30 if seconds > 60 else seconds, 86400)  # w(1) rounds to the nearest minute
    hours, minutes = rest // 3600, rest // 60 % 60
    span = (f' {_plural(days, "day", True)},' if days else '') + \
        (f' {hours:2d}:{minutes:02d}' if hours and minutes else f' {_plural(hours, "hr", True)}' if hours else
         f' {_plural(minutes, "min", True)}' if minutes else f' {_plural(rest % 60, "sec", True)}')
    clock = now.strftime('%I:%M%p').lstrip('0').rjust(7)
    return '\n'.join([now.strftime('Current time: %Y-%m-%d %H:%M:%S UTC'), 'Time Source:  LOCAL CLOCK',
                      booted.strftime('System booted: %Y-%m-%d %H:%M:%S UTC') + f' ({ago} ago)',
                      f'{clock}  up{span}, 1 user'])


PRINTERS = {'display version': vrp_version, '/system identity print': ros_identity, '/system resource print': ros_resource,
            '/system clock print': ros_clock,
            'get system status': forti_status, 'show system info': panos_info, 'show clock': panos_clock,
            'show system uptime': junos_uptime}
