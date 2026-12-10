"""Huawei VRP (NetEngine AR routers, S switches): « display current-configuration » printed from the lab draft, and the
commands typed in VRP's views read back into it (vendor_config.render and vendor_config.apply pick them by the brand).

Each VRP command drives the mechanism its IOS counterpart drives, so it acts for real in the micro-VMs:
- addresses, static routes, OSPF, BGP, VLANs and switch ports: the lab's structured settings, read by IOS's code;
- ACLs (« acl [number] N », « acl name NAME », « rule … », « traffic-filter inbound acl N|name NAME »): the router's
  access lists (acl), with VRP's rule numbers and VRP's default: a packet that no rule matches is permitted (IOS denies
  it);
- NAT (« nat outbound ACL [address-group N [no-pat]] », « nat static global G inside L », « nat address-group N A B »):
  kept as typed, compiled by ios_nat into the guest's iptables entries;
- DHCP (« dhcp enable », « ip pool NAME », « dhcp select global|interface|relay », « dhcp server … », « dhcp relay
  server-ip »): kept as typed; the pools an interface selects are the ones served (dhcp_server, dhcp_extra), the relay
  is ios_relay's;
- VRRP (« vrrp vrid N … »): the vrrp module's groups, kept as its IOS lines and printed back in VRP's words;
- RIP (« rip [1] » and its view): kept as typed, run by the guest's BIRD (rip);
- S switches: STP (priority, root, port cost and priority, edged ports with BPDU protection; VRP's 802.1t costs), Eth-Trunk
  in LACP mode, port security, and Vlanif interfaces the S5700 routes between (svi), with its « ip route-static ».

What VRP shows that the lab does not hold (rule match counts, a cipher's own text…) is left out, never made up.
"""
import ipaddress
import re

from . import ios_store
from .native_models import port_names
from .vendor_config import _ospf_area, _ospf_enabled, _port, _wildcard, routes, vrp_name
from .vendor_ios import IOS, _set_pools, _vlan_list

IP = r'\d+\.\d+\.\d+\.\d+'
STEP = 5  # VRP numbers ACL rules 5, 10, 15… when no number is typed
BASIC, ADVANCED = range(2000, 3000), range(3000, 4000)
PORT_NAMES = {'tcp': {20: 'ftp-data', 21: 'ftp', 23: 'telnet', 25: 'smtp', 53: 'domain', 80: 'www', 110: 'pop3', 179: 'bgp'},
              'udp': {53: 'dns', 67: 'bootps', 68: 'bootpc', 69: 'tftp', 123: 'ntp', 161: 'snmp', 162: 'snmptrap', 514: 'syslog',
                      520: 'rip'}}
PROTOCOLS = {'ip': 'ip', '0': 'ip', 'icmp': 'icmp', '1': 'icmp', 'tcp': 'tcp', '6': 'tcp', 'udp': 'udp', '17': 'udp'}
MAX_DNS = 3  # a lab pool hands out three DNS servers at most (VRP takes eight)
LEASE_MAX = 604800  # a micro-VM's udhcpd lease: a week at most
STP_ROOT = {'primary': 0, 'secondary': 4096}  # what VRP's « stp root » sets the bridge priority to


# ---- the VRP lines kept as typed (in node['cli_config'], ios_store's structure) ----

# The order display current-configuration prints them in, which is also the order they are kept in (so that reading the
# printed configuration back changes nothing): a line takes the place of the first prefix it starts with.
GLOBAL_ORDER = ('stp mode ', 'stp instance 0 root ', 'stp bpdu-protection', 'dhcp enable', 'undo telnet server enable',
                'stelnet server enable', 'nat address-group ', 'ip route ')
PORT_ORDER = ('description ', 'vrrp ', 'no vrrp ', 'nat static ', 'nat outbound ', 'stp ', 'port-security enable',
              'port-security max-mac-num ', 'port-security protect-action ', 'port-security mac-address sticky',
              'dhcp select ', 'dhcp server excluded-ip-address ', 'dhcp server static-bind ', 'dhcp server lease ',
              'dhcp server dns-list ', 'dhcp relay server-ip ')
POOL_ORDER = ('gateway-list ', 'network ', 'excluded-ip-address ', 'static-bind ', 'lease ', 'dns-list ')
RIP_ORDER = ('undo summary', 'version ', 'network ', 'silent-interface ', 'default-route ')
BLOCK_ORDER = ('vlan ', 'ip pool ', 'aaa', 'rip ', 'user-interface ')


def ordered(lines, order, text=lambda line: line):
    """LINES in ORDER's places (a line without one last), each place keeping the order they came in (TEXT: what a line
    says, for blocks)."""
    def place(line):
        low = text(line).lower()
        return next((index for index, prefix in enumerate(order) if low.startswith(prefix)), len(order))
    return sorted(lines, key=place)


def kept(node, port=None, block=None):
    """The VRP lines kept globally, on PORT, or under the block headed BLOCK (None when there is no such block)."""
    current = ios_store.config(node)
    if port is not None:
        return list(current['interfaces'].get(port, []))
    if block is not None:
        found = next((b for b in current['blocks'] if b['header'] == block), None)
        return list(found['lines']) if found else None
    return list(current['global'])


def keep(node, line, same, port=None, block=None):
    """Keep LINE (globally, on PORT, or under BLOCK, which is created) in place of the lines SAME(line) is true for; LINE
    None only removes those."""
    current = ios_store.config(node)
    if port is not None:
        target = current['interfaces'].setdefault(port, [])
    elif block is not None:
        found = next((b for b in current['blocks'] if b['header'] == block), None)
        if found is None:
            found = {'header': block, 'lines': []}
            current['blocks'].append(found)
        target = found['lines']
    else:
        target = current['global']
    target[:] = [line_ for line_ in target if not same(line_)] + ([line] if line else [])
    node['cli_config'] = current


def blocks(node, pattern):
    """The kept blocks whose header matches PATTERN: [(header, lines)]."""
    return [(b['header'], list(b['lines'])) for b in ios_store.config(node)['blocks'] if re.fullmatch(pattern, b['header'])]


def drop_block(node, header):
    ios_store.drop_block(node, header)


def _starts(*prefixes):
    return lambda line: line.lower().startswith(prefixes)


def mac_of(text):
    """A MAC address typed the VRP way (5489-98aa-0001) or another, as VRP writes it."""
    digits = re.sub(r'[^0-9a-f]', '', text.lower())
    if len(digits) != 12:
        raise ValueError('Error: Wrong parameter found at \'^\' position.')
    return '-'.join(digits[i:i + 4] for i in range(0, 12, 4))


# ---- ACLs ----

def acl_kind(name):
    """'basic' (2000-2999), 'adv' (3000-3999, and a named list), None for another number."""
    if not str(name).isdigit():
        return 'adv'
    return 'basic' if int(name) in BASIC else 'adv' if int(name) in ADVANCED else None


def acl_numbers(node):
    """{list name: the number VRP gives it}: a numbered list its own, a named one (an advanced list) the highest free
    number of 3000-3999, in name order, as VRP numbers « acl name NAME advance »."""
    lists = node.get('acls') or {}
    numbers = {name: int(name) for name in lists if str(name).isdigit()}
    free = (number for number in reversed(ADVANCED) if number not in numbers.values())
    numbers.update({name: next(free) for name in sorted(lists) if not str(name).isdigit()})
    return numbers


def acl_header(node, name):
    """« acl number 3000 » or « acl name WEB 3999 », as display current-configuration heads the list."""
    return f'acl number {name}' if str(name).isdigit() else f'acl name {name} {acl_numbers(node)[name]}'


def acl_reference(name):
    """How a port names its list: « acl 3000 », « acl name WEB »."""
    return f'acl {name}' if str(name).isdigit() else f'acl name {name}'


def acl_rules(node, name):
    """[(rule number, entry)] of list NAME, in VRP's order (the rule numbers)."""
    entries = (node.get('acls') or {}).get(name, [])
    return sorted(((entry.get('id', STEP * (index + 1)), entry) for index, entry in enumerate(entries)), key=lambda pair: pair[0])


def _set_rules(node, name, numbered):
    """Store NUMBERED [(rule number, entry)] as list NAME, each number kept only where it is not the one its place gives."""
    entries = []
    for index, (number, entry) in enumerate(sorted(numbered, key=lambda pair: pair[0])):
        entry = {k: v for k, v in entry.items() if k != 'id'}
        if number != STEP * (index + 1):
            entry['id'] = number
        entries.append(entry)
    node.setdefault('acls', {})[name] = entries


def _wild(words, at):
    """(network, next index) for « any » or « A.B.C.D WILDCARD » (« 0 » is a host) at WORDS[AT]."""
    if at >= len(words):
        raise ValueError('Error: Incomplete command found at \'^\' position.')
    if words[at] == 'any':
        return '0.0.0.0/0', at + 1
    if at + 1 >= len(words):
        raise ValueError('Error: Incomplete command found at \'^\' position.')
    wildcard = '0.0.0.0' if words[at + 1] == '0' else words[at + 1]
    bits = int(ipaddress.IPv4Address(wildcard))
    if bits & (bits + 1):
        raise ValueError('Network LABS : masque générique contigu attendu (0.0.0.255, 0 pour une adresse).')
    return str(ipaddress.IPv4Network((int(ipaddress.IPv4Address(words[at])) & ~bits & 0xffffffff, 32 - bits.bit_length()))), at + 2


def _service(protocol, word):
    names = {name: number for number, name in PORT_NAMES.get(protocol, {}).items()}
    if word in names:
        return names[word]
    if word.isdigit() and 0 < int(word) < 65536:
        return int(word)
    raise ValueError('Error: Wrong parameter found at \'^\' position.')


def parse_rule(words, kind):
    """The entry of a « rule [N] permit|deny … » line's words after the number: VRP's basic rule takes a source, the
    advanced one a protocol, then source, destination and destination-port eq PORT in any order."""
    if not words or words[0] not in ('permit', 'deny'):
        raise ValueError('Error: Unrecognized command found at \'^\' position.')
    entry, at = {'action': words[0], 'protocol': 'ip', 'source': '0.0.0.0/0', 'destination': '0.0.0.0/0'}, 1
    if kind == 'adv':
        if len(words) < 2 or words[1] not in PROTOCOLS:
            raise ValueError('Network LABS : rule … ip | tcp | udp | icmp (le protocole après permit ou deny).')
        entry['protocol'], at = PROTOCOLS[words[1]], 2
    while at < len(words):
        key = words[at]
        if key == 'source' or (key == 'destination' and kind == 'adv'):
            entry[key], at = _wild(words, at + 1)
        elif key == 'destination-port' and kind == 'adv' and entry['protocol'] in ('tcp', 'udp'):
            if words[at + 1:at + 2] != ['eq'] or len(words) < at + 3:
                raise ValueError('Network LABS : destination-port eq PORT (un seul port).')
            entry['dport'], at = _service(entry['protocol'], words[at + 2]), at + 3
        elif key in ('source-port', 'icmp-type', 'time-range', 'logging', 'fragment', 'vpn-instance', 'tos', 'dscp', 'precedence'):
            raise ValueError(f'Network LABS : « {key} » n’est pas pris en charge dans une règle du lab '
                             '(source, destination, destination-port eq PORT).')
        else:
            raise ValueError('Error: Unrecognized command found at \'^\' position.')
    return entry


def rule_text(entry, kind):
    """A rule's words after its number, as VRP prints them (any source or destination left out, a host's wildcard 0)."""
    words = [entry['action']] + ([entry['protocol']] if kind == 'adv' else [])
    for field in ('source', 'destination') if kind == 'adv' else ('source',):
        network = ipaddress.IPv4Network(entry[field])
        if network.prefixlen:
            words += [field, str(network.network_address), '0' if network.prefixlen == 32 else str(network.hostmask)]
    if 'dport' in entry:
        words += ['destination-port', 'eq', PORT_NAMES.get(entry['protocol'], {}).get(entry['dport'], str(entry['dport']))]
    return ' '.join(words)


# ---- DHCP ----

def _lease(words):
    """Seconds of « day D [hour H [minute M]] »."""
    values = {'day': 0, 'hour': 0, 'minute': 0}
    for key, value in zip(words[::2], words[1::2]):
        if key not in values or not value.isdigit():
            raise ValueError('Error: Wrong parameter found at \'^\' position.')
        values[key] = int(value)
    if words[:1] == ['unlimited'] or len(words) % 2 or not words:
        raise ValueError('Network LABS : lease day D [hour H [minute M]] (un bail limité, une semaine au plus dans le lab).')
    if values['day'] > 999 or values['hour'] > 23 or values['minute'] > 59:
        raise ValueError('Error: Wrong parameter found at \'^\' position.')
    seconds = values['day'] * 86400 + values['hour'] * 3600 + values['minute'] * 60
    if not 60 <= seconds <= LEASE_MAX:
        raise ValueError('Network LABS : un bail d’une minute à une semaine dans le lab (udhcpd de la micro-VM).')
    return seconds


def lease_text(seconds):
    return f'lease day {seconds // 86400} hour {seconds % 86400 // 3600} minute {seconds % 3600 // 60}'


def _range_line(words):
    """« A [B] » of an excluded-ip-address line, checked ascending."""
    first = ipaddress.IPv4Address(words[0])
    last = ipaddress.IPv4Address(words[1]) if len(words) > 1 else first
    if last < first or len(words) > 2:
        raise ValueError('Error: The end address must be greater than or equal to the start address.')
    return f'{first}' + (f' {last}' if last != first else '')


def _ranges(lines, prefix):
    found = []
    for line in lines:
        if line.startswith(prefix):
            words = line[len(prefix):].split()
            first = ipaddress.IPv4Address(words[0])
            found.append((first, ipaddress.IPv4Address(words[1]) if len(words) > 1 else first))
    return found


def _value(lines, prefix):
    return next((line[len(prefix):] for line in lines if line.startswith(prefix)), None)


def dhcp_lines(node):
    """The node's VRP DHCP configuration as typed: (enabled, {pool name: lines}, {port: lines}). Nothing typed but a pool
    served (made in the GUI): the configuration VRP would hold for it."""
    enabled = 'dhcp enable' in kept(node)
    pools = {header[len('ip pool '):]: lines for header, lines in blocks(node, r'ip pool \S+')}
    ports = {port: [l for l in kept(node, port=port) if l.startswith('dhcp ')] for port in ios_store.config(node)['interfaces']}
    ports = {port: lines for port, lines in ports.items() if lines}
    if not (enabled or pools or ports):
        return synthesized(node)
    return enabled, pools, ports


def synthesized(node):
    """The VRP lines that serve the node's pools as they are: a global pool each, selected on its interface."""
    from .dhcp import pools as served
    from .lan import addresses
    held, found, ports = addresses(node), {}, {}
    for server in served(node):
        if not held.get(server['interface']):
            continue
        relayed = 'network' in server
        own = ipaddress.IPv4Interface(held[server['interface']])
        network = ipaddress.IPv4Network(server['network']) if relayed else own.network
        lines = [f'gateway-list {server["router"]}'] if server.get('router') else []
        lines.append(f'network {network.network_address} mask {network.netmask}')
        start, end = ipaddress.IPv4Address(server['start']), ipaddress.IPv4Address(server['end'])
        skip = ({own.ip} if not relayed else set()) | ({ipaddress.IPv4Address(server['router'])} if server.get('router') else set())
        for low, high in ((network.network_address + 1, start - 1), (end + 1, network.broadcast_address - 1)):
            while low <= high and low in skip:  # the gateway and the router's own address are never handed out anyway
                low += 1
            while low <= high and high in skip:
                high -= 1
            if low <= high:
                lines.append(f'excluded-ip-address {low}' + (f' {high}' if high != low else ''))
        if server.get('dns'):
            lines.append('dns-list ' + ' '.join(server['dns']))
        if int(server.get('lease_seconds', 86400)) != 86400:
            lines.append(lease_text(int(server['lease_seconds'])))
        for reservation in server.get('reservations') or []:
            lines.append(f'static-bind ip-address {reservation["address"]} mac-address {mac_of(reservation["mac"])}')
        found[server.get('name', 'LAN')] = lines
        ports.setdefault(server['interface'], ['dhcp select global'])
    return bool(found), found, ports


def _first_run(network, skip, excluded):
    """The first run of addresses of NETWORK no exclusion holds (256 at most): (start, end) or None."""
    start = end = None
    for host in network.hosts():
        free = host not in skip and not any(a <= host <= b for a, b in excluded)
        if start is None and free:
            start = end = host
        elif start is not None and free and int(host) == int(end) + 1 and int(end) - int(start) < 255:
            end = host
        elif start is not None:
            break
    return (start, end) if start is not None else None


def _reservations(lines, prefix):
    found = []
    for line in lines:
        match = re.fullmatch(prefix + rf'static-bind ip-address ({IP}) mac-address (\S+)', line)
        if match:
            found.append({'mac': ':'.join(re.findall('..', match[2].replace('-', ''))), 'address': match[1]})
    return found


def served(node, enabled, pools, ports):
    """The pools the configuration serves (dhcp_server entries): an interface pool on each « dhcp select interface »
    port, and each global pool whose interface (the port in its network, or the one relayed requests arrive by) has
    « dhcp select global »."""
    from .lan import addresses
    if not enabled or node.get('role') != 'router':
        return []
    held = {p: ipaddress.IPv4Interface(a) for p, a in addresses(node).items() if a}
    selects = {port: next((l.split()[-1] for l in lines if l.startswith('dhcp select ')), None) for port, lines in ports.items()}
    found = []
    for port in held:
        lines = ports.get(port, [])
        if selects.get(port) != 'interface':  # (a port shut down keeps its pool, as display ip pool shows)
            continue
        own = held[port]
        run = _first_run(own.network, {own.ip}, _ranges(lines, 'dhcp server excluded-ip-address '))
        if run is None:
            continue
        lease = _value(lines, 'dhcp server lease ')
        dns = _value(lines, 'dhcp server dns-list ')
        label = port_names(node).get(port, port)
        found.append({'interface': port, 'start': str(run[0]), 'end': str(run[1]), 'router': str(own.ip),
                      'dns': dns.split() if dns else [], 'name': re.sub(r'[^A-Za-z0-9_.-]', '.', label)[:32],
                      'lease_seconds': _lease(lease.split()) if lease else 86400,
                      'reservations': _reservations(lines, 'dhcp server ')})
    for name, lines in pools.items():
        value = _value(lines, 'network ')
        if value is None:
            continue
        address, _, mask = value.partition(' mask ')
        network = ipaddress.IPv4Network(f'{address}/{mask}')
        port = next((p for p, a in held.items() if a.ip in network), None)
        relayed = port is None
        if relayed:
            from .ios_relay import toward
            port = toward(node, network)
        if port is None or selects.get(port) != 'global':
            continue
        gateway = _value(lines, 'gateway-list ')
        skip = {ipaddress.IPv4Address(gateway)} if gateway else set()
        if not relayed:
            skip.add(held[port].ip)
        run = _first_run(network, skip, _ranges(lines, 'excluded-ip-address '))
        if run is None:
            continue
        lease = _value(lines, 'lease ')
        dns = _value(lines, 'dns-list ')
        server = {'interface': port, 'start': str(run[0]), 'end': str(run[1]), 'router': gateway or '',
                  'dns': dns.split() if dns else [], 'lease_seconds': _lease(lease.split()) if lease else 86400}
        if relayed:
            server['network'] = str(network)
        if name != 'LAN':
            server['name'] = name
        reservations = _reservations(lines, '')
        if reservations:
            server['reservations'] = reservations
        found.append(server)
    for server in found:
        if not server.get('reservations'):
            server.pop('reservations', None)
    return found


def dhcp_view(node):
    """The DHCP configuration VRP holds: (enabled, {pool: lines}, {port: lines}) as typed, or the lines that serve the
    pools as they are when the GUI changed them since."""
    enabled, pools, ports = dhcp_lines(node)
    from .dhcp import pools as current
    if _comparable(served(node, enabled, pools, ports)) != _comparable(current(node)):
        return synthesized(node)
    return enabled, pools, ports


def _comparable(servers):
    """Pools as the lab compares them (no reservations is the same as an empty list of them)."""
    return [{key: value for key, value in server.items() if value or key != 'reservations'} for server in servers]


def _canonical(enabled, pools, ports):
    return enabled, {name: sorted(lines) for name, lines in pools.items()}, {port: sorted(lines) for port, lines in ports.items()}


# ---- NAT ----

OUTBOUND = re.compile(r'nat outbound (\d+)(?: address-group (\d+)( no-pat)?)?')
STATIC = re.compile(rf'nat static global ({IP}) inside ({IP})')
GROUP = re.compile(rf'nat address-group (\d+) ({IP}) ({IP})')


def address_groups(node):
    """{index: (first, last)} of the « nat address-group » lines."""
    found = {}
    for line in kept(node):
        match = GROUP.fullmatch(line)
        if match:
            found[int(match[1])] = (ipaddress.IPv4Address(match[2]), ipaddress.IPv4Address(match[3]))
    return found


def nat_rules(node):
    """ios_nat.rules from the NAT lines of each port: (statics, sources, {port: addresses it holds})."""
    groups, statics, sources, held = address_groups(node), [], [], {}
    for port, lines in ios_store.config(node)['interfaces'].items():
        for line in lines:
            match = STATIC.fullmatch(line)
            if match:
                public, local = ipaddress.IPv4Address(match[1]), ipaddress.IPv4Address(match[2])
                statics.append((local, public, [port]))
                held.setdefault(port, []).append(public)
            match = OUTBOUND.fullmatch(line)
            if match and match[2] is None:
                sources.append((match[1], [port], None))  # Easy IP: the port's own address
            elif match and int(match[2]) in groups:
                first, last = groups[int(match[2])]
                sources.append((match[1], [port], str(first) if not match[3] or first == last else f'{first}-{last}'))
                held.setdefault(port, []).extend(ipaddress.IPv4Address(n) for n in range(int(first), int(last) + 1))
    return statics, sources, held


# ---- the configuration as VRP prints it ----

def _port_lines(node, port, shown):
    """An interface's lines after its address: VRRP, ACL, NAT, then DHCP, as VRP prints them."""
    lines = []
    from .vrrp import _parsed
    groups = {}
    for typed in kept(node, port=port):
        parsed = _parsed(typed)
        if parsed is not None:
            groups.setdefault(parsed[0], []).append(parsed)
    for group, entries in sorted(groups.items()):
        settings = {keyword: (values, negative) for _, keyword, values, negative in entries}
        prefix = f' vrrp vrid {group} '
        if 'ip' in settings:
            lines.append(prefix + 'virtual-ip ' + settings['ip'][0][0])
        if 'priority' in settings:
            lines.append(prefix + 'priority ' + settings['priority'][0][0])
        if 'preempt' in settings and settings['preempt'][1]:
            lines.append(prefix + 'preempt-mode disable')
        if 'timers' in settings:
            lines.append(prefix + 'timer advertise ' + settings['timers'][0][-1])
        if 'authentication' in settings:
            lines.append(prefix + 'authentication-mode simple plain ' + settings['authentication'][0][-1])
    name = (node.get('acl_ports') or {}).get(port)
    if name:
        lines.append(' traffic-filter inbound ' + acl_reference(name))
    typed = kept(node, port=port)
    lines += [' ' + l + ' netmask 255.255.255.255' for l in typed if STATIC.fullmatch(l)]
    lines += [' ' + l for l in typed if OUTBOUND.fullmatch(l)]
    if node['role'] == 'switch':
        lines += _stp_port_lines(node, port, typed)
        lines += [' ' + l for l in ordered(typed, PORT_ORDER) if l.startswith('port-security ')]
    return lines


def _stp_port_lines(node, port, typed):
    """A switch port's STP lines: its cost and priority where they are not VRP's defaults, its edge port setting."""
    lines = []
    settings = ((node.get('spanning_tree') or {}).get('ports') or {}).get(port)
    if settings and (node.get('spanning_tree') or {}).get('mode', 'off') != 'off':
        if settings.get('cost') not in (None, _default_cost(node, port)):
            lines.append(f' stp instance 0 cost {settings["cost"]}')
        if settings.get('priority', 128) != 128:
            lines.append(f' stp instance 0 port priority {settings["priority"]}')
    return lines + [' ' + l for l in typed if l == 'stp edged-port enable']


def _default_cost(node, port):
    """The cost VRP gives a bridge port: its speed's (802.1t), an Eth-Trunk's its members' speeds added up."""
    from .etherchannel import ios_cost as bundle_cost
    from .spanning_tree import ios_cost
    return bundle_cost(node, port) if port in (node.get('port_channels') or {}) else ios_cost(node, port)


def _dhcp_port_lines(ports, port):
    return [' ' + line for line in ordered(ports.get(port, []), PORT_ORDER)]


def _pool_lines(lines):
    return [' ' + line for line in ordered(lines, POOL_ORDER)]


def render(node):
    """As display current-configuration prints it: ports in full (GigabitEthernet0/0/1), the global settings indented."""
    shown = {port: vrp_name(label) for port, label in port_names(node).items()}
    lines = ['# Network LABS · sous-ensemble VRP', '# le nœud exécute Linux, pas Huawei VRP', '#',
             f' sysname {ios_store.hostname(node)}', '#']  # (the one typed, else the device's name)
    vlans = [vid for vid in node.get('vlans', []) if vid != 1]
    if vlans:
        lines += [' vlan batch ' + ' '.join(map(str, vlans)), '#']
    for vid, described in sorted(vlan_descriptions(node).items()):
        lines += [f'vlan {vid}', f' description {described}', '#']
    stp = stp_lines(node)
    if stp:
        lines += stp + ['#']
    enabled, pools, ports = dhcp_lines(node)
    if enabled:
        lines += [' dhcp enable', '#']
    numbers = acl_numbers(node)
    for name in sorted(node.get('acls') or {}, key=lambda n: numbers[n]):
        kind = acl_kind(name)
        if kind is None:
            continue  # (a list numbered as on IOS, which VRP has no place for)
        lines.append(acl_header(node, name))
        lines += [f' rule {number} {rule_text(entry, kind)}' for number, entry in acl_rules(node, name)]
        lines.append('#')
    for name, pool in pools.items():
        lines += [f'ip pool {name}'] + _pool_lines(pool) + ['#']
    for header, typed in blocks(node, r'aaa'):
        lines += [header] + [' ' + l for l in typed] + ['#']
    servers = [' ' + line for line in kept(node) if line in ('undo telnet server enable', 'stelnet server enable')]
    if servers:
        lines += servers + ['#']
    groups = address_groups(node)
    if groups:
        lines += [f' nat address-group {index} {first} {last}' for index, (first, last) in sorted(groups.items())] + ['#']
    for svi, policy in sorted((node.get('svis') or {}).items(), key=lambda item: item[1]['vlan']):
        lines.append(f'interface Vlanif{policy["vlan"]}')
        described, _ = ios_store.render_interface(node, svi)
        lines += [' ' + line for line in described]
        if policy.get('address'):
            interface = ipaddress.IPv4Interface(policy['address'])
            lines.append(f' ip address {interface.ip} {interface.netmask}')
        if svi in (node.get('shutdown') or []):
            lines.append(' shutdown')
        lines.append('#')
    for bond, channel in sorted((node.get('port_channels') or {}).items(), key=lambda item: int(item[0][4:])):
        lines.append(f'interface Eth-Trunk{bond[4:]}')
        lines += _switchport_lines(node, bond)
        lines.append(' mode lacp')
        if channel.get('min_links', 1) != 1:
            lines.append(f' least active-linknumber {channel["min_links"]}')
        lines += _stp_port_lines(node, bond, kept(node, port=bond))
        lines.append('#')
    for port, address in node['interfaces'].items():
        lines.append('interface ' + shown[port])
        described, _ = ios_store.render_interface(node, port)
        lines += [' ' + line for line in described]
        if node['role'] == 'switch':
            from .etherchannel import bundle_of
            trunk = bundle_of(node, port)
            lines += _switchport_lines(node, port) if trunk == port else [f' eth-trunk {trunk[4:]}']
        elif address:
            interface = ipaddress.IPv4Interface(address)
            lines.append(f' ip address {interface.ip} {interface.netmask}')
        lines += _port_lines(node, port, shown)
        ospf_port = _ospf_enabled(node).get(port)
        if ospf_port:
            if ospf_port['network_type'] == 'point-to-point':
                lines.append(' ospf network-type p2p')
            elif ospf_port['priority'] != 1:
                lines.append(f' ospf dr-priority {ospf_port["priority"]}')
            lines.append(f' ospf cost {ospf_port["cost"]}')
        lines += _dhcp_port_lines(ports, port)
        if port in (node.get('shutdown') or []):
            lines.append(' shutdown')
        lines.append('#')
    if node.get('bgp'):
        policy = node['bgp']
        lines += [f'bgp {policy["asn"]}', f' router-id {policy["router_id"]}']
        lines += [f' peer {n["address"]} as-number {n["remote_as"]}' for n in policy['neighbors']]
        lines.append(' ipv4-family unicast')
        for network in policy['networks']:
            net = ipaddress.IPv4Network(network)
            lines.append(f'  network {net.network_address} {net.netmask}')
        lines.append('#')
    if node.get('ospf'):
        policy = node['ospf']
        lines.append(f'ospf {policy["process_id"]} router-id {policy["router_id"]}')
        lines += [f' silent-interface {shown[port]}' for port, value in _ospf_enabled(node).items() if value['passive']]
        lines += [' area 0.0.0.0'] + [f'  network {_wildcard(network)}' for network in policy['networks']] + ['#']
    for header, typed in blocks(node, r'rip \d+'):
        lines += [header] + [' ' + l for l in ordered(typed, RIP_ORDER)] + ['#']
    static = [(n, g) for n, g in routes(node)] + switch_routes(node)
    for network, gateway in static:
        net = ipaddress.IPv4Network(network)
        lines.append(f'ip route-static {net.network_address} {net.netmask} {gateway}')
    if static:
        lines.append('#')
    for header, typed in blocks(node, r'user-interface .+'):
        lines += [header] + [' ' + l for l in typed]
    if blocks(node, r'user-interface .+'):
        lines.append('#')
    return '\n'.join(lines + ([] if lines[-1] == '#' else ['#']) + ['return']) + '\n'


def _switchport_lines(node, port):
    """A switch port's VLAN lines as VRP prints them. A trunk carries VLAN 1 unless « undo port trunk allow-pass vlan 1 »
    says otherwise, so VLAN 1 is left out of its allow-pass list, and « all » is VLANs 2 to 4094."""
    switchport = (node.get('switchports') or {}).get(port)
    if switchport and switchport['mode'] == 'trunk':
        allowed = switchport['allowed']
        lines = [' port link-type trunk']
        if switchport['native_vlan'] != 1:
            lines.append(f' port trunk pvid vlan {switchport["native_vlan"]}')
        if allowed != 'all' and 1 not in allowed:
            lines.append(' undo port trunk allow-pass vlan 1')
        others = '2 to 4094' if allowed == 'all' else vlan_ranges([vid for vid in allowed if vid != 1])
        return lines + ([' port trunk allow-pass vlan ' + others] if others else [])
    vlan = switchport['vlan'] if switchport else 1
    return [' port link-type access'] + ([f' port default vlan {vlan}'] if vlan != 1 else [])


def vlan_ranges(vids):
    """VLANs as VRP lists them: « 10 20 30 to 40 »."""
    runs = []
    for vid in sorted(vids):
        if runs and vid == runs[-1][1] + 1:
            runs[-1][1] = vid
        else:
            runs.append([vid, vid])
    return ' '.join(str(a) if a == b else f'{a} to {b}' for a, b in runs)


def switch_routes(node):
    """A switch's « ip route-static » lines (kept as IOS lines for svi.static_routes)."""
    if node.get('role') != 'switch' or not node.get('cli_config'):
        return []
    from .svi import SWITCH_ROUTE
    found = []
    for line in kept(node):
        match = SWITCH_ROUTE.fullmatch(line.strip())
        if match:
            found.append((str(ipaddress.IPv4Network(f'{match[1]}/{match[2]}')), match[3]))
    return found


def vlan_descriptions(node):
    found = {}
    for header, typed in blocks(node, r'vlan \d+'):
        value = _value(typed, 'description ')
        if value:
            found[int(header.split()[1])] = value
    return found


def stp_lines(node):
    """The switch's global STP lines: its mode, root or priority, BPDU protection."""
    if node.get('role') != 'switch':
        return []
    typed = kept(node)
    lines = [' ' + l for l in typed if l.startswith('stp mode ')]
    root = next((l for l in typed if l.startswith('stp instance 0 root ')), None)
    policy = node.get('spanning_tree') or {}
    if root:
        lines.append(' ' + root)
    elif policy.get('mode') == 'stp' and policy.get('priority', 32768) != 32768:
        lines.append(f' stp instance 0 priority {policy["priority"]}')
    lines += [' ' + l for l in typed if l == 'stp bpdu-protection']
    return lines


# ---- reading VRP lines ----

class VRP(IOS):
    """Huawei VRP commands: the subset shared with IOS goes through IOS's reader, VRP's own views are read here."""
    comment = '#'
    own_vlans = (1,)  # VLAN 1, the default one; 1002 to 1005 are VLANs as any other on VRP
    parent_mode = False  # VRP's line() finds a system-view command typed in a view itself

    def __init__(self, node):
        super().__init__(node)
        self.view = None  # a VRP view of its own: ('acl', name), ('pool', name), ('rip', header), ('block', header), ('vlan', id)
        self.in_area = self.in_family = False
        self.dhcp = None  # the DHCP configuration once a DHCP line is read: (enabled, pools, ports), served again at the end
        self.manual = set()  # Eth-Trunks created in this text and not yet set to « mode lacp » (the lab's only mode)

    # ---- views ----

    def line(self, command):
        command = ' '.join(command.split())
        low, words = command.lower(), command.split()
        if low in ('system-view', 'return', 'save', 'commit'):
            self.view, self.port = None, None
            return
        if low == 'quit':
            return self._quit()
        if self.view is not None:
            if self._in_view(command, low, words):
                return
            self.view = None  # a command of the system view: VRP finds it in the view above
        if self._system(command, low, words):
            return
        if self.port is not None and self._interface_vrp(command, low, words):
            return
        return self._shared(command, low, words)

    def _quit(self):
        if self.view is not None:
            self.view = None
            return
        if self.ospf and self.in_area:
            self.in_area = False
            return
        if self.bgp and self.in_family:
            self.in_family = False
            return
        self.in_area = self.in_family = False
        return super().line('exit')

    def _leave(self):
        """A system-view command: whatever view the reader was in, it is back in the system view."""
        super().line('exit')
        self.view, self.in_area, self.in_family = None, False, False

    def _in_view(self, command, low, words):
        kind, name = self.view
        if kind == 'acl':
            return self._acl_line(name, low, words)
        if kind == 'pool':
            return self._pool_line(name, low, words)
        if kind == 'rip':
            return self._rip_line(name, command, low, words)
        if kind == 'vlan':
            return self._vlan_line(name, command, low)
        if kind == 'block':
            return self._block_line(name, command, low)
        return False

    # ---- system view ----

    def _system(self, command, low, words):
        node = self.node
        match = re.fullmatch(r'(undo )?acl (?:number )?(\d+)(?: match-order (config|auto))?', low)
        if match:
            self._leave()
            name = match[2]
            if acl_kind(name) is None:
                raise ValueError('Network LABS : ACL de base 2000-2999 ou avancée 3000-3999.')
            if match[3] == 'auto':
                raise ValueError('Network LABS : les règles s’appliquent dans l’ordre de leurs numéros (match-order config).')
            if match[1]:
                (node.get('acls') or {}).pop(name, None)
                node['acl_ports'] = {p: n for p, n in (node.get('acl_ports') or {}).items() if n != name}
                return True
            if node['role'] != 'router' or node.get('runtime') != 'firecracker':
                raise ValueError('Network LABS : ACL et traffic-filter sur les routeurs micro-VM (AR).')
            node.setdefault('acls', {}).setdefault(name, [])
            self.view = ('acl', name)
            return True
        match = re.fullmatch(r'(undo )?acl name (\S+)(?: (advance|basic|\d+))?', command, re.IGNORECASE)
        if match:
            self._leave()
            return self._named_acl(match[2], (match[3] or '').lower(), bool(match[1]))
        if low == 'undo acl all':
            self._leave()
            node['acls'], node['acl_ports'] = {}, {}
            return True
        if low in ('dhcp enable', 'undo dhcp enable'):
            self._leave()
            self._dhcp_begin()
            enabled, pools, ports = self.dhcp
            # « undo dhcp enable » deletes the DHCP configuration (Huawei); the ports' dhcp select / server / relay lines,
            # which need DHCP enabled, go with it. The global pools stay: the lab takes them without dhcp enable.
            self.dhcp = (True, pools, ports) if low == 'dhcp enable' else (False, pools, {})
            return True
        match = re.fullmatch(r'(undo )?ip pool (\S+)', command, re.IGNORECASE)
        if match:
            self._leave()
            self._dhcp_router()
            self._dhcp_begin()
            name = match[2]
            if not re.fullmatch(r'[A-Za-z0-9_.-]{1,32}', name):
                raise ValueError('Network LABS : nom de pool de 1 à 32 lettres, chiffres, _ . ou -.')
            enabled, pools, ports = self.dhcp
            if match[1]:
                pools.pop(name, None)
            else:
                pools.setdefault(name, [])
                self.view = ('pool', name)
            return True
        match = re.fullmatch(r'(undo )?rip(?: (\d+))?', low)
        if match:
            self._leave()
            number = int(match[2] or 1)
            header = f'rip {number}'
            if match[1]:
                drop_block(node, header)
                return True
            if node['role'] != 'router' or node.get('runtime') != 'firecracker':
                raise ValueError('Network LABS : RIP sur les routeurs micro-VM.')
            other = [h for h, _ in blocks(node, r'rip \d+') if h != header]
            if other:
                raise ValueError(f'Network LABS : un seul processus RIP par routeur ({other[0]}).')
            if node.get('ospf'):
                raise ValueError('RIP et OSPF sur le même routeur : pas encore (un seul démon BIRD par micro-VM).')
            keep(node, None, lambda line: False, block=header)
            self.view = ('rip', header)
            return True
        match = re.fullmatch(rf'(undo )?nat address-group (\d+)(?: ({IP}) ({IP}))?', low)
        if match:
            self._leave()
            return self._address_group(int(match[2]), match[3], match[4], bool(match[1]))
        match = re.fullmatch(r'user-interface (con|console|vty) (\d+)(?: (\d+))?', low)
        if match:
            self._leave()
            kind = 'con' if match[1].startswith('con') else 'vty'
            header = f'user-interface {kind} {match[2]}' + (f' {match[3]}' if match[3] else '')
            keep(node, None, lambda line: False, block=header)
            self.view = ('block', header)
            return True
        match = re.fullmatch(r'(undo )?(s?telnet) server enable', low)
        if match:
            self._leave()
            if match[2] == 'telnet':  # on by default: only its « undo » is kept
                keep(node, 'undo telnet server enable' if match[1] else None, lambda line: line == 'undo telnet server enable')
            else:
                keep(node, None if match[1] else 'stelnet server enable', lambda line: line == 'stelnet server enable')
            return True
        if low == 'aaa':
            self._leave()
            keep(node, None, lambda line: False, block='aaa')
            self.view = ('block', 'aaa')
            return True
        match = re.fullmatch(r'vlan (\d+)', low)
        if match:
            self._leave()
            vid = int(match[1])
            if not 1 <= vid <= 4094:
                raise ValueError('Error: Wrong parameter found at \'^\' position.')
            self._vlan(vid, False)
            self.view = ('vlan', vid)
            return True
        if low.startswith('stp ') or low.startswith('undo stp '):
            if self.port is None:
                return self._stp_global(low)
            return False
        match = re.fullmatch(r'(undo )?interface (vlanif|eth-trunk)\s*(\d+)', low)
        if match:
            self._leave()
            number = int(match[3])
            if match[2] == 'vlanif':
                if match[1]:
                    return super().line(f'no interface vlan {number}') or True
                self.port = self._vlanif(number)
                return True
            if node['role'] != 'switch' or node.get('runtime') != 'firecracker':
                raise ValueError('Network LABS : Eth-Trunk sur les switchs micro-VM.')
            if not 1 <= number <= 8:
                raise ValueError('Network LABS : Eth-Trunk 1 à 8 sur un switch micro-VM.')
            if match[1]:
                if (node.get('port_channels') or {}).get(f'bond{number}', {}).get('members'):
                    raise ValueError(f'Error: Eth-Trunk{number} still has member ports: undo eth-trunk on each of them first.')
                self.manual.discard(number)
                self._drop_port_channel(f'bond{number}')
                return True
            if f'bond{number}' not in (node.get('port_channels') or {}):
                self.manual.add(number)  # new here: in VRP's manual mode until « mode lacp »
            self.port = self._port_channel(number)
            return True
        return False

    def _named_acl(self, name, kind, remove):
        """« acl name NAME [advance|3000-3999] »: a named advanced list (its number is VRP's to give)."""
        node = self.node
        if remove:
            if name not in (node.get('acls') or {}):
                raise ValueError('Error: The ACL does not exist.')
            node['acls'].pop(name)
            node['acl_ports'] = {p: n for p, n in (node.get('acl_ports') or {}).items() if n != name}
            return True
        if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,31}', name):
            raise ValueError('Network LABS : nom d’ACL : une lettre puis jusqu’à 31 lettres, chiffres, _ ou -.')
        if kind == 'basic' or (kind.isdigit() and int(kind) not in ADVANCED):
            raise ValueError('Network LABS : les listes nommées du lab sont avancées (acl name NOM advance, ou 3000-3999).')
        if node['role'] != 'router' or node.get('runtime') != 'firecracker':
            raise ValueError('Network LABS : ACL et traffic-filter sur les routeurs micro-VM (AR).')
        node.setdefault('acls', {}).setdefault(name, [])
        self.view = ('acl', name)
        return True

    def _address_group(self, index, first, last, remove):
        node = self.node
        if node['role'] != 'router' or node.get('runtime') != 'firecracker':
            raise ValueError('Network LABS : NAT sur les routeurs micro-VM (AR).')
        used = [line for lines in ios_store.config(node)['interfaces'].values() for line in lines
                if (m := OUTBOUND.fullmatch(line)) and m[2] and int(m[2]) == index]
        same = lambda line: (m := GROUP.fullmatch(line)) is not None and int(m[1]) == index
        if remove:
            if used:
                raise ValueError('Error: The address pool is being used by NAT.')
            keep(node, None, same)
            return True
        if first is None:
            raise ValueError('Error: Incomplete command found at \'^\' position.')
        low, high = ipaddress.IPv4Address(first), ipaddress.IPv4Address(last)
        if high < low:
            raise ValueError('Error: The end address must be greater than or equal to the start address.')
        from .ios_nat import POOL_LIMIT
        if int(high) - int(low) >= POOL_LIMIT:
            raise ValueError(f'Network LABS : {POOL_LIMIT} adresses au plus par address-group dans le lab.')
        keep(node, f'nat address-group {index} {low} {high}', same)
        return True

    def _stp_global(self, low):
        node = self.node
        if node['role'] != 'switch' or node.get('runtime') != 'firecracker':
            raise ValueError('Network LABS : STP sur les switchs micro-VM.')
        from .spanning_tree import ios_priority, turn_on
        self._leave()
        negative = low.startswith('undo ')
        words = low.split()[2 if negative else 1:]
        if words[:2] == ['instance', '0']:
            words = words[2:]
        if words == ['enable']:
            if negative:
                raise ValueError('Network LABS : ce switch garde son spanning tree (une boucle sans lui sature le réseau).')
            turn_on(node)
            return True
        if words[:1] == ['mode'] and (negative or words[1:] in (['stp'], ['rstp'], ['mstp'])):
            keep(node, None if negative else 'stp mode ' + words[1], _starts('stp mode '))
            return True
        if words[:1] == ['priority']:
            keep(node, None, _starts('stp instance 0 root '))
            if negative:
                ios_priority(node, '1', None)
                return True
            if len(words) != 2 or not words[1].isdigit():
                raise ValueError('Error: Incomplete command found at \'^\' position.')
            if int(words[1]) > 61440 or int(words[1]) % 4096:
                raise ValueError('Error: The priority value must be a multiple of 4096 (0 to 61440).')
            ios_priority(node, '1', int(words[1]))
            return True
        if words[:1] == ['root'] and (negative or words[1:] in (['primary'], ['secondary'])):
            if negative:
                keep(node, None, _starts('stp instance 0 root '))
                ios_priority(node, '1', None)
                return True
            keep(node, 'stp instance 0 root ' + words[1], _starts('stp instance 0 root '))
            ios_priority(node, '1', STP_ROOT[words[1]])
            return True
        if words == ['bpdu-protection']:
            keep(node, None if negative else 'stp bpdu-protection', lambda line: line == 'stp bpdu-protection')
            return True
        raise ValueError('Network LABS : stp enable, stp mode stp|rstp|mstp, stp priority N, stp root primary|secondary, '
                         'stp bpdu-protection.')

    def _vlanif(self, vid):
        """« interface Vlanif N » on a switch: its VLAN's interface (an S5700 routes between them), up as VRP creates it."""
        node = self.node
        if node['role'] != 'switch' or node.get('runtime') != 'firecracker':
            raise ValueError('Network LABS : interface Vlanif sur un switch micro-VM.')
        if vid not in (node.get('vlans') or [1]):
            raise ValueError('Error: The VLAN does not exist.')
        name, svis = f'vlan{vid}', node.setdefault('svis', {})
        if name not in svis:
            if len(svis) >= 8:
                raise ValueError('Network LABS : huit interfaces Vlanif au plus par switch dans le lab.')
            svis[name] = {'vlan': vid, 'address': ''}
        return name

    # ---- ACL view ----

    def _acl_line(self, name, low, words):
        node, kind = self.node, acl_kind(name)
        match = re.fullmatch(r'undo rule (\d+)', low)
        if match:
            numbered = acl_rules(node, name)
            if not any(number == int(match[1]) for number, _ in numbered):
                raise ValueError(f'Error: The rule {match[1]} does not exist.')
            _set_rules(node, name, [(n, e) for n, e in numbered if n != int(match[1])])
            return True
        if words[:1] != ['rule']:
            if low.startswith('step '):
                raise ValueError(f'Network LABS : les règles vont de {STEP} en {STEP} dans le lab.')
            return False
        rest = [w.lower() for w in words[1:]]
        numbered = acl_rules(node, name)
        if rest and rest[0].isdigit():
            number, rest = int(rest[0]), rest[1:]
            if number > 4294967294:
                raise ValueError('Error: Wrong parameter found at \'^\' position.')
        else:
            number = (max((n for n, _ in numbered), default=0) // STEP + 1) * STEP
        entry = parse_rule(rest, kind)
        kept_rules = [(n, e) for n, e in numbered if n != number]
        from .acl import MAX_ENTRIES
        if len(kept_rules) >= MAX_ENTRIES:
            raise ValueError(f'Network LABS : {MAX_ENTRIES} règles au plus par ACL dans le lab.')
        _set_rules(node, name, kept_rules + [(number, entry)])
        return True

    # ---- DHCP ----

    def _dhcp_router(self):
        if self.node['role'] != 'router' or self.node.get('runtime') != 'firecracker':
            raise ValueError('Network LABS : serveur et relais DHCP sur les routeurs micro-VM (AR).')

    def _dhcp_begin(self):
        """The DHCP configuration to edit: as typed, or what VRP would hold for the pools served (made in the GUI, or
        changed there since they were typed)."""
        if self.dhcp is not None:
            return
        enabled, pools, ports = dhcp_view(self.node)
        self.dhcp = (enabled, {n: list(l) for n, l in pools.items()}, {p: list(l) for p, l in ports.items()})

    def _pool_line(self, name, low, words):
        enabled, pools, ports = self.dhcp
        lines = pools[name]

        def put(line, prefix):
            lines[:] = [l for l in lines if not l.startswith(prefix)] + ([line] if line else [])
        negative = low.startswith('undo ')
        rest = words[1:] if negative else words
        key = rest[0].lower() if rest else ''
        if key == 'gateway-list':
            if negative:
                put(None, 'gateway-list ')
            elif len(rest) != 2:
                raise ValueError('Network LABS : une passerelle par pool (gateway-list A.B.C.D).')
            else:
                put('gateway-list ' + str(ipaddress.IPv4Address(rest[1])), 'gateway-list ')
            return True
        if key == 'network':
            if negative:
                put(None, 'network ')
                return True
            if len(rest) == 4 and rest[2].lower() == 'mask':
                mask = rest[3]
            elif len(rest) == 2:
                first = int(rest[1].split('.')[0])
                mask = '8' if first < 128 else '16' if first < 192 else '24'
            else:
                raise ValueError('Error: Incomplete command found at \'^\' position.')
            network = ipaddress.IPv4Network(f'{rest[1]}/{mask}', strict=False)
            if network.prefixlen > 30 or network.prefixlen == 0:
                raise ValueError('Error: The mask is invalid.')
            put(f'network {network.network_address} mask {network.netmask}', 'network ')
            return True
        if key == 'excluded-ip-address':
            text = 'excluded-ip-address ' + _range_line(rest[1:])
            lines[:] = [l for l in lines if l != text] + ([] if negative else [text])
            return True
        if key == 'dns-list':
            if negative:
                put(None, 'dns-list ')
                return True
            servers = [str(ipaddress.IPv4Address(w)) for w in rest[1:]]
            if not servers or len(servers) > MAX_DNS:
                raise ValueError(f'Network LABS : dns-list de 1 à {MAX_DNS} serveurs dans le lab.')
            put('dns-list ' + ' '.join(servers), 'dns-list ')
            return True
        if key == 'lease':
            seconds = 86400 if negative else _lease([w.lower() for w in rest[1:]])
            put(None if seconds == 86400 else lease_text(seconds), 'lease ')  # a day, VRP's default, is not printed
            return True
        if key == 'static-bind':
            return self._static_bind(lines, rest, negative, '')
        return False

    def _static_bind(self, lines, rest, negative, prefix):
        if len(rest) != 5 or [w.lower() for w in rest[1:2] + rest[3:4]] != ['ip-address', 'mac-address']:
            raise ValueError('Network LABS : static-bind ip-address A.B.C.D mac-address H-H-H.')
        if not negative:
            raise ValueError('Network LABS : static-bind (une adresse réservée à un poste) n’est pas encore servi par le '
                             'serveur DHCP des micro-VM (udhcpd) ; le pool distribue sa plage.')
        address = ipaddress.IPv4Address(rest[2])
        line = f'{prefix}static-bind ip-address {address} mac-address {mac_of(rest[4])}'
        lines[:] = [l for l in lines if not l.startswith(f'{prefix}static-bind ip-address {address} ')] + ([] if negative else [line])
        return True

    def _dhcp_interface(self, low, words):
        node = self.node
        negative = low.startswith('undo ')
        rest = [w.lower() for w in (words[1:] if negative else words)]
        if rest[:1] != ['dhcp']:
            return False
        self._dhcp_router()
        self._dhcp_begin()
        enabled, pools, ports = self.dhcp
        lines = ports.setdefault(self.port, [])
        select = next((l.split()[-1] for l in lines if l.startswith('dhcp select ')), None)
        if rest[1:2] == ['select'] and rest[2:] in (['global'], ['interface'], ['relay']):
            if negative:
                lines[:] = [l for l in lines if l != 'dhcp select ' + rest[2]]
                if rest[2] == 'relay':
                    lines[:] = [l for l in lines if not l.startswith('dhcp relay ')]
                if rest[2] == 'interface':
                    lines[:] = [l for l in lines if not l.startswith('dhcp server ')]
                return True
            if not enabled:
                raise ValueError('Error: Please enable DHCP in the system view first.')
            if '.' in self.port or self.port not in node['interfaces']:
                raise ValueError('Network LABS : dhcp select sur un port physique du routeur.')
            lines[:] = [l for l in lines if not l.startswith(('dhcp select ', 'dhcp relay ', 'dhcp server '))] + ['dhcp select ' + rest[2]]
            return True
        if rest[1:3] == ['relay', 'server-ip']:
            if negative:
                lines[:] = [l for l in lines if not l.startswith('dhcp relay server-ip')]
                return True
            if select != 'relay':
                raise ValueError('Error: Please configure dhcp select relay on the interface first.')
            if len(rest) != 4:
                raise ValueError('Network LABS : un serveur par interface (dhcp relay server-ip A.B.C.D).')
            address = ipaddress.IPv4Address(rest[3])
            lines[:] = [l for l in lines if not l.startswith('dhcp relay server-ip')] + [f'dhcp relay server-ip {address}']
            return True
        if rest[1:2] == ['server']:
            if select != 'interface':
                raise ValueError('Error: Please configure dhcp select interface on the interface first.')
            key = rest[2] if len(rest) > 2 else ''
            if key == 'dns-list':
                lines[:] = [l for l in lines if not l.startswith('dhcp server dns-list ')]
                if not negative:
                    servers = [str(ipaddress.IPv4Address(w)) for w in rest[3:]]
                    if not servers or len(servers) > MAX_DNS:
                        raise ValueError(f'Network LABS : dns-list de 1 à {MAX_DNS} serveurs dans le lab.')
                    lines.append('dhcp server dns-list ' + ' '.join(servers))
                return True
            if key == 'excluded-ip-address':
                text = 'dhcp server excluded-ip-address ' + _range_line(rest[3:])
                lines[:] = [l for l in lines if l != text] + ([] if negative else [text])
                return True
            if key == 'lease':
                lines[:] = [l for l in lines if not l.startswith('dhcp server lease ')]
                seconds = 86400 if negative else _lease(rest[3:])
                if seconds != 86400:  # a day, VRP's default, is not printed
                    lines.append('dhcp server ' + lease_text(seconds))
                return True
            if key == 'static-bind':
                return self._static_bind(lines, [w for w in (words[2:] if negative else words[1:])][1:], negative, 'dhcp server ')
        raise ValueError('Network LABS : dhcp select global|interface|relay, dhcp server dns-list|excluded-ip-address|lease|'
                         'static-bind, dhcp relay server-ip.')

    # ---- RIP ----

    def _rip_line(self, header, command, low, words):
        node = self.node
        negative = low.startswith('undo ')
        rest = words[1:] if negative else words
        key = rest[0].lower() if rest else ''
        same = None
        line = None
        if key == 'version' and (negative or rest[1:] in (['1'], ['2'])):
            same, line = _starts('version '), None if negative else f'version {rest[1]}'
        elif key == 'network' and len(rest) == 2:
            from .rip import classful
            address = ipaddress.IPv4Address(rest[1])
            if classful(address).network_address != address:
                raise ValueError('Network LABS : network prend le réseau par classe (10.0.0.0, 172.16.0.0, 192.168.1.0).')
            same, line = (lambda l, a=str(address): l == f'network {a}'), None if negative else f'network {address}'
        elif key == 'silent-interface' and len(rest) == 2:
            port = _port(node, rest[1])
            name = vrp_name(port_names(node)[port])
            same, line = (lambda l, n=name: l == f'silent-interface {n}'), None if negative else f'silent-interface {name}'
        elif key == 'summary' and len(rest) == 1:
            same, line = (lambda l: l == 'undo summary'), 'undo summary' if negative else None
        elif key == 'default-route' and rest[1:] == ['originate']:
            same, line = _starts('default-route '), None if negative else 'default-route originate'
        if same is None:
            return False
        keep(node, line, same, block=header)
        return True

    # ---- user-interface, aaa, vlan ----

    def _block_line(self, header, command, low):
        node = self.node
        negative = low.startswith('undo ')
        text = command[5:] if negative else command
        words = text.lower().split()
        if header.startswith('user-interface'):
            patterns = [(r'authentication-mode (password|aaa|none)', 'authentication-mode '),
                        (r'set authentication password cipher \S+', 'set authentication password '),
                        (r'user privilege level \d+', 'user privilege level '),
                        (r'protocol inbound (telnet|ssh|all)', 'protocol inbound '),
                        (r'idle-timeout \d+(?: \d+)?', 'idle-timeout ')]
        else:
            patterns = [(r'local-user \S+ password (?:cipher|irreversible-cipher) \S+', None),
                        (r'local-user \S+ privilege level \d+', None),
                        (r'local-user \S+ service-type(?: (?:telnet|ssh|terminal|http|ftp))+', None)]
        for pattern, prefix in patterns:
            if re.fullmatch(pattern, text.lower()) or (negative and prefix and text.lower().startswith(prefix.strip())):
                if prefix is None:  # local-user NAME KEYWORD: one line per user and keyword
                    prefix = ' '.join(words[:3]) + ' '
                    if words[2] == 'privilege':
                        prefix = ' '.join(words[:4]) + ' '
                keep(node, None if negative else _clean(text), _starts(prefix.lower()), block=header)
                return True
        if negative and header == 'aaa' and re.fullmatch(r'local-user \S+', text.lower()):
            user = text.split()[1].lower()
            keep(node, None, _starts(f'local-user {user} '), block=header)
            return True
        return False

    def _vlan_line(self, vid, command, low):
        if low.startswith('description '):
            text = command.split(None, 1)[1]
            if len(text) > 80:
                raise ValueError('Error: The description is too long (80 characters at most).')
            keep(self.node, 'description ' + text, _starts('description '), block=f'vlan {vid}')
            return True
        if low == 'undo description':
            keep(self.node, None, _starts('description '), block=f'vlan {vid}')
            return True
        return False

    # ---- interface view ----

    def _interface_vrp(self, command, low, words):
        node, port = self.node, self.port
        if self._dhcp_interface(low, words):
            return True
        match = re.fullmatch(r'(undo )?traffic-filter (inbound|outbound)(?: acl (\d+|name \S+))?', command, re.IGNORECASE)
        if match:
            if match[2] == 'outbound':
                raise ValueError('Network LABS : traffic-filter inbound seulement (appliquer l’ACL à l’entrée, sur le port '
                                 'd’arrivée).')
            if node['role'] != 'router' or node.get('runtime') != 'firecracker':
                raise ValueError('Network LABS : ACL et traffic-filter sur les routeurs micro-VM (AR).')
            if '.' in port or port not in node['interfaces']:
                raise ValueError('Network LABS : traffic-filter sur un port physique du routeur.')
            ports = node.setdefault('acl_ports', {})
            if match[1]:
                ports.pop(port, None)
                return True
            name = match[3].split()[-1] if match[3] else None
            if name is None or acl_kind(name) is None:
                raise ValueError('Network LABS : traffic-filter inbound acl N (2000-3999) ou acl name NOM.')
            if not name.isdigit() and name not in (node.get('acls') or {}):
                raise ValueError('Error: The ACL does not exist.')
            node.setdefault('acls', {}).setdefault(name, [])  # VRP binds a list not yet written: it permits all
            ports[port] = name
            return True
        if words[0].lower() in ('nat', 'undo') and 'nat' in low.split()[:2]:
            return self._nat(low)
        match = re.fullmatch(r'(undo )?vrrp vrid (\d+)(?: (.*))?', low)
        if match:
            return self._vrrp(bool(match[1]), int(match[2]), match[3] or '')
        negative = low.startswith('undo ')
        text = low[5:] if negative else low
        if text.startswith(('port link-type', 'port default vlan', 'port trunk ')):
            return self._port_vlans(text, negative)
        if node['role'] == 'switch' and node.get('runtime') == 'firecracker':
            return self._switch_port(command, low, words)
        return False

    def _port_vlans(self, text, negative):
        """« port link-type », « port default vlan », « port trunk pvid vlan » and « port trunk allow-pass vlan » as VRP
        takes them: a new trunk carries VLAN 1 only, each allow-pass adds VLANs to it, an access port's VLAN must exist."""
        from .etherchannel import bundle_of
        node, port = self.node, self.port
        if node['role'] != 'switch':
            raise ValueError('Network LABS : port link-type, port default vlan, port trunk… sur un switch (les ports d’un '
                             'routeur AR sont routés).')
        if bundle_of(node, port) != port:
            raise ValueError(f'Error: The interface is a member of Eth-Trunk{bundle_of(node, port)[4:]}: configure the '
                             'Eth-Trunk itself.')
        match = re.fullmatch(r'port (?:link-type(?: (access|trunk))?|default vlan(?: (\d+))?|trunk pvid vlan(?: (\d+))?'
                             r'|trunk allow-pass vlan(?: (.+))?)', text)
        if not match:
            raise ValueError('Error: Unrecognized command found at \'^\' position.')
        incomplete = ValueError('Error: Incomplete command found at \'^\' position.')
        ports = node.setdefault('switchports', {})
        current = dict(ports.get(port) or {'mode': 'access', 'vlan': 1})
        if text.startswith('port link-type'):
            if not negative and match[1] is None:
                raise incomplete
            mode = 'access' if negative else match[1]
            if mode != current['mode']:
                current = {'mode': 'access', 'vlan': 1} if mode == 'access' else {'mode': 'trunk', 'native_vlan': 1, 'allowed': [1]}
        elif text.startswith('port default vlan'):
            if current['mode'] != 'access':
                raise ValueError('Error: The port is not an access port (port link-type access).')
            if not negative and match[2] is None:
                raise incomplete
            current['vlan'] = 1 if negative else self._existing_vlan(int(match[2]))
        elif current['mode'] != 'trunk':
            raise ValueError('Error: The port is not a trunk port (port link-type trunk).')
        elif text.startswith('port trunk pvid'):
            if not negative and match[3] is None:
                raise incomplete
            current['native_vlan'] = 1 if negative else self._existing_vlan(int(match[3]))
        else:
            if match[4] is None:
                raise incomplete
            current['allowed'] = _allow_pass(current['allowed'], match[4], negative)
        ports[port] = current
        return True

    def _existing_vlan(self, vid):
        if not 1 <= vid <= 4094:
            raise ValueError('Error: Wrong parameter found at \'^\' position.')
        if vid not in (self.node.get('vlans') or [1]):
            raise ValueError('Error: The VLAN does not exist.')
        return vid

    def _nat(self, low):
        node, port = self.node, self.port
        if node['role'] != 'router' or node.get('runtime') != 'firecracker':
            raise ValueError('Network LABS : NAT sur les routeurs micro-VM (AR).')
        negative = low.startswith('undo ')
        text = low[5:] if negative else low
        text = re.sub(r' netmask 255\.255\.255\.255$', '', text)
        match = OUTBOUND.fullmatch(text)
        if match:
            if acl_kind(match[1]) is None:
                raise ValueError('Network LABS : nat outbound ACL (2000-3999).')
            if match[2] and int(match[2]) not in address_groups(node) and not negative:
                raise ValueError('Error: The address pool does not exist.')
            same = lambda line, acl=match[1]: (m := OUTBOUND.fullmatch(line)) is not None and m[1] == acl
            keep(node, None if negative else text, same, port=port)
            return True
        match = STATIC.fullmatch(text)
        if match:
            for value in match.groups():
                ipaddress.IPv4Address(value)
            same = lambda line, g=match[1], l=match[2]: (m := STATIC.fullmatch(line)) is not None and (m[1] == g or m[2] == l)
            keep(node, None if negative else text, same, port=port)
            return True
        raise ValueError('Network LABS : nat outbound ACL [address-group N [no-pat]], nat static global A.B.C.D inside A.B.C.D.')

    def _vrrp(self, negative, group, rest):
        """« vrrp vrid N … » as the IOS line the vrrp module reads (virtual-ip is IOS's ip, preempt-mode its preempt…)."""
        from .vrrp import configure
        configure(self.node, self.port, _vrrp_ios(negative, group, rest.split()))
        return True

    def _switch_port(self, command, low, words):
        """STP, port security and Eth-Trunk membership on an S switch port; « mode lacp » on an Eth-Trunk."""
        node, port = self.node, self.port
        negative = low.startswith('undo ')
        text = low[5:] if negative else low
        if port in (node.get('port_channels') or {}):
            number = int(port[4:])
            if text in ('mode lacp', 'mode lacp-static'):
                if negative:
                    raise ValueError('Network LABS : Eth-Trunk en mode LACP sur les switchs micro-VM.')
                self.manual.discard(number)
                return True
            if text == 'mode manual load-balance':
                raise ValueError('Network LABS : Eth-Trunk en mode LACP sur les switchs micro-VM (mode lacp) ; le mode manuel '
                                 'n’est pas pris en charge.')
            match = re.fullmatch(r'least active-linknumber(?: (\d+))?', text)
            if match:
                value = 1 if negative else int(match[1] or 0)
                if not 1 <= value <= 8:
                    raise ValueError('Error: Wrong parameter found at \'^\' position.')
                if value != 1:
                    raise ValueError('Network LABS : un Eth-Trunk du lab reste up tant qu’un lien l’est (least active-linknumber 1 '
                                     'seulement : le pilote bonding de la micro-VM).')
                node['port_channels'][port]['min_links'] = value
                return True
        match = re.fullmatch(r'eth-trunk(?: (\d+))?', text)
        if match:
            if negative:
                self._channel_group(True, None, None)
                node.setdefault('switchports', {})[port] = {'mode': 'access', 'vlan': 1}  # back to defaults, not the trunk's
                return True
            if match[1] is None:
                raise ValueError('Error: Incomplete command found at \'^\' position.')
            number = int(match[1])
            if f'bond{number}' not in (node.get('port_channels') or {}):
                raise ValueError(f'Error: The Eth-Trunk{number} does not exist.')
            if number in self.manual:
                raise ValueError('Network LABS : Eth-Trunk en mode LACP sur les switchs micro-VM : tapez d’abord « mode lacp » '
                                 f'dans interface Eth-Trunk{number}.')
            ports = node.setdefault('switchports', {})
            if ports.get(port, {'mode': 'access', 'vlan': 1}) != {'mode': 'access', 'vlan': 1}:
                raise ValueError('Error: The port has VLAN settings of its own: undo port default vlan, undo port link-type… '
                                 'first (the Eth-Trunk carries the VLAN settings).')
            ports.pop(port, None)  # (so that the Eth-Trunk keeps its own settings: IOS would copy the port's)
            self._channel_group(False, str(number), node['port_channels'][f'bond{number}']['mode'])
            return True
        match = re.fullmatch(r'stp (?:instance 0 )?(cost|port priority)(?: (\d+))?', text)
        if match:
            from .spanning_tree import ios_port
            key = 'cost' if match[1] == 'cost' else 'priority'
            if not negative and match[2] is None:
                raise ValueError('Error: Incomplete command found at \'^\' position.')
            value = None if negative else int(match[2])
            if key == 'priority' and value is not None and (value > 240 or value % 16):
                raise ValueError('Error: The port priority must be a multiple of 16 (0 to 240).')
            if key == 'cost' and value is not None and not 1 <= value <= 65535:
                raise ValueError('Network LABS : coût STP de 1 à 65535 (le pont du noyau Linux).')
            ios_port(node, port, key, value)  # (undo: VRP's default, spanning_tree.ios_cost)
            return True
        if text == 'stp edged-port enable':
            keep(node, None if negative else 'stp edged-port enable', lambda line: line == 'stp edged-port enable', port=port)
            return True
        if text.startswith('port-security'):
            return self._port_security_vrp(text, negative)
        return False

    def _port_security_vrp(self, text, negative):
        from .etherchannel import bundle_of
        from .port_guard import MAXIMUM
        node, port = self.node, self.port
        if port not in node['interfaces'] or bundle_of(node, port) != port \
                or ((node.get('switchports') or {}).get(port) or {}).get('mode', 'access') != 'access':
            raise ValueError('Network LABS : port-security sur un port d’accès (port link-type access).')
        current = kept(node, port=port)
        match = re.fullmatch(r'port-security (enable|max-mac-num(?: (\d+))?|protect-action(?: (protect|restrict|shutdown))?'
                             r'|mac-address sticky(?: (\S+) vlan (\d+))?)', text)
        if not match:
            raise ValueError('Network LABS : port-security enable, max-mac-num N, protect-action protect|restrict|shutdown, '
                             'mac-address sticky [H-H-H vlan N].')
        if match[1] == 'enable':
            keep(node, None if negative else 'port-security enable', lambda line: line == 'port-security enable', port=port)
            if negative:
                keep(node, None, _starts('port-security '), port=port)
            return True
        if not any(line == 'port-security enable' for line in current) and not negative:
            raise ValueError('Error: Please enable port security first.')
        sticky = [l for l in current if re.fullmatch(r'port-security mac-address sticky \S+ vlan \d+', l)]
        if match[1].startswith('max-mac-num'):
            if negative:
                keep(node, None, _starts('port-security max-mac-num'), port=port)
                return True
            value = int(match[2] or 0)
            if not 1 <= value <= MAXIMUM:
                raise ValueError(f'Network LABS : max-mac-num de 1 à {MAXIMUM} dans le lab.')
            if value < len(sticky):
                raise ValueError('Error: The number of secure MAC addresses already exceeds the new limit.')
            keep(node, f'port-security max-mac-num {value}', _starts('port-security max-mac-num'), port=port)
            return True
        if match[1].startswith('protect-action'):
            if negative or match[3] == 'restrict':  # restrict is VRP's default: not printed
                keep(node, None, _starts('port-security protect-action'), port=port)
                return True
            if match[3] is None:
                raise ValueError('Error: Incomplete command found at \'^\' position.')
            keep(node, 'port-security protect-action ' + match[3], _starts('port-security protect-action'), port=port)
            return True
        if match[4] is None:
            keep(node, None if negative else 'port-security mac-address sticky',
                 lambda line: line == 'port-security mac-address sticky', port=port)
            return True
        mac = mac_of(match[4])
        line = f'port-security mac-address sticky {mac} vlan {int(match[5])}'
        if not negative:
            limit = next((int(l.split()[-1]) for l in current if l.startswith('port-security max-mac-num ')), 1)
            if line not in sticky and len(sticky) >= limit:
                raise ValueError('Error: The number of secure MAC addresses has reached the limit.')
        keep(node, None if negative else line, lambda l, m=mac: l.startswith(f'port-security mac-address sticky {m} '), port=port)
        return True

    # ---- the commands VRP shares with IOS ----

    def _shared(self, command, low, words):
        if words[0].lower() == 'sysname':
            return super().line('hostname ' + words[1])
        match = re.fullmatch(r'(undo )?bgp (\d+)', low)
        if match:
            return super().line(('no ' if match[1] else '') + f'router bgp {match[2]}')
        if self.bgp:
            match = re.fullmatch(r'router-id (\S+)', low)
            if match:
                return super().line('bgp router-id ' + match[1])
            match = re.fullmatch(r'(undo )?peer (\S+) as-number (\d+)', low)
            if match:
                return super().line(('no ' if match[1] else '') + f'neighbor {match[2]} remote-as {match[3]}')
            match = re.fullmatch(r'undo peer (\S+)', low)
            if match:
                return super().line(f'no neighbor {match[1]}')
            if low in ('ipv4-family unicast', 'ipv4-family'):
                self.in_family = True
                return None
            match = re.fullmatch(r'(undo )?network (\S+)(?: (\S+))?', low)
            if match:
                mask = match[3]
                prefix = f'{match[2]}/{mask}' if mask and mask.isdigit() else match[2]
                suffix = f' mask {mask}' if mask and not mask.isdigit() else ''
                return super().line(('no ' if match[1] else '') + f'network {prefix}' + suffix)
        match = re.fullmatch(r'(undo )?ospf (\d+)(?: router-id (\S+))?', low)
        if match:
            if not match[1] and blocks(self.node, r'rip \d+'):
                raise ValueError('RIP et OSPF sur le même routeur : pas encore (un seul démon BIRD par micro-VM).')
            super().line(('no ' if match[1] else '') + f'router ospf {match[2]}')
            if match[3]:
                super().line('router-id ' + match[3])
            return
        if self.ospf:
            match = re.fullmatch(r'area (\S+)', low)
            if match:
                self.in_area = True
                return _ospf_area(match[1])
            match = re.fullmatch(r'(undo )?network (\S+) (\S+)', low)
            if match:
                return super().line(('no ' if match[1] else '') + f'network {match[2]} {match[3]} area 0')
            match = re.fullmatch(r'(undo )?silent-interface (.+)', low)
            if match:
                return super().line(('no ' if match[1] else '') + 'passive-interface ' + command.split()[-1])
        translations_ospf = [(r'ospf cost (\d+)', 'ip ospf cost {}'), (r'ospf dr-priority (\d+)', 'ip ospf priority {}'),
                             (r'ospf network-type (p2p|broadcast)', 'ip ospf network {}')]
        for pattern, template in translations_ospf:
            match = re.fullmatch(pattern, low)
            if match and self.port is not None:
                value = 'point-to-point' if match[1] == 'p2p' else match[1]
                return super().line(template.format(value))
        if low.startswith('vlan batch ') or low.startswith('undo vlan batch '):
            negative = low.startswith('undo ')
            try:
                vids = _vlan_list(','.join(words[3 if negative else 2:]).replace(',to,', '-'))
            except ValueError:
                raise ValueError('Error: Wrong parameter found at \'^\' position.') from None
            if negative and 1 in vids:
                raise ValueError(DEFAULT_VLAN)
            for vid in vids:
                super().line(('no ' if negative else '') + f'vlan {vid}')
            self.block = self.block_mode = None
            return
        if re.fullmatch(r'undo vlan 0*1', low):
            raise ValueError(DEFAULT_VLAN)
        translations = [(r'undo vlan (\d+)', 'no vlan {}'), (r'undo ip address', 'no ip address'),
                        (r'ip route-static (.+)', 'ip route {}'), (r'undo ip route-static (.+)', 'no ip route {}'),
                        (r'undo shutdown', 'no shutdown'), (r'undo description', 'no description')]
        for pattern, template in translations:
            match = re.fullmatch(pattern, low)
            if match:
                if template.startswith(('ip route ', 'no ip route ')):
                    self.port = self.range = None  # a system-view command
                    return super().line(template.format(_route_words(match[1])))
                return super().line(template.format(*match.groups()))
        if low.startswith(('interface ', 'ip address ', 'description ')) or low == 'shutdown':
            if low.startswith('interface '):
                self.view = None
            return super().line(command)
        raise ValueError('Sous-ensemble VRP : sysname, interface, ip address, ip route-static, vlan, port, stp, eth-trunk, '
                         'port-security, ospf, rip, bgp, acl, traffic-filter, nat, ip pool, dhcp, vrrp, user-interface, aaa '
                         '(« ? » les liste).')

    def finish(self):
        super().finish()
        node = self.node
        for number in sorted(self.manual):
            raise ValueError(f'Network LABS : Eth-Trunk{number} en mode LACP sur les switchs micro-VM : tapez « mode lacp » '
                             f'dans interface Eth-Trunk{number} (le mode manuel n’est pas pris en charge).')
        if self.dhcp is not None:
            enabled, pools, ports = self.dhcp
            _set_pools(node, served(node, enabled, pools, ports))
            if _canonical(*synthesized(node)) == _canonical(enabled, pools, ports):
                enabled, pools, ports = False, {}, {}  # what the pools served say anyway: nothing beyond the model is kept
            current = ios_store.config(node)
            current['global'] = [l for l in current['global'] if l != 'dhcp enable'] + (['dhcp enable'] if enabled else [])
            current['blocks'] = [b for b in current['blocks'] if not b['header'].startswith('ip pool ')]
            current['blocks'] += [{'header': f'ip pool {name}', 'lines': lines} for name, lines in pools.items()]
            for port in list(current['interfaces']):
                current['interfaces'][port] = [l for l in current['interfaces'][port] if not l.startswith('dhcp ')]
            for port, lines in ports.items():
                if lines:
                    current['interfaces'].setdefault(port, []).extend(lines)
            node['cli_config'] = current
        if node.get('cli_config'):
            tidy(node)


DEFAULT_VLAN = 'Network LABS : le VLAN 1 (VLAN par défaut) ne se supprime pas.'


def _allow_pass(allowed, text, negative):
    """A trunk's allowed VLANs after « [undo] port trunk allow-pass vlan TEXT »: VRP adds the VLANs to the list (or takes
    them out of it); « all » allows every VLAN, its undo leaves VLAN 1."""
    if text == 'all':
        return [1] if negative else 'all'
    try:
        vids = _vlan_list(','.join(text.split()).replace(',to,', '-'))
    except ValueError:
        raise ValueError('Error: Wrong parameter found at \'^\' position.') from None
    if not vids or not all(1 <= vid <= 4094 for vid in vids):
        raise ValueError('Error: Wrong parameter found at \'^\' position.')
    if negative and allowed == 'all':
        raise ValueError('Network LABS : ce trunk laisse passer tous les VLAN ; undo port trunk allow-pass vlan all, puis '
                         'port trunk allow-pass vlan LISTE.')
    if negative:
        return [vid for vid in allowed if vid not in vids]
    if allowed == 'all':
        return 'all'
    merged = sorted(set(allowed) | set(vids))
    return 'all' if len(merged) == 4094 else merged


def _vrrp_ios(negative, group, words):
    """The IOS « vrrp N … » line a VRP « vrrp vrid N … » line says."""
    key, values = (words[0], words[1:]) if words else ('', [])
    if not words:
        if not negative:
            raise ValueError('Error: Incomplete command found at \'^\' position.')
        return f'no vrrp {group}'
    if key in ('virtual-ip', 'priority'):
        name = 'ip' if key == 'virtual-ip' else 'priority'
        return f'no vrrp {group} {name}' if negative else f'vrrp {group} {name} ' + ' '.join(values)
    if key == 'preempt-mode':
        if negative or values == ['timer', 'delay', '0']:
            return f'vrrp {group} preempt'
        if values == ['disable']:
            return f'no vrrp {group} preempt'
        raise ValueError('Network LABS : préemption sans délai (preempt-mode timer delay 0) ou preempt-mode disable.')
    if key == 'timer' and values[:1] == ['advertise']:
        return f'no vrrp {group} timers' if negative else f'vrrp {group} timers advertise ' + ' '.join(values[1:])
    if key == 'authentication-mode':
        if negative:
            return f'no vrrp {group} authentication'
        if values[:1] == ['md5']:
            raise ValueError('Network LABS : authentification VRRP simple seulement (authentication-mode simple plain MOT).')
        text = values[1:] if values[:1] == ['simple'] else []
        text = text[1:] if text[:1] in (['plain'], ['cipher']) else text
        return f'vrrp {group} authentication text ' + ' '.join(text)
    raise ValueError('Network LABS : vrrp vrid N virtual-ip, priority, preempt-mode, timer advertise, authentication-mode.')


def tidy(node):
    """Keep the node's VRP lines in the order display current-configuration prints them (see ordered): global lines,
    each port's, each block's, the blocks themselves; a VLAN's empty block goes."""
    current = ios_store.config(node)
    groups = lambda line: int(GROUP.fullmatch(line)[1]) if GROUP.fullmatch(line) else 0
    current['global'] = ordered(sorted(current['global'], key=groups), GLOBAL_ORDER)
    current['interfaces'] = {port: ordered(lines, PORT_ORDER) for port, lines in current['interfaces'].items()}
    kept_blocks = []
    for block in current['blocks']:
        if block['header'].startswith('vlan ') and not block['lines']:
            continue
        order = POOL_ORDER if block['header'].startswith('ip pool ') else RIP_ORDER if re.fullmatch(r'rip \d+', block['header']) else ()
        kept_blocks.append(dict(block, lines=ordered(block['lines'], order)))
    vid = lambda block: int(block['header'].split()[1]) if re.fullmatch(r'vlan \d+', block['header']) else 0
    current['blocks'] = ordered(sorted(kept_blocks, key=vid), BLOCK_ORDER, lambda block: block['header'])
    node['cli_config'] = current


def _route_words(text):
    """« NET MASK|LEN HOP » of « ip route-static » as IOS's reader takes it (a mask length becomes the mask)."""
    words = text.split()
    if len(words) >= 2 and words[1].isdigit():
        words[1] = str(ipaddress.IPv4Network(f'0.0.0.0/{words[1]}').netmask)
    return ' '.join(words)


def _clean(text):
    return ' '.join(text.split())
