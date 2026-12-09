"""MikroTik RouterOS menus the lab keeps as typed, and what they drive in the router's micro-VM.

An entry of these menus is one line of node['cli_config'], in a block headed by the menu's path (« /ip pool »), written as
RouterOS's « /export » writes it: « add », then its properties in alphabetical order, RouterOS's defaults left out. The
services keep « set NAME … » lines. They act for real:
- /ip pool, /ip dhcp-server, /ip dhcp-server network and /ip dhcp-server lease: the pools the router serves (dhcp_server,
  dhcp_extra). A server serves once enabled (RouterOS adds it disabled: « disabled=no »), on its interface, from its
  pool's first range, with the mask, gateway and DNS servers of the network entry that holds the range (the port's own
  network), its lease time (10 minutes unless « lease-time ») and its static leases; « relay=A » serves a LAN behind a
  DHCP relay. The lab's server hands out 256 addresses of the range at most, the lowest free one first;
- /ip dhcp-relay: the router's DHCP relay (ios_relay), once enabled;
- /ip firewall nat: masquerade, src-nat and dst-nat, compiled into the entries the guest's iptables runs (ios_nat). A rule
  without in- or out-interface matches on every port. RouterOS answers ARP only for its own addresses: an address used by
  src-nat or dst-nat is reached once it is on a port (« /ip address »), as on RouterOS;
- /routing rip network and interface: the RIP process (rip): version 2 on the ports inside a network entry, which it
  announces, passive where an interface entry says so;
- /user and /ip service: who logs in by Telnet and SSH, and on which services (remote_login): admin with an empty
  password until it is changed, as a new RouterOS.
"""
import ipaddress
import re
import shlex

from . import ios_store

# The properties each menu takes, with RouterOS's default (left out of the kept line; None: no default).
PROPERTIES = {
    '/ip pool': {'name': None, 'ranges': None, 'comment': None},
    '/ip dhcp-server': {'name': None, 'interface': None, 'address-pool': 'static-only', 'lease-time': '10m', 'relay': '0.0.0.0',
                        'disabled': 'yes', 'comment': None},
    '/ip dhcp-server network': {'address': None, 'gateway': None, 'dns-server': None, 'comment': None},
    '/ip dhcp-server lease': {'address': None, 'mac-address': None, 'server': 'all', 'disabled': 'no', 'comment': None},
    '/ip dhcp-relay': {'name': None, 'interface': None, 'dhcp-server': None, 'local-address': '0.0.0.0', 'disabled': 'yes',
                       'comment': None},
    '/ip firewall nat': {'chain': None, 'action': 'accept', 'protocol': None, 'src-address': None, 'dst-address': None,
                         'dst-port': None, 'in-interface': None, 'out-interface': None, 'to-addresses': None, 'to-ports': None,
                         'disabled': 'no', 'comment': None},
    '/routing rip network': {'network': None, 'comment': None},
    '/routing rip interface': {'interface': None, 'passive': 'no', 'comment': None},
    '/user': {'name': None, 'group': None, 'password': None, 'address': None, 'disabled': 'no', 'comment': None},
}
NAMES = {'/ip pool': 'pool', '/ip dhcp-server': 'dhcp', '/ip dhcp-relay': 'relay'}  # the name RouterOS gives (pool1, dhcp1…)
# The services of « /ip service », their port, and whether a new RouterOS 6 has them disabled.
SERVICES = {'telnet': (23, False), 'ftp': (21, False), 'www': (80, False), 'ssh': (22, False), 'www-ssl': (443, True),
            'api': (8728, False), 'winbox': (8291, False), 'api-ssl': (8729, False)}
DEFAULT_USERS = [{'group': 'full', 'name': 'admin'}]
# The order « /export » prints the menus in.
ORDER = ('/interface vrrp', '/ip pool', '/ip dhcp-server', '/routing ospf instance', '/ip address', '/ip dhcp-relay',
         '/ip dhcp-server lease', '/ip dhcp-server network', '/ip dns', '/ip firewall filter', '/ip firewall nat', '/ip route',
         '/ip service', '/routing ospf interface', '/routing ospf network', '/routing rip interface', '/routing rip network',
         '/system identity')
LEASE_LIMITS = (60, 604800)  # the micro-VM's DHCP server: a minute to a week
POOL_LIMIT = 256


# ---- the kept lines ----

def quoted(value):
    """VALUE as /export writes it: bare, or between double quotes when it holds a space or a sign RouterOS reads."""
    if value and re.fullmatch(r'[\w.:/,@+*-]+', value):
        return value
    return '"' + value.replace('\\', '\\\\').replace('"', '\\"') + '"'


def line_of(row, verb='add', item=''):
    """« add k=v … » (« set ITEM k=v … ») with the properties in alphabetical order."""
    return ' '.join([verb] + ([item] if item else []) + [f'{key}={quoted(value)}' for key, value in sorted(row.items())])


def parsed(line):
    """(verb, item, {key: value}) of a kept line."""
    words = shlex.split(line)
    item = words[1] if len(words) > 1 and '=' not in words[1] else ''
    pairs = words[2 if item else 1:]
    return words[0], item, {key: value for key, _, value in (word.partition('=') for word in pairs)}


def _block(node, menu):
    if not node.get('cli_config'):
        return None
    return next((b for b in ios_store.config(node)['blocks'] if b['header'] == menu), None)


def rows(node, menu):
    """MENU's kept entries, in order: [{key: value}] (users: the default admin when none was changed)."""
    block = _block(node, menu)
    if block is None:
        return [dict(row) for row in DEFAULT_USERS] if menu == '/user' else []
    return [parsed(line)[2] for line in block['lines']]


def keep(node, menu, found, verb='add'):
    """Keep FOUND as MENU's entries (« add » lines; for the services, {name: settings} as « set » lines); the block goes
    when there is nothing beyond RouterOS's defaults."""
    if verb == 'set':
        lines = [line_of(settings, 'set', name) for name, settings in found.items() if settings]
    else:
        lines = [] if menu == '/user' and found == DEFAULT_USERS else [line_of(row) for row in found]
    current = ios_store.config(node)
    current['blocks'] = [b for b in current['blocks'] if b['header'] != menu]
    if lines:
        current['blocks'].append({'header': menu, 'lines': lines})
    place = {menu: index for index, menu in enumerate(ORDER)}
    current['blocks'].sort(key=lambda b: place.get(b['header'], len(ORDER)))
    node['cli_config'] = current


def services(node):
    """{name: {'port', 'disabled', 'address'}} as « /ip service » holds them."""
    found = {name: {'port': port, 'disabled': off, 'address': ''} for name, (port, off) in SERVICES.items()}
    block = _block(node, '/ip service')
    for line in block['lines'] if block else []:
        _, name, settings = parsed(line)
        if name in found:
            found[name].update({key: value == 'yes' if key == 'disabled' else int(value) if key == 'port' else value
                                for key, value in settings.items()})
    return found


def service_lines(found):
    """{name: {key: value}}: what differs from a new RouterOS, as « set NAME … » keeps it."""
    changed = {}
    for name, settings in found.items():
        port, off = SERVICES[name]
        values = {}
        if settings['disabled'] != off:
            values['disabled'] = 'yes' if settings['disabled'] else 'no'
        if settings['port'] != port:
            values['port'] = str(settings['port'])
        if settings['address']:
            values['address'] = settings['address']
        changed[name] = values
    return changed


# ---- times ----

UNITS = (('w', 604800), ('d', 86400), ('h', 3600), ('m', 60), ('s', 1))


def seconds(text):
    """A RouterOS time (« 10m », « 1h30m », « 1d », « 00:10:00 », « 1d02:00:00 », « 600 ») in seconds."""
    text = text.strip().lower()
    if text.isdigit():
        return int(text)
    clock = re.fullmatch(r'(?:(\d+)w)?(?:(\d+)d)?(\d+):(\d\d):(\d\d)', text)
    if clock:
        weeks, days, hours, minutes, secs = (int(value or 0) for value in clock.groups())
        return weeks * 604800 + days * 86400 + hours * 3600 + minutes * 60 + secs
    match = re.fullmatch(r'(?:(\d+)w)?(?:(\d+)d)?(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?', text)
    if not text or not match:
        raise ValueError('invalid value for argument lease-time')
    return sum(int(value or 0) * size for value, (_, size) in zip(match.groups(), UNITS))


def time_text(total):
    """Seconds as RouterOS writes a time: 10m, 1h30m, 1d, 1w2d."""
    parts = []
    for unit, size in UNITS:
        if total >= size:
            parts.append(f'{total // size}{unit}')
            total %= size
    return ''.join(parts) or '0s'


# ---- DHCP ----

def ranges(text):
    """[(first, last)] of a pool's ranges: « A-B », « A » or « A.B.C.D/N » (its hosts), comma separated."""
    found = []
    for part in text.split(','):
        part = part.strip()
        if '/' in part:
            network = ipaddress.IPv4Network(part, strict=False)
            inner = network.prefixlen < 31
            found.append((network.network_address + inner, network.broadcast_address - inner))
            continue
        first, _, last = part.partition('-')
        first = ipaddress.IPv4Address(first)
        last = ipaddress.IPv4Address(last) if last else first
        if last < first:
            raise ValueError('invalid value for argument ranges')
        found.append((first, last))
    return found


def _run(first, last, network, skip):
    """The first run of addresses from FIRST to LAST that are hosts of NETWORK and not in SKIP (POOL_LIMIT at most)."""
    hosts = (network.network_address + 1, network.broadcast_address - 1)
    start = end = None
    for value in range(max(int(first), int(hosts[0])), min(int(last), int(hosts[1])) + 1):
        address = ipaddress.IPv4Address(value)
        if address in skip:
            if start is not None:
                break
            continue
        if start is None:
            start = address
        end = address
        if int(end) - int(start) + 1 == POOL_LIMIT:
            break
    return (start, end) if start is not None else None


def interface_port(node, name):
    """The lab port an « interface=ether2 » names, or None."""
    from .vendor_config import _port
    try:
        return _port(node, name or '')
    except ValueError:
        return None


def served(node):
    """The pools the kept DHCP menus serve (dhcp_server entries): see the module's notes."""
    from .lan import addresses
    from .port_security import mac_address
    if node.get('role') != 'router':
        return []
    held = {p: ipaddress.IPv4Interface(a) for p, a in addresses(node).items() if a}
    down = set(node.get('shutdown') or [])
    pools = {row.get('name'): row for row in rows(node, '/ip pool')}
    networks = [(ipaddress.IPv4Network(row['address'], strict=False), row) for row in rows(node, '/ip dhcp-server network')]
    leases = [row for row in rows(node, '/ip dhcp-server lease') if row.get('disabled') != 'yes']
    found = []
    for server in rows(node, '/ip dhcp-server'):
        port = interface_port(node, server.get('interface'))
        pool = pools.get(server.get('address-pool'))
        if server.get('disabled', 'yes') != 'no' or pool is None or port not in held or port in down:
            continue
        first, last = ranges(pool['ranges'])[0]
        network, entry = next(((n, row) for n, row in networks if first in n), (None, None))
        relayed = server.get('relay', '0.0.0.0') != '0.0.0.0'
        if network is None or network.prefixlen > 30 or (not relayed and network != held[port].network):
            continue
        gateway = entry.get('gateway', '')
        skip = ({held[port].ip} if not relayed else set()) | ({ipaddress.IPv4Address(gateway)} if gateway else set())
        run = _run(first, last, network, skip)
        if run is None:
            continue
        pool_entry = {'interface': port, 'start': str(run[0]), 'end': str(run[1]), 'router': gateway,
                      'dns': [d for d in entry.get('dns-server', '').split(',') if d], 'lease_seconds':
                      seconds(server.get('lease-time', '10m'))}
        if relayed:
            pool_entry['network'] = str(network)
        if server.get('name', 'LAN') != 'LAN':
            pool_entry['name'] = server['name']
        reservations = sorted(({'mac': mac_address(row['mac-address']), 'address': row['address']} for row in leases
                               if row.get('server', 'all') in ('all', server.get('name'))
                               and ipaddress.IPv4Address(row['address']) in network), key=lambda r: r['mac'])
        if reservations:
            pool_entry['reservations'] = reservations
        found.append(pool_entry)
    return found


def synthesized(node):
    """{menu: rows} of the DHCP menus that serve the node's pools as they are (made in the GUI)."""
    from .dhcp import pool_network, pools, with_pool
    from .lan import addresses
    from .native_models import port_names
    held, shown = addresses(node), port_names(node)
    found = {menu: [] for menu in ('/ip pool', '/ip dhcp-server', '/ip dhcp-server network', '/ip dhcp-server lease')}
    for pool in pools(node):
        if not held.get(pool['interface']):
            continue
        name = pool.get('name', 'LAN')
        network = pool_network(with_pool(node, pool))
        found['/ip pool'].append({'name': name, 'ranges': f'{pool["start"]}-{pool["end"]}'})
        server = {'address-pool': name, 'disabled': 'no', 'interface': shown.get(pool['interface'], pool['interface']),
                  'name': name}
        if int(pool.get('lease_seconds', 86400)) != 600:
            server['lease-time'] = time_text(int(pool.get('lease_seconds', 86400)))
        if 'network' in pool:
            server['relay'] = pool.get('router') or str(network.network_address + 1)
        found['/ip dhcp-server'].append(server)
        entry = {'address': str(network)}
        if pool.get('router'):
            entry['gateway'] = pool['router']
        if pool.get('dns'):
            entry['dns-server'] = ','.join(pool['dns'])
        found['/ip dhcp-server network'].append(entry)
        for reservation in pool.get('reservations') or []:
            found['/ip dhcp-server lease'].append({'address': reservation['address'], 'mac-address': reservation['mac'].upper(),
                                                   'server': name})
    return found


def kept_dhcp(node):
    """{menu: rows} of the DHCP menus as kept."""
    return {menu: rows(node, menu) for menu in ('/ip pool', '/ip dhcp-server', '/ip dhcp-server network', '/ip dhcp-server lease')}


def comparable(servers):
    """Pools as the lab compares them (no reservations is the same as an empty list of them)."""
    return [{key: value for key, value in server.items() if value or key != 'reservations'} for server in servers]


def dhcp_view(node):
    """{menu: rows} of the DHCP menus RouterOS holds: as kept, or the lines that serve the pools as they are when the GUI
    changed them since."""
    from .dhcp import pools
    kept = kept_dhcp(node)
    if comparable(served(node)) != comparable(pools(node)):
        return synthesized(node)
    return kept


# ---- relay, NAT, RIP, logins ----

def relays(node):
    """{port: server address} of the enabled « /ip dhcp-relay » entries on numbered, unshut ports."""
    down, found = set(node.get('shutdown') or []), {}
    for row in rows(node, '/ip dhcp-relay'):
        port = interface_port(node, row.get('interface'))
        if row.get('disabled', 'yes') == 'no' and port and port not in down and node['interfaces'].get(port):
            found[port] = row['dhcp-server'].split(',')[0]
    return found


PROTOCOL_NAMES = {'6': 'tcp', '17': 'udp', '1': 'icmp'}


def nat_entries(node):
    """The guest's NAT entries for the enabled « /ip firewall nat » rules, in order; one per port a rule matches on."""
    numbered = [port for port, address in node['interfaces'].items() if address]
    found = []
    for index, row in enumerate(rows(node, '/ip firewall nat')):
        if row.get('disabled') == 'yes' or row.get('action') not in ('masquerade', 'src-nat', 'dst-nat'):
            continue
        inbound = row['chain'] == 'dstnat'
        side = 'in-interface' if inbound else 'out-interface'
        ports = [interface_port(node, row[side])] if side in row else numbered
        entry = {'type': {'masquerade': 'masquerade', 'src-nat': 'snat', 'dst-nat': 'dnat'}[row['action']],
                 'protocol': PROTOCOL_NAMES.get(row.get('protocol', ''), row.get('protocol', 'any'))}
        for key, field in (('src-address', 'source'), ('dst-address', 'destination')):
            if key in row:
                entry[field] = str(ipaddress.IPv4Network(row[key], strict=False))
        if 'dst-port' in row:
            entry['dport'] = int(row['dst-port'])
        if 'to-addresses' in row:
            entry['to'] = row['to-addresses']
        if 'to-ports' in row:
            entry['to_port'] = int(row['to-ports'])
        for port in ports:
            if port is not None:
                found.append(dict(entry, name=f'ros-nat-{index}-{port}', **{'in' if inbound else 'out': port}))
    return found


def rip_process(node):
    """{'router_id', 'version', 'interfaces'} for rip.process: version 2 on the ports inside a « /routing rip network »
    entry, passive where « /routing rip interface » says so (« interface=all »: every port); None when none."""
    networks = [ipaddress.IPv4Network(row['network'], strict=False) for row in rows(node, '/routing rip network')]
    if not networks:
        return None
    passive = set()
    for row in rows(node, '/routing rip interface'):
        if row.get('passive') == 'yes':
            passive |= set(node['interfaces']) if row.get('interface') == 'all' else {interface_port(node, row.get('interface'))}
    ports = [{'port': port, 'passive': port in passive} for port, address in node['interfaces'].items()
             if address and any(ipaddress.IPv4Interface(address).ip in network for network in networks)]
    if not ports:
        return None
    addresses = [ipaddress.IPv4Interface(a).ip for a in node['interfaces'].values() if a]
    return {'router_id': str(max(addresses)), 'version': 2, 'interfaces': ports}


def user_ok(node, user, typed, kind):
    """Whether USER logs in with password TYPED (its group may log in by KIND's service; a disabled user may not)."""
    row = next((r for r in rows(node, '/user') if r.get('name') == user), None)
    return row is not None and row.get('disabled') != 'yes' and row.get('password', '') == typed


def service_open(node, kind, source):
    """Whether the KIND service (telnet, ssh) answers a connection from SOURCE: enabled, on its usual port, and SOURCE in
    its « address » list when it has one."""
    settings = services(node)[kind]
    if settings['disabled'] or settings['port'] != SERVICES[kind][0]:
        return False
    if not settings['address'] or source is None:
        return True
    return any(ipaddress.IPv4Address(source) in ipaddress.IPv4Network(network, strict=False)
               for network in settings['address'].split(','))
