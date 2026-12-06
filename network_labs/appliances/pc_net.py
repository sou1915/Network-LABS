"""A PC's network commands built from what its micro-VM really holds: netstat (the kernel's socket tables, its interface
and protocol counters), route print / route -n (its routing table), pathping (a real trace, then real echoes to each
hop), netsh (its configuration, shown and changed). Windows PCs answer as French Windows does, Linux PCs as Linux.

The guest agent reads /proc/net/tcp, udp, dev and snmp (« procnet-* »); the rest comes from « addresses » and « routes ».
"""
import ipaddress
import re

from .pc_commands import interfaces

TCP_STATES = {'01': 'ESTABLISHED', '02': 'SYN_SENT', '03': 'SYN_RECV', '04': 'FIN_WAIT1', '05': 'FIN_WAIT2', '06': 'TIME_WAIT',
              '07': 'CLOSE', '08': 'CLOSE_WAIT', '09': 'LAST_ACK', '0A': 'LISTEN', '0B': 'CLOSING'}
# Windows names the same states its own way.
WINDOWS_STATES = {'SYN_RECV': 'SYN_RECEIVED', 'FIN_WAIT1': 'FIN_WAIT_1', 'FIN_WAIT2': 'FIN_WAIT_2', 'CLOSE': 'CLOSED',
                  'LISTEN': 'LISTENING'}


def _endpoint(text):
    """« 0100007F:0016 » (/proc/net/tcp: the address in the kernel's byte order, the port in hex) -> ('127.0.0.1', 22)."""
    address, port = text.split(':')
    return str(ipaddress.IPv4Address(int.from_bytes(bytes.fromhex(address), 'little'))), int(port, 16)


def sockets(tcp_text, udp_text):
    """[(proto, (local, port), (remote, port), state)] from /proc/net/tcp and /proc/net/udp; state '' for UDP."""
    found = []
    for proto, text in (('tcp', tcp_text), ('udp', udp_text)):
        for line in text.splitlines()[1:]:
            fields = line.split()
            if len(fields) < 4 or ':' not in fields[1]:
                continue
            state = TCP_STATES.get(fields[3].upper(), fields[3]) if proto == 'tcp' else ''
            found.append((proto, _endpoint(fields[1]), _endpoint(fields[2]), state))
    return found


def flags(words, allowed):
    """The letters of « -a -n », « -an » or « /a » options; ValueError naming one not in ALLOWED."""
    letters = []
    for word in words:
        if not re.fullmatch(r'[-/][A-Za-z]+', word):
            raise ValueError(f'Option non reconnue : {word}')
        letters += list(word[1:].lower())
    unknown = [letter for letter in letters if letter not in allowed]
    if unknown:
        raise ValueError(f'Option -{unknown[0]} non prise en charge (options : ' + ' '.join('-' + a for a in allowed) + ').')
    return set(letters)


def netstat_windows(found, everything, owners=False):
    """« netstat » / « netstat -a » (-n: Network LABS always shows addresses) as French Windows prints it. -o adds the PID
    column, « - »: the guest's process numbers are not read."""
    lines = ['', 'Connexions actives', '', f'  {"Proto":<7}{"Adresse locale":<23}{"Adresse distante":<23}{"État":<16}' +
             ('PID' if owners else '')]
    for proto, (local, lport), (remote, rport), state in sorted(found, key=lambda s: (s[0], s[1][1], s[2])):
        if not everything and (proto == 'udp' or state == 'LISTEN'):
            continue  # without -a: the connections only
        if proto == 'tcp':
            shown = WINDOWS_STATES.get(state, state)
            far = f'{remote}:{rport}' if state != 'LISTEN' else f'{remote}:0'
            lines.append(f'  {"TCP":<7}{local + ":" + str(lport):<23}{far:<23}{shown:<16}' + ('-' if owners else ''))
        else:
            lines.append(f'  {"UDP":<7}{local + ":" + str(lport):<23}{"*:*":<23}{"":<16}' + ('-' if owners else ''))
    return '\n'.join(line.rstrip() for line in lines)


def netstat_linux(found, letters):
    """BusyBox / net-tools netstat with -t -u -l -a -n."""
    kinds = {k for k in ('tcp', 'udp') if k[0] in letters} or {'tcp', 'udp'}
    listening, everything = 'l' in letters, 'a' in letters
    title = 'servers and established' if everything else 'only servers' if listening else 'w/o servers'
    lines = [f'Active Internet connections ({title})',
             f'{"Proto":<6}{"Recv-Q":>6} {"Send-Q":>6} {"Local Address":<23} {"Foreign Address":<23} State']
    for proto, (local, lport), (remote, rport), state in sorted(found, key=lambda s: (s[0], s[1][1], s[2])):
        server = state == 'LISTEN' or (proto == 'udp' and remote == '0.0.0.0')
        if proto not in kinds or (not everything and server != listening):
            continue
        far = f'{remote}:*' if server else f'{remote}:{rport}'
        lines.append(f'{proto:<6}{0:>6} {0:>6} {local + ":" + str(lport):<23} {far:<23} {state if proto == "tcp" else ""}'.rstrip())
    return '\n'.join(lines)


def _routes(routes_text):
    """[(network, gateway or None, port, source or None)] from « ip route »."""
    found = []
    for line in routes_text.splitlines():
        words = line.split()
        if not words or 'dev' not in words:
            continue
        network = ipaddress.IPv4Network('0.0.0.0/0' if words[0] == 'default' else words[0], strict=False)
        gateway = words[words.index('via') + 1] if 'via' in words else None
        source = words[words.index('src') + 1] if 'src' in words else None
        found.append((network, gateway, words[words.index('dev') + 1], source))
    return found


def _windows_name(port):
    number = int(port[3:]) if port.startswith('eth') and port[3:].isdigit() else 0
    return 'Ethernet' if number == 0 else f'Ethernet {number + 1}'


def port_of(name):
    """« Ethernet » -> eth0, « Ethernet 2 » -> eth1 (netsh's interface names); None for another name."""
    match = re.fullmatch(r'ethernet(?: (\d+))?', name.strip().lower())
    if not match:
        return None
    return 'eth' + str(int(match[1]) - 1 if match[1] else 0)


def route_print(addresses_text, routes_text):
    """« route print » (and « netstat -r ») as French Windows prints it: interfaces, then the active IPv4 routes."""
    held = interfaces(addresses_text)
    rule = '=' * 75
    lines = [rule, 'Liste d’Interfaces']
    for index, item in enumerate(held, 2):
        mac = ' '.join((item['mac'] or '00:00:00:00:00:00').split(':'))
        lines.append(f'{index:>3}...{mac} ......{_windows_name(item["name"])}')
    lines += ['  1...........................Software Loopback Interface 1', rule, '', 'IPv4 Table de routage', rule,
              'Itinéraires actifs :', 'Destination réseau    Masque réseau  Adr. passerelle   Adr. interface Métrique']
    local = {item['name']: item['addresses'][0].ip for item in held if item['addresses']}
    rows = []
    for network, gateway, port, _ in _routes(routes_text):
        if port not in local:
            continue
        rows.append((network.network_address, network.netmask, gateway or 'On-link', local[port], 25 if gateway else 281))
    for item in held:
        for address in item['addresses']:
            rows += [(address.ip, '255.255.255.255', 'On-link', address.ip, 281),
                     (address.network.broadcast_address, '255.255.255.255', 'On-link', address.ip, 281)]
    loopback = ipaddress.IPv4Address('127.0.0.1')
    rows += [(ipaddress.IPv4Address('127.0.0.0'), '255.0.0.0', 'On-link', loopback, 331),
             (loopback, '255.255.255.255', 'On-link', loopback, 331),
             (ipaddress.IPv4Address('127.255.255.255'), '255.255.255.255', 'On-link', loopback, 331),
             (ipaddress.IPv4Address('224.0.0.0'), '240.0.0.0', 'On-link', loopback, 331),
             (ipaddress.IPv4Address('255.255.255.255'), '255.255.255.255', 'On-link', loopback, 331)]
    for destination, mask, via, interface, metric in sorted(rows, key=lambda r: (int(r[0]), str(r[3]))):
        lines.append(f'{str(destination):>17}{str(mask):>17}{str(via):>17}{str(interface):>17}{metric:>6}')
    lines += [rule, 'Itinéraires persistants :', '  Aucun', '', 'IPv6 Table de routage', rule, 'Itinéraires actifs :', '  Aucun', rule]
    return '\n'.join(lines)


def route_linux(routes_text, numeric=True):
    """« route -n » / « netstat -rn »: the kernel's IPv4 routing table, as net-tools prints it; « route » names the default
    route « default » and no gateway « * »."""
    lines = ['Kernel IP routing table',
             f'{"Destination":<16}{"Gateway":<16}{"Genmask":<16}Flags Metric Ref    Use Iface']
    for network, gateway, port, _ in _routes(routes_text):
        flags_text = 'UG' if gateway else 'U'
        destination = 'default' if not numeric and network.prefixlen == 0 else str(network.network_address)
        lines.append(f'{destination:<16}{gateway or ("0.0.0.0" if numeric else "*"):<16}{str(network.netmask):<16}'
                     f'{flags_text:<6}{0:<7}{0:<7}{0:>3} {port}')
    return '\n'.join(lines)


def _dev(text):
    """{interface: (rx bytes, rx packets, rx errors, rx drops, rx multicast, tx bytes, tx packets, tx errors, tx drops)}."""
    found = {}
    for line in text.splitlines()[2:]:
        if ':' not in line:
            continue
        name, values = line.split(':', 1)
        numbers = [int(v) for v in values.split()]
        if len(numbers) >= 12:
            found[name.strip()] = (numbers[0], numbers[1], numbers[2], numbers[3], numbers[7], numbers[8], numbers[9], numbers[10],
                                   numbers[11])
    return found


def interface_statistics(dev_text, windows):
    """« netstat -e » (Windows) / « netstat -i » (Linux): the guest's interface counters."""
    counters = {k: v for k, v in _dev(dev_text).items() if k != 'lo'}
    if not windows:
        lines = ['Kernel Interface table',
                 f'{"Iface":<10}{"MTU":>6}{"RX-OK":>10}{"RX-ERR":>8}{"RX-DRP":>8}{"TX-OK":>10}{"TX-ERR":>8}{"TX-DRP":>8} Flg']
        for name, (_, rx, rx_err, rx_drop, _, _, tx, tx_err, tx_drop) in sorted(counters.items()):
            lines.append(f'{name:<10}{1500:>6}{rx:>10}{rx_err:>8}{rx_drop:>8}{tx:>10}{tx_err:>8}{tx_drop:>8} BMRU')
        return '\n'.join(lines)
    total = [sum(values[i] for values in counters.values()) for i in range(9)]
    rx_bytes, rx_packets, rx_errors, rx_drops, rx_multicast, tx_bytes, tx_packets, tx_errors, tx_drops = total
    return '\n'.join(['Statistiques de l’interface', '', f'{"":<27}{"Reçus":>15}{"Envoyés":>18}', '',
                      f'{"Octets":<27}{rx_bytes:>15}{tx_bytes:>18}',
                      f'{"Paquets unicast":<27}{rx_packets - rx_multicast:>15}{tx_packets:>18}',
                      f'{"Paquets non-unicast":<27}{rx_multicast:>15}{0:>18}',
                      f'{"Rejets":<27}{rx_drops:>15}{tx_drops:>18}',
                      f'{"Erreurs":<27}{rx_errors:>15}{tx_errors:>18}',
                      f'{"Protocoles inconnus":<27}{0:>15}'])


def _snmp(text):
    """{'Ip': {field: value}, 'Icmp': {...}, 'Tcp': {...}, 'Udp': {...}} from /proc/net/snmp (a header line, then values)."""
    found, lines = {}, text.splitlines()
    for header, values in zip(lines[::2], lines[1::2]):
        name, fields = header.split(':', 1)
        found[name] = dict(zip(fields.split(), (int(v) for v in values.split(':', 1)[1].split())))
    return found


def protocol_statistics(snmp_text):
    """« netstat -s » as French Windows prints its IPv4, ICMPv4, TCP and UDP sections (the guest kernel's counters)."""
    snmp = _snmp(snmp_text)
    ip, icmp, tcp, udp = (snmp.get(k, {}) for k in ('Ip', 'Icmp', 'Tcp', 'Udp'))
    rows = [('Statistiques IPv4', [('Paquets reçus', ip.get('InReceives', 0)), ('Erreurs d’en-tête reçues', ip.get('InHdrErrors', 0)),
                                   ('Erreurs d’adresse reçues', ip.get('InAddrErrors', 0)),
                                   ('Datagrammes transférés', ip.get('ForwDatagrams', 0)),
                                   ('Paquets reçus rejetés', ip.get('InDiscards', 0)), ('Paquets reçus délivrés', ip.get('InDelivers', 0)),
                                   ('Demandes de sortie', ip.get('OutRequests', 0)), ('Abandons de routage', ip.get('OutNoRoutes', 0))]),
            ('Statistiques ICMPv4', [('Messages reçus', icmp.get('InMsgs', 0)), ('Messages envoyés', icmp.get('OutMsgs', 0)),
                                     ('Écho reçus', icmp.get('InEchos', 0)), ('Réponses écho reçues', icmp.get('InEchoReps', 0)),
                                     ('Destination inaccessible reçue', icmp.get('InDestUnreachs', 0)),
                                     ('Délai dépassé reçu', icmp.get('InTimeExcds', 0))]),
            ('Statistiques TCP pour IPv4', [('Ouvertures actives', tcp.get('ActiveOpens', 0)),
                                            ('Ouvertures passives', tcp.get('PassiveOpens', 0)),
                                            ('Tentatives de connexion non réussies', tcp.get('AttemptFails', 0)),
                                            ('Connexions réinitialisées', tcp.get('EstabResets', 0)),
                                            ('Connexions actuelles', tcp.get('CurrEstab', 0)), ('Segments reçus', tcp.get('InSegs', 0)),
                                            ('Segments envoyés', tcp.get('OutSegs', 0)),
                                            ('Segments retransmis', tcp.get('RetransSegs', 0))]),
            ('Statistiques UDP pour IPv4', [('Datagrammes reçus', udp.get('InDatagrams', 0)), ('Aucun port', udp.get('NoPorts', 0)),
                                            ('Erreurs de réception', udp.get('InErrors', 0)),
                                            ('Datagrammes envoyés', udp.get('OutDatagrams', 0))])]
    lines = []
    for title, values in rows:
        lines += ['', title, '']
        lines += [f'  {label:<38}= {value}' for label, value in values]
    return '\n'.join(lines)


def pathping(target, source, hops, probes):
    """« pathping » as French Windows prints it. HOPS: [address or None] from a real trace; PROBES: {address: [ok, …]} the
    echoes sent to each hop. Loss at a node counts what it drops that the hops after it do not."""
    lines = ['', f'Détermination de l’itinéraire vers {target} avec un maximum de 30 sauts', '', f'  0  {source}']
    for ttl, address in enumerate(hops, 1):
        lines.append(f'{ttl:>3}  {address or "*"}')
    sent = max((len(v) for v in probes.values()), default=0)
    lines += [f'Calcul des statistiques pendant {max(1, round(sent * max(1, len(hops)) * .25))} secondes...',
              '            Source vers ici   Ce nœud/lien',
              'Saut  RTT    Perdus/Envoyés = Pct  Perdus/Envoyés = Pct  Adresse',
              f'  0                                           {source}']
    previous = 0
    lost = [sum(not ok for ok, _ in probes.get(a, [])) if a else None for a in hops]
    for index, address in enumerate(hops):
        replies = probes.get(address, []) if address else []
        here = lost[index]
        if address is None:
            lines += [f'{"":<32}{"":>3}   |', f'{index + 1:>3}  {"*":>5}  {"*":>17}  {"*":>17}  {"Délai d’attente de la demande dépassé."}']
            continue
        link = max(0, here - previous)
        after = [v for v in lost[index + 1:] if v is not None]
        node = max(0, here - min(after)) if after else 0
        times = [t for ok, t in replies if ok and t is not None]
        rtt = f'{round(sum(times) / len(times))}ms' if times else '---'
        pct = lambda count: f'{count:>3}/{len(replies):>4} = {round(100 * count / max(1, len(replies))):>2}%'
        lines.append(f'{"":<32}{pct(link)}   |')
        lines.append(f'{index + 1:>3}  {rtt:>5}  {pct(here)}  {pct(node)}  {address}')
        previous = here
    lines += ['', 'Itinéraire déterminé.']
    return '\n'.join(lines)


def netsh_config(addresses_text, routes_text, dhcp_ports, dns_servers, port=None, static_dns=False):
    """« netsh interface ipv4 show config [name="Ethernet"] »: each interface's address, gateway and DNS servers."""
    lines = []
    for item in interfaces(addresses_text):
        if port and item['name'] != port:
            continue
        dhcp = item['name'] in dhcp_ports
        lines += ['', f'Configuration pour l’interface « {_windows_name(item["name"])} »',
                  f'    {"DHCP activé :":<40}{"Oui" if dhcp else "Non"}']
        for address in item['addresses']:
            lines += [f'    {"Adresse IP :":<40}{address.ip}',
                      f'    {"Préfixe de sous-réseau :":<40}{address.network} (masque {address.netmask})']
        gateways = [g for n, g, p, _ in _routes(routes_text) if p == item['name'] and g and n.prefixlen == 0]
        if gateways:
            lines += [f'    {"Passerelle par défaut :":<40}{gateways[0]}', f'    {"Métrique de passerelle :":<40}0']
        lines.append(f'    {"Métrique de l’interface :":<40}25')
        label = 'Serveurs DNS configurés via DHCP :' if dhcp and not static_dns else 'Serveurs DNS configurés statiquement :'
        lines.append(f'    {label:<40}' + ('\n' + ' ' * 44).join(dns_servers or ['Aucun']))
        lines.append(f'    {"Enregistrer avec le suffixe :":<40}Principale uniquement')
    return '\n'.join(lines) if lines else 'Le nom de l’interface spécifié n’est pas valide.'


def netsh_interfaces(addresses_text):
    """« netsh interface show interface »."""
    lines = ['', f'{"État admin":<16}{"État":<16}{"Type":<16}Nom de l’interface', '-' * 72]
    for item in interfaces(addresses_text):
        lines.append(f'{"Activé":<16}{"Connecté" if item["up"] else "Déconnecté":<16}{"Dédié":<16}{_windows_name(item["name"])}')
    return '\n'.join(lines)


def netsh_values(words, positional):
    """name=value pairs of a netsh line (quotes already removed), positional words taken in POSITIONAL's order."""
    values = {}
    for index, word in enumerate(words):
        if '=' in word:
            key, value = word.split('=', 1)
            values[key.lower()] = value
        elif index < len(positional):
            values.setdefault(positional[index], word)
        else:
            raise ValueError(f'Paramètre non reconnu : {word}')
    return values


# ---- the terminal ----

OLD_DISK = 'Ce disque de micro-VM précède ces commandes : ⚙ › « Préparer cet ordinateur » le reconstruit, puis redémarrer le lab.'
STOPPED = ' : les données sont celles de la micro-VM en marche ; démarrer le lab.'


def _guest(console, operation, label, **values):
    try:
        return console.guest(operation, **values)
    except ValueError as error:
        if 'unsupported operation' in str(error):
            raise ValueError(OLD_DISK) from None
        if str(error) == 'stopped':
            raise ValueError(label + STOPPED) from None
        raise


def _resolve(console, target):
    """(address, name or None) for TARGET, an IPv4 address or a name the PC's DNS server resolves."""
    try:
        return str(ipaddress.IPv4Address(target)), None
    except ValueError:
        pass
    from .service_commands import addresses_of, lookup
    rows, _, _ = lookup(console, target)
    found = addresses_of(rows)
    if not found:
        raise LookupError(target)
    return found[0], target


def _own_address(console):
    for item in interfaces(console.query('addresses')):
        if item['addresses']:
            return f'{console.name} [{item["addresses"][0].ip}]'
    return console.name


def command(console, command_text, windows):
    """A PC's netstat, route, pathping, netsh, ipconfig /renew /release and traceroute/tracert to a name; None otherwise."""
    words = command_text.split()
    low = [w.lower() for w in words]
    if low[0] in ('tracert', 'traceroute') and len(words) in (2, 3) and not re.fullmatch(r'[\d.]+', words[-1]) \
            and (len(words) == 2 or low[1] == '-n'):
        from . import trace
        try:
            address, name = _resolve(console, words[-1])
        except LookupError:
            return (f'Impossible de résoudre le nom système cible {words[-1]}.' if low[0] == 'tracert'
                    else f'traceroute: bad address \'{words[-1]}\'')
        result = dict(console.trace(address), name=name)
        return trace.text('host', result, command_text, french=windows)
    if low[0] == 'netstat':
        letters = flags(words[1:], 'antulrie' if not windows else 'anoers')
        if 'r' in letters:
            return route_print(console.query('addresses'), console.query('routes')) if windows else \
                route_linux(console.query('routes'))
        if 'e' in letters or (not windows and 'i' in letters):
            return interface_statistics(_guest(console, 'procnet-dev', 'netstat -e'), windows)
        if 's' in letters and windows:
            return protocol_statistics(_guest(console, 'procnet-snmp', 'netstat -s'))
        found = sockets(_guest(console, 'procnet-tcp', 'netstat'), _guest(console, 'procnet-udp', 'netstat'))
        return netstat_windows(found, 'a' in letters, 'o' in letters) if windows else netstat_linux(found, letters)
    if not windows and low[:2] == ['route', '-n'] and len(words) == 2:
        return route_linux(console.query('routes'))
    if not windows:
        if low[0] in ('pathping', 'netsh'):
            return f'{low[0]} : commande Windows ; sur ce PC Linux, traceroute et ip addr / ip route.'
        return None
    if low in (['route', 'print'], ['route', 'print', '-4']):
        return route_print(console.query('addresses'), console.query('routes'))
    if low[0] == 'pathping' and len(words) >= 2:
        return _pathping(console, words, low)
    if low[0] == 'ipconfig' and low[1:] in (['/renew'], ['/release']):
        return _ipconfig_lease(console, low[1] == '/renew')
    if low[0] == 'netsh':
        return _netsh(console, command_text)
    return None


def _pathping(console, words, low):
    queries = 10
    if '-q' in low[1:-1]:
        value = words[low.index('-q') + 1]
        if not value.isdigit() or not 1 <= int(value) <= 50:
            return 'pathping -q : de 1 à 50 requêtes par saut.'
        queries = int(value)
    try:
        address, name = _resolve(console, words[-1])
    except LookupError:
        return f'Impossible de résoudre le nom système cible {words[-1]}.'
    result = console.trace(address)
    hops = [next((p['address'] for p in hop['probes'] if p['address']), None) for hop in result['hops']]
    probes = {}
    for hop in hops:
        if hop and hop not in probes:
            replies = console.ping(hop, count=queries)['replies']
            probes[hop] = [(reply['ok'], reply.get('time_ms')) for reply in replies]
    return pathping(f'{name} [{address}]' if name else address, _own_address(console), hops, probes)


def _ipconfig_lease(console, renew):
    import time
    from .pc_commands import ipconfig
    ports = console.node().get('dhcp_clients') or []
    if not ports:
        return ('Aucun adaptateur n’est configuré pour DHCP ; netsh interface ipv4 set address name="Ethernet" source=dhcp '
                'l’active.')
    for port in ports:
        _guest(console, 'dhcp-renew' if renew else 'dhcp-release', 'ipconfig /renew' if renew else 'ipconfig /release', interface=port)
    for _ in range(40 if renew else 10):  # the lease comes from the server (a router of the lab, or the exit's dnsmasq)
        held = {item['name']: item['addresses'] for item in interfaces(console.query('addresses'))}
        if all(bool(held.get(port)) == renew for port in ports):
            break
        time.sleep(.25)
    return ipconfig(console.name, console.query('addresses'), console.query('routes'), ports, french=getattr(console, 'windows', False))


def _netsh(console, command_text):
    import shlex
    try:
        words = shlex.split(command_text)
    except ValueError:
        return 'Les guillemets de la commande ne sont pas fermés.'
    low = [w.lower() for w in words]
    spec = console.spec_now()
    node = console.node(spec)
    from .guest_services import resolver
    if low[1:4] == ['interface', 'show', 'interface']:
        return netsh_interfaces(console.query('addresses'))
    if low[1:3] in (['interface', 'ipv4'], ['interface', 'ip']) and len(low) >= 5 and low[3] == 'show':
        target = None
        if len(words) > 5:
            target = port_of(netsh_values(words[5:], ['name']).get('name', ''))
            if target is None:
                return 'Le nom de l’interface spécifié n’est pas valide.'
        if low[4] in ('config', 'addresses', 'ipaddresses', 'dnsservers'):
            servers = list(node.get('resolvers') or []) or [s for s in [resolver(spec, node)] if s]
            return netsh_config(console.query('addresses'), console.query('routes'), node.get('dhcp_clients') or [], servers, target,
                                static_dns=bool(node.get('resolvers')))
        if low[4] in ('route', 'routes'):
            return route_print(console.query('addresses'), console.query('routes'))
        if low[4] in ('interfaces', 'interface'):
            return netsh_interfaces(console.query('addresses'))
    if low[1:3] in (['interface', 'ipv4'], ['interface', 'ip']) and len(low) >= 5 and low[3] in ('set', 'add'):
        what = low[4]
        if what in ('address', 'dnsservers', 'dns', 'dnsserver'):
            positional = ['name', 'source', 'address', 'mask', 'gateway'] if what == 'address' else ['name', 'source', 'address']
            values = netsh_values(words[5:], positional)
            port = port_of(values.get('name', ''))
            if port is None or port not in node['interfaces']:
                return 'Le nom de l’interface spécifié n’est pas valide.'
            if what == 'address' and low[3] == 'set':
                return _netsh_address(console, port, values)
            if what != 'address':
                return _netsh_dns(console, values, low[3] == 'add')
    return ('Commandes netsh prises en charge : interface show interface ; interface ipv4 show config|addresses|dnsservers|'
            'route ; interface ipv4 set address name="Ethernet" source=dhcp|static address=… mask=… gateway=… ; '
            'interface ipv4 set|add dnsservers name="Ethernet" source=static|dhcp address=…')


def _netsh_address(console, port, values):
    source = values.get('source', 'static').lower()

    def mutate(node):
        clients = [p for p in node.get('dhcp_clients') or [] if p != port]
        old = node['interfaces'].get(port)
        if old and node.get('gateway') and ipaddress.IPv4Address(node['gateway']) in ipaddress.IPv4Interface(old).network:
            node.pop('gateway')  # the gateway went with the port's former network
        if source == 'dhcp':
            node['interfaces'][port] = ''
            node['dhcp_clients'] = clients + [port]
            return
        if source != 'static' or 'address' not in values or 'mask' not in values:
            raise ValueError('source=static address=<IPv4> mask=<masque> [gateway=<IPv4>], ou source=dhcp.')
        node['interfaces'][port] = str(ipaddress.IPv4Interface(f'{values["address"]}/{values["mask"]}'))
        node['dhcp_clients'] = clients
        if values.get('gateway') and values['gateway'].lower() != 'none':
            node['gateway'] = str(ipaddress.IPv4Address(values['gateway']))
    reply = console.node_change(mutate)
    return reply if reply.startswith('%') else 'Ok.'


def _netsh_dns(console, values, add):
    source = values.get('source', 'static').lower()

    def mutate(node):
        if source == 'dhcp':
            node['resolvers'] = []
            return
        address = values.get('address', '')
        if address.lower() == 'none':
            node['resolvers'] = []
            return
        server = str(ipaddress.IPv4Address(address))
        node['resolvers'] = ([r for r in node.get('resolvers') or [] if r != server] + [server]) if add else [server]
    reply = console.node_change(mutate)
    return reply if reply.startswith('%') else 'Ok.'
