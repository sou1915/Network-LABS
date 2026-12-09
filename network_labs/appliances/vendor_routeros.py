"""MikroTik RouterOS: « /export » printed from the lab draft, and RouterOS's menu commands read back into it
(vendor_config.render and vendor_config.apply pick them by the node's brand).

Addresses, static routes, OSPF and a firewall's filter rules are the lab's structured settings. The menus of services
(DHCP server and relay, NAT, RIP, users and services) are kept as typed, as « /export » prints them, and drive the
micro-VM (routeros_store). An entry is named as on RouterOS: by its number in « print », its name, or « [find k=v] ».
"""
import ipaddress
import re
import shlex

from . import routeros_store as store
from .native_models import port_names
from .vendor_config import (
    _check_hostname, _delete_route, _network, _ospf_enabled, _ospf_finish, _ospf_network, _policy, _port, _prefix,
    _set_address, _upsert_route, routes)

# The menus the lab knows, nested as RouterOS nests them: a menu's sub-menus and commands (a dict, a command leading to
# None) or its commands only (a tuple); None for a command whose next words are its arguments (« /ping 192.0.2.1 »).
_TABLE = ('add', 'remove', 'set', 'print', 'enable', 'disable', 'get', 'export', 'find', 'comment', 'edit')
_SETTINGS = ('print', 'set', 'get', 'export')


def _menu(commands, **menus):
    return {**dict.fromkeys(commands), **menus}


MENUS = {'system': {'identity': _SETTINGS, 'resource': ('print', 'get', 'monitor'), 'clock': _SETTINGS, 'telnet': None,
                    'ssh': None},
         'interface': ('print', 'set', 'enable', 'disable', 'get', 'export', 'monitor-traffic'),
         'ip': {'address': _TABLE, 'route': _TABLE, 'arp': _TABLE,
                'firewall': {'filter': _TABLE + ('move',), 'nat': _TABLE + ('move',), 'connection': ('print', 'remove')},
                'pool': _menu(_TABLE, used=('print',)), 'dhcp-server': _menu(_TABLE, network=_TABLE, lease=_TABLE),
                'dhcp-relay': _TABLE, 'service': ('print', 'set', 'enable', 'disable', 'get', 'export')},
         'routing': {'rip': _menu(_SETTINGS, interface=_TABLE, network=_TABLE, route=('print',)),
                     'ospf': {'instance': _TABLE, 'network': _TABLE, 'interface': _TABLE, 'neighbor': ('print',)}},
         'user': _TABLE, 'tool': {'traceroute': None}, 'ping': None, 'export': None}
VERBS = ('add', 'set', 'remove', 'enable', 'disable', 'print', 'export')
DHCP_MENUS = ('/ip pool', '/ip dhcp-server', '/ip dhcp-server network', '/ip dhcp-server lease')
OSPF_PORT = {'cost': 10, 'passive': False}  # a port OSPF runs on, as the lab starts it (point-to-point, priority 1)


def _walk(command):
    """COMMAND's menu words as RouterOS reads them: (spans, level, wrong): each word's (start, end, full name), where
    they lead (a menu: a dict of its sub-menus and commands or a tuple of its commands; None once a command is named) and
    the index of the first word that names neither a menu nor a command there (None when each does)."""
    level, spans = MENUS, []
    for found in re.finditer(r'\S+', command):
        if level is None:
            break  # the arguments of the command
        slash = found.group().startswith('/')
        word = found.group().lower()[1 if slash else 0:]
        if not word:
            continue  # « / »: the root menu
        names = [name for name in level if name.startswith(word)]
        name = word if word in level else names[0] if len(names) == 1 else None
        if name is None:
            return spans, level, found.start()
        spans.append((found.start() + slash, found.end(), name))
        level = level[name] if isinstance(level, dict) else None
    return spans, level, None


def full_menu(command):
    """COMMAND with its menu path and its command written in full (« /ip ad pr » is « /ip address print », « /sys res pr »
    « /system resource print »), and None; or COMMAND as it is and the index of the first word that names neither a
    menu nor a command there (« /ip ad foo »: foo), which RouterOS refuses as a « bad command name »."""
    spans, _, wrong = _walk(command)
    if wrong is not None:
        return command, wrong
    for start, end, name in reversed(spans):
        command = command[:start] + name + command[end:]
    return command, None


def menu_named(command):
    """The menu COMMAND moves to, written in full (« /ip ad »: « ip address »; « / »: '', the root), or None when it runs
    a command (« /ip address print », « /ping … ») or names nothing RouterOS has."""
    spans, level, wrong = _walk(command)
    return None if wrong is not None or level is None else ' '.join(name for _, _, name in spans)


def bad_argument(command):
    """The index in COMMAND (written in full, from the root) of the first « key=value » a table command does not take
    there, which RouterOS refuses with « expected end of command »; None when each is taken (or the menu is not one of
    the kept ones)."""
    words = list(re.finditer(r'\S+', command))
    verb = next((i for i, w in enumerate(words) if w.group() in ('add', 'set')), None)
    if verb is None:
        return None
    menu = '/' + ' '.join(w.group() for w in words[:verb]).lstrip('/')
    allowed = store.PROPERTIES.get(menu) or {'/ip service': ('disabled', 'port', 'address'),
                                             '/routing ospf instance': ('router-id',),
                                             '/routing ospf network': ('network', 'area', 'comment'),
                                             '/routing ospf interface': ('interface', 'cost', 'passive', 'network-type', 'priority',
                                                                         'comment')}.get(menu)
    if allowed is None:
        return None
    depth, quoted = 0, False
    for found in words[verb + 1:]:
        word = found.group()
        if not quoted:  # the words of a quoted value (comment="a b=c") are not properties
            depth += word.startswith('[')
            key, sign, _ = word.partition('=')
            if sign and not depth and key not in allowed:
                return found.start()
            depth -= depth > 0 and word.endswith(']')
        quoted ^= word.count('"') % 2 == 1
    return None


# ---- /export ----

def _ospf_sections(node):
    """The OSPF menus as /export prints them: the instance's router ID, each port OSPF runs on (point-to-point, as the
    lab runs them; RouterOS's own default is broadcast), the networks (area backbone)."""
    shown, policy = port_names(node), node.get('ospf')
    if policy is None:
        kept = store.rows(node, '/routing ospf instance')
        return {'/routing ospf instance': [f'set [ find default=yes ] router-id={kept[0]["router-id"]}']} if kept else {}
    ports = []
    for port, settings in sorted(_ospf_enabled(node).items(), key=lambda item: shown.get(item[0], item[0])):
        values = {'interface': shown.get(port, port), 'network-type': settings.get('network_type', 'point-to-point')}
        if settings.get('cost', 10) != 10:
            values['cost'] = str(settings['cost'])
        if settings.get('passive'):
            values['passive'] = 'yes'
        if settings.get('priority', 1) != 1:
            values['priority'] = str(settings['priority'])
        ports.append(store.line_of(values))
    return {'/routing ospf instance': [f'set [ find default=yes ] router-id={policy["router_id"]}'],
            '/routing ospf interface': ports,
            '/routing ospf network': [store.line_of({'area': 'backbone', 'network': n}) for n in policy['networks']]}


def _render_routeros(node):
    shown = port_names(node)
    sections = {'/system identity': [f'set name={node["name"]}'],
                '/ip address': [f'add address={address} interface={shown[port]}'
                                for port, address in node['interfaces'].items() if address],
                '/ip route': [f'add dst-address={network} gateway={gateway}' for network, gateway in routes(node)]}
    if node['role'] == 'firewall' and node.get('firewall') is not None:
        rules = []
        for rule in node['firewall']['rules']:
            words = ['add', 'action=' + rule['action'], 'chain=forward']
            for field, key in (('in', 'in-interface'), ('out', 'out-interface')):
                if rule.get(field):
                    words.append(f'{key}={shown.get(rule[field], rule[field])}')
            for field, key in (('source', 'src-address'), ('destination', 'dst-address'), ('protocol', 'protocol'),
                               ('dport', 'dst-port')):
                if rule.get(field) not in (None, 'any'):
                    words.append(f'{key}={rule[field]}')
            words.append(f'comment="{rule["name"]}"')
            rules.append(' '.join(words))
        sections['/ip firewall filter'] = rules
    for menu, found in store.dhcp_view(node).items():
        sections[menu] = [store.line_of(row) for row in found]
    for menu in ('/ip dhcp-relay', '/ip firewall nat', '/routing rip interface', '/routing rip network'):
        sections[menu] = [store.line_of(row) for row in store.rows(node, menu)]
    changed = store.service_lines(store.services(node))
    sections['/ip service'] = [store.line_of(values, 'set', name) for name, values in changed.items() if values]
    sections.update(_ospf_sections(node))
    lines = ['# Network LABS · sous-ensemble RouterOS', '# le nœud exécute Linux, pas RouterOS']
    for menu in store.ORDER:
        if sections.get(menu):
            lines += [menu] + sections[menu]
    return '\n'.join(lines) + '\n'


# ---- reading RouterOS lines ----

def _items(words):
    """(the words naming the entries a command acts on, {key: value} of its arguments)."""
    items, values, depth = [], {}, 0
    for word in words:
        depth += word.startswith('[')
        if depth or '=' not in word:
            items.append(word)
        else:
            key, _, value = word.partition('=')
            values[key] = value
        depth -= depth > 0 and word.endswith(']')
    return items, values


def _yes(value, key):
    value = value.lower()
    if value not in ('yes', 'no', 'true', 'false'):
        raise ValueError(f'invalid value for argument {key}')
    return 'yes' if value in ('yes', 'true') else 'no'


def _address(value, key):
    try:
        return str(ipaddress.IPv4Address(value))
    except ValueError:
        raise ValueError(f'invalid value for argument {key}') from None


def _prefix_text(value, key):
    """A RouterOS address or prefix as /export writes it: « 192.0.2.0/24 », a single address without /32."""
    try:
        network = ipaddress.IPv4Network(value, strict=False)
    except ValueError:
        raise ValueError(f'invalid value for argument {key}') from None
    return str(network.network_address) if network.prefixlen == 32 else str(network)


def _number(value, key, low=1, high=65535):
    if not value.isdigit() or not low <= int(value) <= high:
        raise ValueError(f'invalid value for argument {key}')
    return str(int(value))


class RouterOS:
    comment = '#'

    def __init__(self, node):
        self.node, self.menu = node, None
        self.dhcp = False  # a DHCP menu was changed: finish() serves what the menus say
        self.ospf_ports, self.router_id, self.ospf_removed = {}, None, False

    def line(self, command):
        command = full_menu(command)[0]  # « /ip ad add … »: RouterOS takes the start of each menu word
        try:
            words = shlex.split(command.lstrip('/'))
        except ValueError:
            raise ValueError('syntax error (line 1 column 1)') from None
        if command.startswith('/'):
            # '/ip address add ...' and '/ip address' followed by 'add ...' are both RouterOS.
            verbs = [i for i, word in enumerate(words) if word in VERBS]
            split = verbs[0] if verbs else len(words)
            self.menu, words = ' '.join(words[:split]), words[split:]
            if not words:
                return
        menu = f'/{self.menu}'
        if self.menu in ('system identity', 'ip address', 'ip route', 'ip firewall filter'):
            return self._structured(words)
        if menu in store.PROPERTIES:
            return self._table(menu, words[0], words[1:])
        if menu == '/ip service':
            return self._service(words[0], words[1:])
        if menu.startswith('/routing ospf '):
            return self._ospf(menu, words[0], words[1:])
        if menu == '/routing rip':
            raise ValueError('Network LABS : RIP annonce les réseaux de ses ports (/routing rip network) ; la redistribution '
                             'et la route par défaut ne sont pas prises en charge.')
        raise ValueError('Menus pris en charge : /system identity, /ip address, /ip route, /ip firewall filter|nat, /ip pool, '
                         '/ip dhcp-server [network|lease], /ip dhcp-relay, /ip service, /routing rip|ospf, /user.')

    # -- addresses, routes, the firewall's filter, the identity: the lab's structured settings --

    def _structured(self, words):
        verb, values = words[0], self._values(words[1:])
        if self.menu == 'system identity':
            if verb != 'set' or 'name' not in values:
                raise ValueError('/system identity set name=<nom>')
            return _check_hostname(self.node, values['name'])
        if verb == 'add':
            return {'ip address': self._address, 'ip route': self._route, 'ip firewall filter': self._filter}[self.menu](values)
        if verb == 'remove':
            return self._remove(values)
        raise ValueError('Commandes : add, remove [find …], set (identity).')

    @staticmethod
    def _values(words):
        values = {}
        for word in words:
            if word.startswith('[find') or word == ']':
                continue
            key, sign, value = word.partition('=')
            if not sign:
                raise ValueError('Paramètre attendu sous la forme clé=valeur : ' + word)
            values[key.strip('[]')] = value.strip('"]')
        return values

    def _address(self, values):
        if set(values) - {'address', 'interface', 'comment', 'network'} or not {'address', 'interface'} <= set(values):
            raise ValueError('/ip address add address=<a.b.c.d/n> interface=<port>')
        _set_address(self.node, _port(self.node, values['interface']), _prefix(values['address']))

    def _route(self, values):
        if set(values) - {'dst-address', 'gateway', 'comment', 'distance'} or 'gateway' not in values:
            raise ValueError('/ip route add dst-address=<réseau/n> gateway=<a.b.c.d>')
        _upsert_route(self.node, _network(values.get('dst-address', '0.0.0.0/0')), values['gateway'])

    def _filter(self, values):
        rules = _policy(self.node)['rules']
        if values.get('chain') != 'forward' or values.get('action') not in ('accept', 'drop'):
            raise ValueError('/ip firewall filter add chain=forward action=accept|drop …')
        rule = {'name': values.get('comment') or f'filter-{len(rules) + 1}', 'action': values['action']}
        fields = {'in-interface': 'in', 'out-interface': 'out', 'src-address': 'source', 'dst-address': 'destination',
                  'protocol': 'protocol', 'dst-port': 'dport'}
        for key, value in values.items():
            if key in ('in-interface', 'out-interface'):
                rule[fields[key]] = _port(self.node, value)
            elif key in ('src-address', 'dst-address'):
                rule[fields[key]] = _network(value)
            elif key == 'protocol':
                rule['protocol'] = value
            elif key == 'dst-port':
                rule['dport'] = int(value)
            elif key not in ('chain', 'action', 'comment'):
                raise ValueError('Paramètre de filtre non pris en charge : ' + key)
        position = next((i for i, r in enumerate(rules) if r['name'] == rule['name']), None)
        if position is None:
            rules.append(rule)
        else:
            rules[position] = rule

    def _remove(self, values):
        if self.menu == 'ip address' and 'interface' in values:
            return _set_address(self.node, _port(self.node, values['interface']), '')
        if self.menu == 'ip route' and 'dst-address' in values:
            return _delete_route(self.node, _network(values['dst-address']))
        if self.menu == 'ip firewall filter' and 'comment' in values:
            rules = _policy(self.node)['rules']
            kept = [r for r in rules if r['name'] != values['comment']]
            if len(kept) == len(rules):
                raise ValueError('Règle absente : ' + values['comment'])
            rules[:] = kept
            return
        raise ValueError('remove [find interface=…] | [find dst-address=…] | [find comment=…]')

    # -- the kept menus --

    def _chosen(self, menu, found, items):
        """The indexes of FOUND that ITEMS name: numbers as « print » shows them (« 0,2 »), names, or « [find k=v …] »
        (every entry whose properties have those values)."""
        text = ' '.join(items).strip()
        match = re.fullmatch(r'\[\s*find\s*(?:where\s+)?(.*?)\s*\]', text)
        if match:
            wanted = dict(word.partition('=')[::2] for word in match[1].split())
            defaults = store.PROPERTIES.get(menu, {})
            return [index for index, row in enumerate(found)
                    if all(self._same(key, row.get(key, defaults.get(key)), value) for key, value in wanted.items())]
        if not text:
            raise ValueError('Network LABS : nommer l’entrée : son numéro (print), son nom ou [find …].')
        chosen = []
        for part in text.split(','):
            index = int(part) if part.isdigit() else next((i for i, row in enumerate(found) if row.get('name') == part), None)
            if index is None or index >= len(found):
                raise ValueError('no such item')
            chosen.append(index)
        return chosen

    def _same(self, key, have, wanted):
        if have is None:
            return False
        if key.endswith('interface') and have != 'all':
            return store.interface_port(self.node, have) == store.interface_port(self.node, wanted)
        return have == wanted

    def _table(self, menu, verb, words):
        if menu in DHCP_MENUS and not self.dhcp:
            self.dhcp = True  # from now on the DHCP menus are what the router serves: those that serve the pools as they are
            for name, found in store.dhcp_view(self.node).items():
                store.keep(self.node, name, found)
        found = store.rows(self.node, menu)
        items, values = _items(words)
        if verb == 'add':
            if items:
                raise ValueError('expected end of command')
            if ('name' in values or menu not in store.NAMES) and self._checked(menu, values, []) in found:
                return  # an identical entry is not added twice: a pasted /export changes nothing
            found.append(self._checked(menu, values, found))
        elif verb in ('set', 'enable', 'disable', 'remove'):
            chosen = self._chosen(menu, found, items)
            if verb == 'remove':
                found = [row for index, row in enumerate(found) if index not in chosen]
            for index in chosen if verb != 'remove' else ():
                changes = values if verb == 'set' else {'disabled': 'yes' if verb == 'disable' else 'no'}
                others = found[:index] + found[index + 1:]
                found[index] = self._checked(menu, {**found[index], **changes}, others)
        else:
            raise ValueError(f'Network LABS : {menu} : add, set, remove, enable, disable, print.')
        store.keep(self.node, menu, found)

    def _checked(self, menu, values, others):
        """VALUES as MENU keeps them (checked, canonical, RouterOS's defaults left out)."""
        allowed = store.PROPERTIES[menu]
        unknown = [key for key in values if key not in allowed]
        if unknown:
            raise ValueError(f'Network LABS : {menu} : propriété non prise en charge : {unknown[0]} '
                             f'({", ".join(allowed)}).')
        row = {key: value.strip() for key, value in values.items()}
        for key in ('disabled', 'passive'):
            if key in row:
                row[key] = _yes(row[key], key)
        {'/ip pool': self._pool, '/ip dhcp-server': self._server, '/ip dhcp-server network': self._dhcp_network,
         '/ip dhcp-server lease': self._lease, '/ip dhcp-relay': self._relay, '/ip firewall nat': self._nat,
         '/routing rip network': self._rip_network, '/routing rip interface': self._rip_interface,
         '/user': self._user}[menu](row, others)
        return {key: value for key, value in row.items() if value != allowed[key] and value != ''}

    def _named(self, row, others, prefix):
        """The entry's name: as given, or RouterOS's next free one (pool1, dhcp1, relay1); two entries never share one."""
        names = {other.get('name') for other in others}
        if 'name' not in row:
            row['name'] = next(f'{prefix}{n}' for n in range(1, len(others) + 2) if f'{prefix}{n}' not in names)
        if row['name'] in names:
            raise ValueError(f'Network LABS : le nom {row["name"]} est déjà pris dans ce menu.')

    def _interface(self, row, key='interface'):
        port = store.interface_port(self.node, row.get(key))
        if port is None:
            raise ValueError(f'input does not match any value of {key}')
        row[key] = port_names(self.node).get(port, port)
        return port

    def _pool(self, row, others):
        if not row.get('ranges'):
            raise ValueError('Network LABS : /ip pool add name=NOM ranges=A.B.C.D-A.B.C.D')
        try:
            store.ranges(row['ranges'])
        except ValueError:
            raise ValueError('invalid value for argument ranges') from None
        row['ranges'] = ','.join(part.strip() for part in row['ranges'].split(','))
        self._named(row, others, 'pool')

    def _server(self, row, others):
        self._interface(row)
        pools = {pool.get('name') for pool in store.rows(self.node, '/ip pool')}
        if row.get('address-pool', 'static-only') not in pools | {'static-only'}:
            raise ValueError('input does not match any value of address-pool')
        if 'lease-time' in row:
            lease = store.seconds(row['lease-time'])
            low, high = store.LEASE_LIMITS
            if not low <= lease <= high:
                raise ValueError('Network LABS : un bail de 1m à 1w (le serveur DHCP de la micro-VM).')
            row['lease-time'] = store.time_text(lease)
        if 'relay' in row:
            row['relay'] = _address(row['relay'], 'relay')
        self._named(row, others, 'dhcp')

    def _dhcp_network(self, row, others):
        if 'address' not in row:
            raise ValueError('Network LABS : /ip dhcp-server network add address=RÉSEAU/N gateway=A.B.C.D dns-server=A.B.C.D')
        try:
            row['address'] = str(ipaddress.IPv4Network(row['address'], strict=False))
        except ValueError:
            raise ValueError('invalid value for argument address') from None
        if 'gateway' in row:
            row['gateway'] = _address(row['gateway'], 'gateway')
        if 'dns-server' in row:
            servers = [_address(value, 'dns-server') for value in row['dns-server'].split(',') if value]
            if len(servers) > 3:
                raise ValueError('Network LABS : trois serveurs DNS au plus (le serveur DHCP de la micro-VM).')
            row['dns-server'] = ','.join(servers)
        if any(other.get('address') == row['address'] for other in others):
            raise ValueError(f'Network LABS : le réseau {row["address"]} a déjà son entrée.')

    def _lease(self, row, others):
        from .port_security import mac_address
        if 'address' not in row or 'mac-address' not in row:
            raise ValueError('Network LABS : /ip dhcp-server lease add address=A.B.C.D mac-address=AA:BB:CC:DD:EE:FF')
        row['address'] = _address(row['address'], 'address')
        try:
            row['mac-address'] = mac_address(row['mac-address'].replace('-', ':')).upper()
        except ValueError:
            raise ValueError('invalid value for argument mac-address') from None
        servers = {server.get('name') for server in store.rows(self.node, '/ip dhcp-server')}
        if row.get('server', 'all') not in servers | {'all'}:
            raise ValueError('input does not match any value of server')
        if any(other.get('mac-address') == row['mac-address'] or other.get('address') == row['address'] for other in others):
            raise ValueError('Network LABS : une adresse et une MAC par bail statique.')

    def _relay(self, row, others):
        port = self._interface(row)
        if 'dhcp-server' not in row:
            raise ValueError('Network LABS : /ip dhcp-relay add interface=PORT dhcp-server=A.B.C.D disabled=no')
        row['dhcp-server'] = _address(row['dhcp-server'], 'dhcp-server')
        if 'local-address' in row:
            row['local-address'] = _address(row['local-address'], 'local-address')
            own = self.node['interfaces'].get(port)
            if row['local-address'] != '0.0.0.0' and (not own or str(ipaddress.IPv4Interface(own).ip) != row['local-address']):
                raise ValueError('Network LABS : le relais de la micro-VM parle avec l’adresse du port (local-address=0.0.0.0 '
                                 'ou cette adresse).')
        self._named(row, others, 'relay')

    def _nat(self, row, others):
        chain, action = row.get('chain'), row.get('action', 'accept')
        if chain not in ('srcnat', 'dstnat'):
            raise ValueError('Network LABS : chain=srcnat ou chain=dstnat.')
        if action not in ('masquerade', 'src-nat', 'dst-nat') or (action == 'dst-nat') != (chain == 'dstnat'):
            raise ValueError('Network LABS : action=masquerade|src-nat (chain=srcnat) ou action=dst-nat (chain=dstnat).')
        if chain == 'dstnat' and 'out-interface' in row:
            raise ValueError('failure: outgoing interface matching not possible in input and prerouting chains')
        if chain == 'srcnat' and 'in-interface' in row:
            raise ValueError('Network LABS : la NAT source de la micro-VM choisit son port de sortie (out-interface).')
        for key in ('in-interface', 'out-interface'):
            if key in row:
                self._interface(row, key)
        if 'protocol' in row:
            protocol = store.PROTOCOL_NAMES.get(row['protocol'], row['protocol'].lower())
            if protocol not in ('tcp', 'udp', 'icmp'):
                raise ValueError('Network LABS : protocol=tcp, udp ou icmp.')
            row['protocol'] = protocol
        for key in ('src-address', 'dst-address'):
            if key in row:
                row[key] = _prefix_text(row[key], key)
        for key in ('dst-port', 'to-ports'):
            if key in row:
                row[key] = _number(row[key], key)
        if 'dst-port' in row and row.get('protocol') not in ('tcp', 'udp'):
            raise ValueError('Network LABS : dst-port avec protocol=tcp ou udp.')
        if 'to-ports' in row and (action != 'dst-nat' or 'dst-port' not in row):
            raise ValueError('Network LABS : to-ports avec action=dst-nat et dst-port.')
        if action == 'masquerade':
            if 'to-addresses' in row:
                raise ValueError('Network LABS : masquerade prend l’adresse du port de sortie (pas de to-addresses).')
            return
        if 'to-addresses' not in row:
            raise ValueError(f'Network LABS : action={action} to-addresses=A.B.C.D.')
        first, _, last = row['to-addresses'].partition('-')
        first, last = _address(first, 'to-addresses'), _address(last or first, 'to-addresses')
        if ipaddress.IPv4Address(last) < ipaddress.IPv4Address(first) or (action == 'dst-nat' and last != first):
            raise ValueError('invalid value for argument to-addresses')
        row['to-addresses'] = first if first == last else f'{first}-{last}'

    def _rip_network(self, row, others):
        if 'network' not in row:
            raise ValueError('Network LABS : /routing rip network add network=RÉSEAU/N')
        row['network'] = _prefix_text(row['network'], 'network')

    def _rip_interface(self, row, others):
        if row.get('interface') != 'all':
            self._interface(row)
        if any(other.get('interface') == row['interface'] for other in others):
            raise ValueError(f'Network LABS : {row["interface"]} a déjà son entrée (set pour la changer).')

    def _user(self, row, others):
        if not row.get('name') or row.get('group') not in ('full', 'read', 'write'):
            raise ValueError('Network LABS : /user add name=NOM group=full|read|write password=MOT')
        if any(other.get('name') == row['name'] for other in others):
            raise ValueError(f'Network LABS : l’utilisateur {row["name"]} existe déjà.')
        row.pop('address', None)

    def _service(self, verb, words):
        if verb not in ('set', 'enable', 'disable'):
            raise ValueError('Network LABS : /ip service set|enable|disable NOM …')
        found = store.services(self.node)
        items, values = _items(words)
        names = list(store.SERVICES)
        for name in [names[index] for index in self._chosen('/ip service', [{'name': n} for n in names], items)]:
            changes = values if verb == 'set' else {'disabled': 'yes' if verb == 'disable' else 'no'}
            for key, value in changes.items():
                if key == 'disabled':
                    found[name]['disabled'] = _yes(value, key) == 'yes'
                elif key == 'port':
                    found[name]['port'] = int(_number(value, key))
                elif key == 'address':
                    found[name]['address'] = ','.join(_prefix_text(v, key) for v in value.split(',') if v)
                else:
                    raise ValueError(f'Network LABS : /ip service : disabled, port ou address ({key}).')
        store.keep(self.node, '/ip service', store.service_lines(found), verb='set')

    # -- OSPF: the lab's structured process (area backbone) --

    def _ospf(self, menu, verb, words):
        items, values = _items(words)
        if menu == '/routing ospf instance':
            text = ' '.join(items)
            if verb != 'set' or set(values) - {'router-id'} or not re.fullmatch(r'\[\s*find\s+default=yes\s*\]|default|0', text):
                raise ValueError('Network LABS : /routing ospf instance set [ find default=yes ] router-id=A.B.C.D')
            if 'router-id' in values:
                self.router_id = _address(values['router-id'], 'router-id')
            return
        policy = self.node.get('ospf')
        if menu == '/routing ospf network':
            current = [{'network': network, 'area': 'backbone'} for network in (policy or {}).get('networks', [])]
            if verb == 'add':
                if values.get('area', 'backbone') != 'backbone' or set(values) - {'network', 'area', 'comment'}:
                    raise ValueError('Network LABS : OSPF zone backbone seulement (add network=RÉSEAU/N area=backbone).')
                if 'network' not in values:
                    raise ValueError('Network LABS : /routing ospf network add network=RÉSEAU/N area=backbone')
                return _ospf_network(self.node, str(ipaddress.IPv4Network(values['network'], strict=False)), None)
            if verb == 'remove':
                for index in sorted(self._chosen(menu, current, items), reverse=True):
                    _ospf_network(self.node, current[index]['network'], None, remove=True)
                self.ospf_removed = True
                return
            raise ValueError('Network LABS : /routing ospf network add|remove.')
        if menu == '/routing ospf interface':
            return self._ospf_interface(verb, items, values)
        raise ValueError('Network LABS : /routing ospf instance|network|interface.')

    def _ospf_interface(self, verb, items, values):
        shown = port_names(self.node)
        enabled = sorted(_ospf_enabled(self.node), key=lambda port: shown.get(port, port)) if self.node.get('ospf') else []
        if verb == 'remove':
            for index in self._chosen('/routing ospf interface', [{'interface': shown[p]} for p in enabled], items):
                self.node['ospf']['interfaces'][enabled[index]] = dict(OSPF_PORT)
            return
        if verb == 'add':
            row = dict(values)
            port = self._interface(row)
        elif verb == 'set':
            chosen = self._chosen('/routing ospf interface', [{'interface': shown[p]} for p in enabled], items)
            if len(chosen) != 1:
                raise ValueError('no such item')
            port = enabled[chosen[0]]
        else:
            raise ValueError('Network LABS : /routing ospf interface add|set|remove.')
        settings = self.ospf_ports.setdefault(port, {})
        for key, value in values.items():
            if key == 'cost':
                settings['cost'] = int(_number(value, key))
            elif key == 'passive':
                settings['passive'] = _yes(value, key) == 'yes'
            elif key == 'network-type':
                if value not in ('point-to-point', 'broadcast'):
                    raise ValueError('Network LABS : network-type=point-to-point ou broadcast.')
                settings['network_type'] = value
            elif key == 'priority':
                settings['priority'] = int(_number(value, key, 0, 255))
            elif key not in ('interface', 'comment'):
                raise ValueError(f'Network LABS : /routing ospf interface : cost, passive, network-type, priority ({key}).')

    def finish(self):
        node = self.node
        if self.router_id is not None:
            if node.get('ospf'):
                node['ospf']['router_id'] = self.router_id
            store.keep(node, '/routing ospf instance', [] if node.get('ospf') else [{'router-id': self.router_id}])
        kept = store.rows(node, '/routing ospf instance')
        if node.get('ospf') and kept:  # set before OSPF ran anywhere: it is the router ID now
            node['ospf']['router_id'] = kept[0]['router-id']
            store.keep(node, '/routing ospf instance', [])
        if self.ospf_ports:
            if node.get('ospf') is None:
                raise ValueError('Network LABS : ajouter d’abord le réseau du port (/routing ospf network add network=… '
                                 'area=backbone).')
            _ospf_finish(node, self.ospf_ports)
        elif node.get('ospf'):
            _ospf_finish(node, {})
        if node.get('ospf') is not None and not node['ospf']['networks']:
            node['ospf'] = None  # no network left: OSPF runs on no port
        if self.dhcp:
            from .vendor_ios import _set_pools
            _set_pools(node, store.served(node))
            if _canonical(store.kept_dhcp(node)) == _canonical(store.synthesized(node)):
                for menu in DHCP_MENUS:  # what the pools served say anyway: nothing beyond the model is kept
                    store.keep(node, menu, [])


def _canonical(menus):
    return {menu: sorted(store.line_of(row) for row in found) for menu, found in menus.items()}
