"""MikroTik RouterOS 6 « print » for the menus routeros_store keeps and the services they drive: the pools and their used
addresses, the DHCP servers, networks and leases, the relays, NAT, the firewall's filter and its tracked connections,
RIP and OSPF, the users and the services.

Each print lists what the lab holds or what the running guest reports (its DHCP leases, tracked connections, OSPF
neighbours, RIP routes), from the same sources as the other brands' displays. A column RouterOS fills from counters or
timers the lab does not keep (last seen, time-outs, rates, packet counts, last login) is left out, never made up.
"""
import ipaddress
import re

from . import routeros_store as store
from .native_models import port_names

WIDTH = 79  # RouterOS wraps a long « key=value » entry at the terminal's width


def answer(console, command):
    """The reply to a RouterOS print this module answers, or None for another command."""
    typed = ' '.join(command.split()).lower()
    for pattern, printer in PRINTS:
        if re.fullmatch(pattern, typed):
            return printer(console)
    return None


def known(command):
    """True when COMMAND (written in full) is one of these prints (the catalogue's examples are checked against it)."""
    return any(re.fullmatch(pattern, command.lower()) for pattern, _ in PRINTS)


def _layout(legend, columns, rows):
    """A RouterOS table: LEGEND (« Flags: X - disabled… », None when the menu has no flags), COLUMNS [(title, width)]
    (a negative width aligns right) and ROWS [(flags, values, comment)]: each entry's number, its flags when the menu has
    some, its « ;;; comment » on a line of its own."""
    lead = 6 if legend else 3

    def cells(values):
        return ''.join(f'{str(v):>{-w}} ' if w < 0 else f'{str(v):<{w}}' for v, (_, w) in zip(values, columns))
    lines = [legend] if legend else []
    lines.append((f'{"#":>2}'.ljust(lead) + cells([title for title, _ in columns])).rstrip())
    for index, (flags, values, comment) in enumerate(rows):
        start = f'{index:>2} {flags:<2} ' if legend else f'{index:>2} '
        if comment:
            lines += [f'{start};;; {comment}', ' ' * lead + cells(values).rstrip()]
        else:
            lines.append((start + cells(values)).rstrip())
    return '\n'.join(lines)


def _wrapped(lead, pairs, indent=None):
    """LEAD then « key=value » PAIRS, wrapped as RouterOS wraps them (the next lines under the first pair)."""
    indent = ' ' * (len(lead) if indent is None else indent)
    lines, line = [], lead
    for pair in pairs:
        if line.strip() and len(line) + len(pair) + 1 > WIDTH and line != lead:
            lines.append(line.rstrip())
            line = indent
        line += pair + ' '
    lines.append(line.rstrip())
    return lines


def _pairs(row, keys):
    return [f'{key}={store.quoted(row[key])}' for key in keys if row.get(key)]


def _label(node, port):
    return port_names(node).get(port, port)


# ---- DHCP ----

def _pool_names(node):
    """{pool name: (first, last) of the run the micro-VM serves} for the pools the router serves."""
    from .dhcp import pools
    return {pool.get('name', 'LAN'): (pool['start'], pool['end']) for pool in pools(node)}


def pools(console):
    """« /ip pool print »: the pools as RouterOS holds them (made in the GUI: the lines that serve them)."""
    rows = [('', [row.get('name', ''), row.get('ranges', '')], row.get('comment'))
            for row in store.dhcp_view(console.node())['/ip pool']]
    return _layout(None, [('NAME', 21), ('RANGES', 0)], rows)


def _static_addresses(view):
    return {row['address'] for row in view['/ip dhcp-server lease']}


def pools_used(console):
    """« /ip pool used print »: the addresses the DHCP server has given from each pool (its static leases are not
    taken from a pool)."""
    node = console.node()
    view = store.dhcp_view(node)
    fixed = _static_addresses(view)
    ranges = [(row.get('name', ''), store.ranges(row['ranges'])) for row in view['/ip pool'] if row.get('ranges')]
    lines = [f'{"POOL":<21}{"ADDRESS":<17}{"OWNER":<7}INFO']
    for lease in sorted(console.dhcp_bindings(), key=lambda lease: ipaddress.IPv4Address(lease['address'])):
        address = ipaddress.IPv4Address(lease['address'])
        name = next((n for n, found in ranges if any(first <= address <= last for first, last in found)), None)
        if name is not None and lease['address'] not in fixed:
            lines.append(f'{name:<21}{lease["address"]:<17}{"DHCP":<7}{lease["mac"].upper()}'.rstrip())
    return '\n'.join(lines)


def servers(console):
    """« /ip dhcp-server print »: the servers (RouterOS adds them disabled); the lab says what an enabled server does
    not serve, or the run of addresses its micro-VM hands out when that is not the whole range."""
    node = console.node()
    view = store.dhcp_view(node)
    served = _pool_names(node)
    pool_ranges = {row.get('name'): row.get('ranges', '') for row in view['/ip pool']}
    rows, notes = [], []
    for row in view['/ip dhcp-server']:
        enabled = row.get('disabled', 'yes') == 'no'
        relay = row.get('relay', '')
        rows.append(('' if enabled else 'X', [row.get('name', ''), row.get('interface', ''), relay,
                                              row.get('address-pool', 'static-only'), row.get('lease-time', '10m')],
                     row.get('comment')))
        name = row.get('name', '')
        if not enabled:
            continue
        if name not in served:
            notes.append(f'Network LABS : {name} ne distribue rien : il lui faut un pool, une entrée /ip dhcp-server network '
                         'qui contient sa plage et une adresse sur son port.')
            continue
        first, last = served[name]
        if pool_ranges.get(row.get('address-pool')) != f'{first}-{last}':
            notes.append(f'Network LABS : {name} distribue {first} - {last} (le serveur DHCP de la micro-VM : la première '
                         f'plage du pool, {store.POOL_LIMIT} adresses au plus).')
    table = _layout('Flags: D - dynamic, X - disabled, I - invalid',
                    [('NAME', 13), ('INTERFACE', 13), ('RELAY', 16), ('ADDRESS-POOL', 15), ('LEASE-TIME', 0)], rows)
    return '\n'.join([table] + notes)


def networks(console):
    """« /ip dhcp-server network print »: the gateway and DNS servers each network's clients get."""
    rows = [('', [row.get('address', ''), row.get('gateway', ''), row.get('dns-server', '')], row.get('comment'))
            for row in store.dhcp_view(console.node())['/ip dhcp-server network']]
    return _layout(None, [('ADDRESS', 19), ('GATEWAY', 16), ('DNS-SERVER', 0)], rows)


def leases(console):
    """« /ip dhcp-server lease print »: the static leases (bound once their client has its address, else waiting),
    then the dynamic ones the server gave."""
    from .dhcp import pool_network, pools, with_pool
    node = console.node()
    view = store.dhcp_view(node)
    bindings = {lease['address']: lease for lease in console.dhcp_bindings()}
    rows = []
    for row in view['/ip dhcp-server lease']:
        bound = bindings.get(row['address'])
        status = 'bound' if bound and bound['mac'].upper() in ('', row['mac-address']) else 'waiting'
        rows.append(('X' if row.get('disabled') == 'yes' else '',
                     [row['address'], row['mac-address'], (bound or {}).get('hostname', '') if status == 'bound' else '',
                      row.get('server', 'all'), status], row.get('comment')))
    fixed = _static_addresses(view)
    networks_of = [(pool_network(with_pool(node, pool)), pool.get('name', 'LAN')) for pool in pools(node)]
    for address in sorted(set(bindings) - fixed, key=ipaddress.IPv4Address):
        lease = bindings[address]
        server = next((name for network, name in networks_of if ipaddress.IPv4Address(address) in network), '')
        rows.append(('D', [address, lease['mac'].upper(), lease.get('hostname', ''), server, 'bound'], None))
    return _layout('Flags: X - disabled, R - radius, D - dynamic, B - blocked',
                   [('ADDRESS', 17), ('MAC-ADDRESS', 18), ('HOST-NAME', 16), ('SERVER', 13), ('STATUS', 0)], rows)


def relays(console):
    """« /ip dhcp-relay print »: the relays (RouterOS adds them disabled) and the server each one forwards to."""
    rows = [('' if row.get('disabled', 'yes') == 'no' else 'X',
             [row.get('name', ''), row.get('interface', ''), row.get('dhcp-server', ''), row.get('local-address', '0.0.0.0')],
             row.get('comment')) for row in store.rows(console.node(), '/ip dhcp-relay')]
    return _layout('Flags: X - disabled, I - invalid', [('NAME', 13), ('INTERFACE', 13), ('DHCP-SERVER', 16), ('LOCAL-ADDRESS', 0)],
                   rows)


# ---- NAT, the filter, tracked connections ----

NAT_KEYS = ('chain', 'action', 'to-addresses', 'to-ports', 'protocol', 'src-address', 'dst-address', 'in-interface',
            'out-interface', 'dst-port')


def _rules(entries):
    """Firewall rules as RouterOS prints them: one entry per rule, its « key=value » wrapped, an empty line between."""
    lines = ['Flags: X - disabled, I - invalid, D - dynamic']
    for index, (disabled, pairs, comment) in enumerate(entries):
        start = f'{index:>2} {"X" if disabled else "":<2} '
        if comment:
            lines.append(f'{start};;; {comment}')
            start = ' ' * len(start)
        lines += _wrapped(start, pairs + ['log=no', 'log-prefix=""'])
        lines.append('')
    return '\n'.join(lines).rstrip('\n')


def nat(console):
    """« /ip firewall nat print »: the rules in their order (the order they match in)."""
    found = store.rows(console.node(), '/ip firewall nat')
    return _rules([(row.get('disabled') == 'yes', _pairs({**row, 'action': row.get('action', 'accept')}, NAT_KEYS),
                    row.get('comment')) for row in found])


def filters(console):
    """« /ip firewall filter print »: a firewall's forward rules, as the guest runs them."""
    node = console.node()
    entries = []
    for rule in (node.get('firewall') or {}).get('rules', []) if node['role'] == 'firewall' else []:
        row = {'chain': 'forward', 'action': rule['action']}
        for field, key in (('protocol', 'protocol'), ('source', 'src-address'), ('destination', 'dst-address')):
            if rule.get(field) not in (None, 'any'):
                row[key] = str(rule[field])
        for field, key in (('in', 'in-interface'), ('out', 'out-interface')):
            if rule.get(field):
                row[key] = _label(node, rule[field])
        if rule.get('dport') is not None:
            row['dst-port'] = str(rule['dport'])
        entries.append((False, _pairs(row, NAT_KEYS), rule.get('name')))
    return _rules(entries)


TCP_STATES = {'SYN_SENT': 'syn-sent', 'SYN_RECV': 'syn-received', 'ESTABLISHED': 'established', 'FIN_WAIT': 'fin-wait',
              'CLOSE_WAIT': 'close-wait', 'LAST_ACK': 'last-ack', 'TIME_WAIT': 'time-wait', 'CLOSE': 'close'}


def connections(console):
    """« /ip firewall connection print »: the connections the guest kernel tracks, translated ones flagged s (srcnat)
    or d (dstnat); the source port, the time-out, the rates and the counters are left out (the lab does not read them)."""
    lines = ['Flags: E - expected, S - seen-reply, A - assured, C - confirmed, D - dying, F - fasttrack, s - srcnat, d - dstnat',
             f'{"#":>2} {"":<7} {"PROTOCOL":<9}{"SRC-ADDRESS":<22}{"DST-ADDRESS":<22}TCP-STATE']
    for index, s in enumerate(console.observe().get('sessions') or []):
        flags = ('S' if s.get('replied') else ' ') + ('A' if s.get('assured') else ' ') + 'C'
        nat_flags = ('s' if s.get('reply_destination') and s['reply_destination'] != s['source'] else ' ') + \
                    ('d' if s.get('reply_source') and s['reply_source'] != s['destination'] else ' ')
        destination = s['destination'] + (f':{s["port"]}' if s.get('port') else '')
        state = TCP_STATES.get(s.get('state', ''), '') if s['protocol'] == 'tcp' else ''
        lines.append(f'{index:>2} {flags + "  " + nat_flags:<7} {s["protocol"]:<9}{s["source"]:<22}{destination:<22}{state}'.rstrip())
    return '\n'.join(lines)


# ---- RIP ----

def rip_settings(console):
    """« /routing rip print »: what the router's RIP announces beyond the networks of its ports (nothing) and its timers,
    the guest's BIRD's (faster than RouterOS's 30 s, 3 min and 2 min, so that a lab converges quickly)."""
    values = [('distribute-default', 'never'), ('redistribute-static', 'no'), ('redistribute-connected', 'no'),
              ('redistribute-ospf', 'no'), ('redistribute-bgp', 'no'), ('update-timer', '5s'), ('timeout-timer', '30s'),
              ('garbage-timer', '20s')]
    width = max(len(key) for key, _ in values) + 2
    return '\n'.join(f'{key:>{width}}: {value}' for key, value in values)


def rip_networks(console):
    rows = [('', [row.get('network', '')], row.get('comment')) for row in store.rows(console.node(), '/routing rip network')]
    return _layout(None, [('NETWORK', 0)], rows)


def rip_interfaces(console):
    """« /routing rip interface print »: each entry and how RIP runs there (version 2 sent, both versions heard, no
    authentication); inactive when no port it names runs RIP."""
    from .rip import process
    node = console.node()
    running = {_label(node, p['port']) for p in (process(node) or {}).get('interfaces', [])}
    lines = ['Flags: I - inactive']
    for index, row in enumerate(store.rows(node, '/routing rip interface')):
        name = row.get('interface', '')
        active = bool(running) if name == 'all' else name in running
        pairs = [f'interface={name}', f'passive={row.get("passive", "no")}', 'receive=v1-2', 'send=v2', 'authentication=none']
        start = f'{index:>2} {"" if active else "I":<2} '
        if row.get('comment'):
            lines.append(f'{start};;; {row["comment"]}')
            start = ' ' * len(start)
        lines += _wrapped(start, pairs)
    return '\n'.join(lines)


def rip_routes(console):
    """« /routing rip route print »: the networks of the ports RIP runs on (C, metric 1), then the routes it learned
    (R), with the neighbour they came from; RouterOS counts a neighbour's network at 2."""
    from .rip import process
    from .vendor_show import _rip
    node = console.node()
    rows = []
    for entry in (process(node) or {}).get('interfaces', []):
        address = node['interfaces'].get(entry['port'])
        if address and entry['port'] not in set(node.get('shutdown') or []):
            rows.append(('C', [str(ipaddress.IPv4Interface(address).network), '', 1, '']))
    for route in _rip(console.observe()) if process(node) else []:
        metric = route['metric'] + 1 if route.get('metric') is not None else ''
        rows.append(('R', [route['network'], route['gateway'], metric, route['gateway']]))
    rows.sort(key=lambda row: ipaddress.IPv4Network(row[1][0]))
    return _layout('Flags: C - connect, S - static, R - rip, O - ospf, B - bgp',
                   [('DST-ADDRESS', 19), ('GATEWAY', 16), ('METRIC', -6), ('FROM', 0)], [(f, v, None) for f, v in rows])


# ---- OSPF ----

def ospf_instance(console):
    """« /routing ospf instance print »: the default instance, its router ID, and nothing redistributed (the lab's OSPF
    announces the networks of its ports)."""
    node = console.node()
    policy = node.get('ospf')
    kept = store.rows(node, '/routing ospf instance')
    router_id = policy['router_id'] if policy else kept[0]['router-id'] if kept else '0.0.0.0'
    pairs = ['name="default"', f'router-id={router_id}', 'distribute-default=never', 'redistribute-connected=no',
             'redistribute-static=no', 'redistribute-rip=no', 'redistribute-bgp=no', 'redistribute-other-ospf=no']
    return '\n'.join(['Flags: X - disabled, * - default'] + _wrapped(' 0  * ', pairs))


def ospf_networks(console):
    policy = console.node().get('ospf') or {}
    rows = [('', [network, 'backbone'], None) for network in policy.get('networks', [])]
    return _layout('Flags: X - disabled, I - invalid', [('NETWORK', 19), ('AREA', 0)], rows)


def ospf_interfaces(console):
    """« /routing ospf interface print »: each port OSPF runs on, as the lab runs it (no authentication); inactive
    while the port is shut."""
    from .vendor_config import _ospf_enabled
    node = console.node()
    down = set(node.get('shutdown') or [])
    rows = []
    for port, settings in sorted(_ospf_enabled(node).items(), key=lambda item: _label(node, item[0])):
        flags = ('I' if port in down else '') + ('P' if settings.get('passive') else '')
        rows.append((flags, [_label(node, port), settings.get('cost', 10), settings.get('priority', 1),
                             settings.get('network_type', 'point-to-point'), 'none'], None))
    return _layout('Flags: X - disabled, I - inactive, D - dynamic, P - passive',
                   [('INTERFACE', 15), ('COST', -4), ('PRIORITY', -8), ('NETWORK-TYPE', 16), ('AUTHENTICATION', 0)], rows)


OSPF_STATES = {'full': 'Full', '2-way': '2-Way', 'init': 'Init', 'exstart': 'ExStart', 'exchange': 'Exchange',
               'loading': 'Loading', 'down': 'Down', 'attempt': 'Attempt'}


def ospf_neighbors(console):
    """« /routing ospf neighbor print »: the adjacencies the guest's BIRD reports (the DR addresses and the counters
    are left out: the lab does not read them)."""
    node = console.node()
    if not node.get('ospf'):
        return ''
    lines = []
    for index, row in enumerate((console.observe().get('ospf') or {}).get('neighbors', [])):
        state = OSPF_STATES.get(row['state'].lower(), row['state'])
        lines += _wrapped(f'{index:>2} ', ['instance=default', f'router-id={row["router_id"]}', f'address={row["address"]}',
                                           f'interface={_label(node, row["port"])}', f'priority={row["priority"]}',
                                           f'state="{state}"'])
    return '\n'.join(lines)


# ---- users and services ----

def users(console):
    """« /user print »: who may log in (the last login's time is left out: the lab does not keep it)."""
    rows = [('X' if row.get('disabled') == 'yes' else '', [row.get('name', ''), row.get('group', ''), row.get('address', '')],
             row.get('comment')) for row in store.rows(console.node(), '/user')]
    return _layout('Flags: X - disabled', [('NAME', 21), ('GROUP', 12), ('ADDRESS', 0)], rows)


def services(console):
    """« /ip service print »: RouterOS's services, their port and the addresses they answer (www-ssl is invalid
    without a certificate, and the lab has none)."""
    rows = []
    for name, settings in store.services(console.node()).items():
        flags = ('X' if settings['disabled'] else '') + ('I' if name == 'www-ssl' else '')
        certificate = 'none' if name in ('www-ssl', 'api-ssl') else ''
        rows.append((flags, [name, settings['port'], settings['address'], certificate], None))
    return _layout('Flags: X - disabled, I - invalid', [('NAME', 12), ('PORT', -5), ('ADDRESS', 19), ('CERTIFICATE', 0)], rows)


PRINTS = [
    (r'/ip pool print', pools),
    (r'/ip pool used print', pools_used),
    (r'/ip dhcp-server print', servers),
    (r'/ip dhcp-server network print', networks),
    (r'/ip dhcp-server lease print', leases),
    (r'/ip dhcp-relay print', relays),
    (r'/ip firewall nat print', nat),
    (r'/ip firewall filter print', filters),
    (r'/ip firewall connection print', connections),
    (r'/routing rip print', rip_settings),
    (r'/routing rip network print', rip_networks),
    (r'/routing rip interface print', rip_interfaces),
    (r'/routing rip route print', rip_routes),
    (r'/routing ospf instance print', ospf_instance),
    (r'/routing ospf network print', ospf_networks),
    (r'/routing ospf interface print', ospf_interfaces),
    (r'/routing ospf neighbor print', ospf_neighbors),
    (r'/user print', users),
    (r'/ip service print', services),
]
