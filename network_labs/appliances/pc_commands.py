"""A PC's Windows-style commands, as Packet Tracer's PCs answer them: ipconfig, ipconfig /all, arp -a.

The PC is a Linux micro-VM; these read its real state (« ip addr », « ip route », « ip neigh » through the guest agent,
or the project's model while the lab is stopped) and print it the way a Windows PC does: in English as Packet Tracer's
PCs (a Linux PC), in French as a French Windows (a Windows PC model, whose ping, tracert and route print are French too).
"""
import ipaddress
import re



def interfaces(addresses_text):
    """[{'name', 'up', 'mac', 'addresses'}] from « ip addr » output (BusyBox or the project's model)."""
    found, current = [], None
    for line in addresses_text.splitlines():
        header = re.match(r'^\d+: ([^:@]+)(?:@[^:]+)?: <([^>]*)>', line)
        if header:
            current = {'name': header[1], 'up': 'UP' in header[2].split(','), 'mac': None, 'addresses': []}
            if current['name'] != 'lo':
                found.append(current)
            continue
        words = line.split()
        if current is None:
            continue
        if words[:1] == ['link/ether'] and len(words) > 1:
            current['mac'] = words[1]
        elif words[:1] == ['inet'] and len(words) > 1:
            current['addresses'].append(ipaddress.IPv4Interface(words[1]))
    return found


def gateway(routes_text, port):
    for line in routes_text.splitlines():
        words = line.split()
        if words[:2] == ['default', 'via'] and 'dev' in words and words[words.index('dev') + 1] == port:
            return words[2]
    return None


def _field(label, value):
    """« IPv4 Address. . . . . . . . . . . : value »: dots on fixed odd columns up to the colon, as Windows writes."""
    line = '   ' + label
    while len(line) < 36:
        line += '.' if len(line) % 2 else ' '
    return f'{line} : {value}'.rstrip()


def _windows_mac(mac):
    return mac.upper().replace(':', '-') if mac else None


def _adapter(port):
    """« Ethernet », « Ethernet 2 »… the name Windows (and netsh) gives the PC's ports."""
    number = int(port[3:]) if port.startswith('eth') and port[3:].isdigit() else 0
    return 'Ethernet' if number == 0 else f'Ethernet {number + 1}'


def _champ(label, value, width=42):
    """« Adresse IPv4. . . . . . . . . . . . . .: valeur »: the French ipconfig's labels, dots and spaces in turn from the
    label's end, the colon on one column (42 for a card's lines, 37 for the computer's, as Windows writes them)."""
    line, dot = '   ' + label, True
    while len(line) < width:
        line, dot = line + ('.' if dot else ' '), not dot
    return f'{line}: {value}'.rstrip()


def ipconfig_french(name, addresses_text, routes_text, dhcp_ports=(), full=False):
    """ipconfig [/all] as a French Windows 10/11 prints it."""
    lines = ['', 'Configuration IP de Windows', '']
    if full:
        lines += [_champ('Nom de l’hôte', name, 37), _champ('Suffixe DNS principal', '', 37), _champ('Type de noeud', 'Hybride', 37),
                  _champ('Routage IP activé', 'Non', 37), _champ('Proxy WINS activé', 'Non', 37)]
    for interface in interfaces(addresses_text):
        lines += ['', f'Carte Ethernet {_adapter(interface["name"])} :', '']
        if not interface['up']:
            lines += [_champ('Statut du média', 'Média déconnecté'), _champ('Suffixe DNS propre à la connexion', '')]
            continue
        lines.append(_champ('Suffixe DNS propre à la connexion', ''))
        dhcp = interface['name'] in dhcp_ports
        if full:
            lines.append(_champ('Description', 'Network LABS micro-VM (virtio)'))
            if interface['mac']:
                lines.append(_champ('Adresse physique', _windows_mac(interface['mac'])))
            lines += [_champ('DHCP activé', 'Oui' if dhcp else 'Non'), _champ('Configuration automatique activée', 'Oui')]
        address = interface['addresses'][0] if interface['addresses'] else None
        if address is None and dhcp:
            lines.append(_champ('Adresse IPv4 de configuration automatique', '169.254.0.1(préféré)' if full else '169.254.0.1'))
            lines.append(_champ('Masque de sous-réseau', '255.255.0.0'))
        else:
            lines += [_champ('Adresse IPv4', (str(address.ip) if address else '0.0.0.0') + ('(préféré)' if full and address else '')),
                      _champ('Masque de sous-réseau', str(address.netmask) if address else '0.0.0.0')]
        lines.append(_champ('Passerelle par défaut', gateway(routes_text, interface['name']) or ''))
        if full:
            lines.append(_champ('NetBIOS sur Tcpip', 'Activé'))
    return '\n'.join(lines)


def ipconfig(name, addresses_text, routes_text, dhcp_ports=(), full=False, french=False):
    if french:
        return ipconfig_french(name, addresses_text, routes_text, dhcp_ports, full)
    lines = ['', 'Windows IP Configuration', '']
    if full:
        lines += [_field('Host Name', name), _field('Primary Dns Suffix', ''), _field('Node Type', 'Hybrid'),
                  _field('IP Routing Enabled', 'No'), '']
    for interface in interfaces(addresses_text):
        lines += ['', f'Ethernet adapter {interface["name"]}:', '']
        if not interface['up']:
            lines += [_field('Media State', 'Media disconnected'), _field('Connection-specific DNS Suffix', '')]
            continue
        lines.append(_field('Connection-specific DNS Suffix', ''))
        if full:
            lines.append(_field('Description', 'Network LABS micro-VM (virtio)'))
            if interface['mac']:
                lines.append(_field('Physical Address', _windows_mac(interface['mac'])))
            dhcp = interface['name'] in dhcp_ports
            lines += [_field('DHCP Enabled', 'Yes' if dhcp else 'No'), _field('Autoconfiguration Enabled', 'Yes')]
        address = interface['addresses'][0] if interface['addresses'] else None
        lines += [_field('IPv4 Address', (str(address.ip) if address else '0.0.0.0') + ('(Preferred)' if full and address else '')),
                  _field('Subnet Mask', str(address.netmask) if address else '0.0.0.0'),
                  _field('Default Gateway', gateway(routes_text, interface['name']) or '')]
    return '\n'.join(lines)


def neighbors(neighbors_text):
    """[{'address', 'port', 'mac', 'state'}] from « ip neigh » output; incomplete entries (no MAC) left out."""
    found = []
    for line in neighbors_text.splitlines():
        words = line.split()
        if len(words) >= 5 and 'lladdr' in words and 'dev' in words:
            found.append({'address': words[0], 'port': words[words.index('dev') + 1], 'mac': words[words.index('lladdr') + 1],
                          'state': words[-1]})
    return found


def arp(neighbors_text, addresses_text, french=False):
    """arp -a: English as Packet Tracer's PCs, French as a French Windows (FRENCH)."""
    empty = 'Aucune entrée ARP trouvée.' if french else 'No ARP Entries Found.'
    entries = neighbors(neighbors_text)
    if not entries:
        return empty
    heads = ('Interface : ', 'Adresse Internet', 'Adresse physique', 'statique', 'dynamique') if french else \
        ('Interface: ', 'Internet Address', 'Physical Address', 'static', 'dynamic')
    lines = []
    for index, interface in enumerate(interfaces(addresses_text), 2):
        mine = [e for e in entries if e['port'] == interface['name']]
        if not mine or not interface['addresses']:
            continue
        lines += ['', f'{heads[0]}{interface["addresses"][0].ip} --- 0x{index:x}', f'  {heads[1]:<22}{heads[2]:<22}Type']
        lines += [f'  {e["address"]:<22}{_windows_mac(e["mac"]):<22}{heads[3] if e["state"] == "PERMANENT" else heads[4]}'
                  for e in mine]
    return '\n'.join(lines) if lines else empty
