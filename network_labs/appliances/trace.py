"""traceroute / tracert from a node's terminal, as each device prints it.

A running micro-VM answers hop by hop: the guest agent sends one UDP probe at a given TTL (BusyBox traceroute, 1 s
wait) and the routers on the way reply with ICMP time exceeded, the destination with port unreachable, a router
without a route with net unreachable (!N). walk() asks three probes per hop, as IOS and Windows do, and one only when
the first stays silent. A stopped lab answers from the network model (the path a probe would take, each router's
address on the port it arrives by). Unlike a real IOS, which goes on to 30 hops until Ctrl+Shift+6, the trace stops
after a few silent hops in a row: the terminal waits for the whole answer.

Each device prints the same hops its own way: IOS « msec », Huawei « tracert », Junos FreeBSD's traceroute, EOS and
PAN-OS Linux' (« address (address) »: no name to show without reverse DNS), FortiOS its own header, MikroTik a table
(« /tool traceroute », the rows after three probes, as count=3 leaves them), a PC BusyBox or Windows' tracert.
"""
import ipaddress
import re

MAX_HOPS = 15
SILENT_STOP = 3
_IOS = r'tr(?:a(?:c(?:e(?:r(?:o(?:u(?:t(?:e)?)?)?)?)?)?)?)?'  # tr … traceroute, as IOS abbreviates it
SYNTAX = {'ios': rf'{_IOS}(?: ip)? (\S+)', 'eos': r'traceroute (\S+)', 'vrp': r'tracert (\S+)',
          'junos': r'traceroute (?:no-resolve )?(\S+)(?: no-resolve)?', 'panos': r'traceroute host (\S+)',
          'fortios': r'execute traceroute (\S+)', 'routeros': r'/tool traceroute (?:address=)?(\S+)'}
# After « traceroute to A (A), », as each one goes on: Junos FreeBSD's, EOS and PAN-OS Linux', FortiOS its own.
UNIX_HEADERS = {'junos': '{} hops max, 40 byte packets', 'eos': '{} hops max, 60 byte packets',
                'panos': '{} hops max, 60 byte packets', 'fortios': '{} hops max, 3 probe packets per hop, 84 byte packets'}
ROUTEROS_STATUS = {'!N': 'net unreachable', '!H': 'host unreachable', '!X': 'admin prohibited', '!P': 'protocol unreachable'}


def probe(code, output):
    """One BusyBox traceroute probe: {'address', 'time_ms', 'flag'}; address None for « * »."""
    match = re.search(r'^\s*\d+\s+(\d+\.\d+\.\d+\.\d+)\s+([\d.]+) ms(?:\s+(![A-Z]?))?', output, re.M)
    if match:
        return {'address': match[1], 'time_ms': float(match[2]), 'flag': match[3]}
    unreachable = code != 0 and 'unreachable' in output.lower()  # no route on the node itself
    return {'address': None, 'time_ms': None, 'flag': '!N' if unreachable else None}


def walk(send, destination, max_hops=MAX_HOPS):
    """{'destination', 'hops': [{'ttl', 'probes'}], 'reached'}: SEND(ttl) gives one probe's outcome."""
    hops, silent = [], 0
    for ttl in range(1, max_hops + 1):
        probes = [send(ttl)]
        answered = probes[0]['address'] is not None or probes[0]['flag']
        probes += [send(ttl) for _ in range(2)] if answered else [dict(probes[0]), dict(probes[0])]
        hops.append({'ttl': ttl, 'probes': probes})
        address = next((p['address'] for p in probes if p['address']), None)
        flag = next((p['flag'] for p in probes if p['flag']), None)
        if address == destination or flag:
            return {'destination': destination, 'hops': hops, 'reached': address == destination and not flag}
        silent = silent + 1 if address is None else 0
        if silent >= SILENT_STOP:
            break
    return {'destination': destination, 'hops': hops, 'reached': False}


def from_model(model, source, destination):
    """The same result from the network model, for a stopped lab."""
    found = model.trace(source, destination)
    hops = []
    for ttl, address in enumerate(found['hops'], 1):
        hops.append({'ttl': ttl, 'probes': [{'address': address, 'time_ms': 1.0 if address else None, 'flag': None}] * 3})
    if not found['reached']:  # silent hops until SILENT_STOP in a row, as walk() stops
        trailing = 0
        for address in reversed(found['hops']):
            if address:
                break
            trailing += 1
        for ttl in range(len(hops) + 1, min(MAX_HOPS, len(hops) + SILENT_STOP - trailing) + 1):
            hops.append({'ttl': ttl, 'probes': [{'address': None, 'time_ms': None, 'flag': None}] * 3})
    return {'destination': str(destination), 'hops': hops, 'reached': found['reached'], 'why': found['why']}


def parse(syntax, command):
    """(True, address or None) for a traceroute line of SYNTAX ('host' for a PC), (False, None) otherwise."""
    line = ' '.join(command.split())
    pattern = r'(?:traceroute|tracert)(?: -n)? (\S+)' if syntax == 'host' else SYNTAX.get(syntax)
    match = re.fullmatch(pattern, line, re.IGNORECASE) if pattern else None
    if not match:
        return False, None
    try:
        return True, str(ipaddress.IPv4Address(match[1]))
    except ValueError:
        return True, None


def _first(hop):
    return next((p['address'] for p in hop['probes'] if p['address']), None)


def ios_text(result):
    lines = ['Type escape sequence to abort.', f'Tracing the route to {result["destination"]}',
             'VRF info: (vrf in name/id, vrf out name/id)']
    for hop in result['hops']:
        address = _first(hop)
        if address is None and not any(p['flag'] for p in hop['probes']):
            lines.append(f'{hop["ttl"]:>3}  *  *  *')
            continue
        parts = []
        for p in hop['probes']:
            if p['flag']:
                parts.append({'!X': '!A'}.get(p['flag'], p['flag']) + ' ')
            elif p['address'] is None:
                parts.append('* ')
            else:
                parts.append(f'{round(p["time_ms"])} msec')
        lines.append(f'{hop["ttl"]:>3} {address or "*"} ' + ' '.join(parts).rstrip())
    return '\n'.join(lines)


def vrp_text(result):
    lines = [f' traceroute to {result["destination"]}({result["destination"]}), max hops: {MAX_HOPS} ,packet length: 40,'
             'press CTRL_C to break']
    for hop in result['hops']:
        address = _first(hop)
        if address is None:
            lines.append(f' {hop["ttl"]} * * *')
            continue
        times = ['*' if p['address'] is None else f'{max(1, round(p["time_ms"]))} ms' for p in hop['probes']]
        lines.append(f' {hop["ttl"]} {address} ' + '  '.join(times))
    return '\n'.join(lines)


def busybox_text(result):
    lines = [f'traceroute to {result.get("name") or result["destination"]} ({result["destination"]}), {MAX_HOPS} hops max, '
             '46 byte packets']
    for hop in result['hops']:
        address = _first(hop)
        if address is None:
            lines.append(f'{hop["ttl"]:>2}  *  *  *')
            continue
        times = ['*' if p['address'] is None else f'{p["time_ms"]:.3f} ms' + (f' {p["flag"]}' if p['flag'] else '')
                 for p in hop['probes']]
        lines.append(f'{hop["ttl"]:>2}  {address}  ' + '  '.join(times))
    return '\n'.join(lines)


def windows_text(result, french=False):
    """tracert as a Packet Tracer (Windows) PC prints it; a Windows PC of the laboratory (French Windows) in French."""
    shown = f'{result["name"]} [{result["destination"]}]' if result.get('name') else result['destination']
    lines = ['', f'Détermination de l’itinéraire vers {shown} avec un maximum de {MAX_HOPS} sauts.' if french
             else f'Tracing route to {shown} over a maximum of {MAX_HOPS} hops:', '']  # after an empty line, as Windows
    for hop in result['hops']:
        address = _first(hop)
        cells = []
        for p in hop['probes']:
            if p['address'] is None:
                cells.append(f'{"*":>5}   ')
            else:
                cells.append(f'{"<1" if p["time_ms"] < 1 else round(p["time_ms"]):>5} ms')
        lost = 'Délai d’attente de la demande dépassé.' if french else 'Request timed out.'
        lines.append(f'{hop["ttl"]:>3} ' + ' '.join(cells) + '  ' + (address or lost))
    lines += ['', 'Itinéraire déterminé.' if french else 'Trace complete.']
    return '\n'.join(lines)


def unix_text(result, header, resolve):
    """FreeBSD's and Linux' traceroute: « ttl  address (address)  time ms … » (the address alone with no-resolve, or on
    FortiOS), « * » for a silent probe, the address again when a probe of the hop answers from another router."""
    destination = result['destination']
    lines = [f'traceroute to {destination} ({destination}), {header}']
    for hop in result['hops']:
        line, last = f'{hop["ttl"]:>2} ', None
        for p in hop['probes']:
            if p['address'] is None:
                line += ' *'
                continue
            if p['address'] != last:
                line += f' {p["address"]} ({p["address"]})' if resolve else f' {p["address"]}'
                last = p['address']
            line += f'  {p["time_ms"]:.3f} ms' + (f' {p["flag"]}' if p['flag'] else '')
        lines.append(line)
    return '\n'.join(lines)


def _ros_number(value):
    """A time as RouterOS shows it: one decimal at most (0.4, 1, 11.6)."""
    return f'{value:.1f}'.rstrip('0').rstrip('.')


def _ros_row(*cells):
    number, address, *rest = cells
    middle = ' '.join(f'{cell:>{width}}' for cell, width in zip(rest[:-1], (4, 4, 7, 7, 7, 7, 7)))
    return f'{number:>2} {address:<32} {middle} {rest[-1]}'.rstrip()


def routeros_text(result):
    """« /tool traceroute » on RouterOS 6: one row per hop, its loss, the last time, then average, best, worst and
    standard deviation (ms); a silent hop reads 100% and timeout."""
    lines = [_ros_row('#', 'ADDRESS', 'LOSS', 'SENT', 'LAST', 'AVG', 'BEST', 'WORST', 'STD-DEV', 'STATUS')]
    for hop in result['hops']:
        probes = hop['probes']
        times = [p['time_ms'] for p in probes if p['address'] is not None]
        loss = f'{round(100 * (len(probes) - len(times)) / len(probes))}%'
        status = ROUTEROS_STATUS.get(next((p['flag'] for p in probes if p['flag']), None), '')
        if not times:
            lines.append(_ros_row(hop['ttl'], '', loss, len(probes), '' if status else 'timeout', '', '', '', '', status))
            continue
        mean = sum(times) / len(times)
        deviation = (sum((t - mean) ** 2 for t in times) / len(times)) ** 0.5
        last = probes[-1]['time_ms'] if probes[-1]['address'] is not None else None
        lines.append(_ros_row(hop['ttl'], _first(hop), loss, len(probes), 'timeout' if last is None else f'{_ros_number(last)}ms',
                              _ros_number(mean), _ros_number(min(times)), _ros_number(max(times)), _ros_number(deviation),
                              status))
    return '\n'.join(lines)


def text(syntax, result, command='', french=False):
    if syntax == 'ios':
        return ios_text(result)
    if syntax == 'vrp':
        return vrp_text(result)
    if syntax == 'routeros':
        return routeros_text(result)
    if syntax in UNIX_HEADERS:  # FortiOS prints addresses only; Junos too with « no-resolve »
        resolve = syntax != 'fortios' and 'no-resolve' not in command.lower().split()
        return unix_text(result, UNIX_HEADERS[syntax].format(MAX_HOPS), resolve)
    if syntax == 'host' and command.split()[0].lower() == 'tracert':
        return windows_text(result, french)
    return busybox_text(result)


def unknown(syntax, command=''):
    """The reply to a traceroute whose destination is no IPv4 address (a router resolves no name here)."""
    if syntax == 'ios':
        return '% Unrecognized host or address, or protocol not running.'
    if syntax == 'vrp':
        return 'Error: The host name or IP address is invalid.'
    if syntax == 'routeros':
        return 'invalid value for argument address'
    if syntax in ('junos', 'fortios', 'panos'):
        match = re.fullmatch(SYNTAX[syntax], ' '.join(command.split()), re.IGNORECASE)
        return f'traceroute: unknown host {match[1] if match else ""}'.rstrip()
    return 'traceroute: bad address'
