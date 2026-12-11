"""What a Windows 11 PC prints, in French (the lab's default) and in English.

docs/FIDELITY.md says where each string was checked. What the lab itself says (a command it
does not simulate) is always in French and starts with « Network LABS : ».
"""

from __future__ import annotations

VERSION = '10.0.22631.2861'  # Windows 11 23H2

FRENCH = {
    'banner': f'Microsoft Windows [version {VERSION}]\n'
              '(c) Microsoft Corporation. Tous droits réservés.',
    'version': f'Microsoft Windows [version {VERSION}]',
    'user': 'Etudiant',
    'unknown': "'{name}' n’est pas reconnu en tant que commande interne\n"
               'ou externe, un programme exécutable ou un fichier de commandes.',
    # ping
    'pinging': 'Envoi d’une requête \'Ping\'  {target} avec {size} octets de données :',
    'reply': 'Réponse de {source} : octets={size} temps{time} TTL={ttl}',
    'time': '={ms} ms',
    'timed_out': 'Délai d’attente de la demande dépassé.',
    'from': 'Réponse de {source} : {message}',
    'net_unreachable': 'Impossible de joindre le réseau de destination.',
    'host_unreachable': 'Impossible de joindre l’hôte de destination.',
    'port_unreachable': 'Impossible de joindre le port de destination.',
    'ttl_expired': 'TTL expiré lors du transit.',
    'general_failure': 'PING : échec de la transmission. Défaillance générale.',
    'statistics': 'Statistiques Ping pour {target}:',
    'packets': '    Paquets : envoyés = {sent}, reçus = {received}, perdus = {lost} '
               '(perte {percent}%),',
    'round_trip': 'Durée approximative des boucles en millisecondes :',
    'times': '    Minimum = {low}ms, Maximum = {high}ms, Moyenne = {average}ms',
    # tracert
    'tracing': 'Détermination de l’itinéraire vers {target} avec un maximum de {hops} sauts.',
    'reports': '{source}  rapports : {message}',
    'trace_complete': 'Itinéraire déterminé.',
    # arp -a
    'interface': 'Interface : {address} --- 0x{index:x}',
    'arp_heads': ('Adresse Internet', 'Adresse physique', 'Type'),
    'dynamic': 'dynamique',
    'static': 'statique',
    'no_arp': 'Aucune entrée ARP trouvée.',
    # ipconfig
    'ip_configuration': 'Configuration IP de Windows',
    'adapter': 'Carte Ethernet {name} :',
    'hybrid': 'Hybride',
    'no': 'Non',
    'yes': 'Oui',
    'enabled': 'Activé',
    'disconnected': 'Média déconnecté',
    'preferred': '(préféré)',
}

ENGLISH = {
    'banner': f'Microsoft Windows [Version {VERSION}]\n'
              '(c) Microsoft Corporation. All rights reserved.',
    'version': f'Microsoft Windows [Version {VERSION}]',
    'user': 'Student',
    'unknown': "'{name}' is not recognized as an internal or external command,\n"
               'operable program or batch file.',
    'pinging': 'Pinging {target} with {size} bytes of data:',
    'reply': 'Reply from {source}: bytes={size} time{time} TTL={ttl}',
    'time': '={ms}ms',
    'timed_out': 'Request timed out.',
    'from': 'Reply from {source}: {message}',
    'net_unreachable': 'Destination net unreachable.',
    'host_unreachable': 'Destination host unreachable.',
    'port_unreachable': 'Destination port unreachable.',
    'ttl_expired': 'TTL expired in transit.',
    'general_failure': 'PING: transmit failed. General failure.',
    'statistics': 'Ping statistics for {target}:',
    'packets': '    Packets: Sent = {sent}, Received = {received}, Lost = {lost} '
               '({percent}% loss),',
    'round_trip': 'Approximate round trip times in milli-seconds:',
    'times': '    Minimum = {low}ms, Maximum = {high}ms, Average = {average}ms',
    'tracing': 'Tracing route to {target} over a maximum of {hops} hops',
    'reports': '{source}  reports: {message}',
    'trace_complete': 'Trace complete.',
    'interface': 'Interface: {address} --- 0x{index:x}',
    'arp_heads': ('Internet Address', 'Physical Address', 'Type'),
    'dynamic': 'dynamic',
    'static': 'static',
    'no_arp': 'No ARP Entries Found.',
    'ip_configuration': 'Windows IP Configuration',
    'adapter': 'Ethernet adapter {name}:',
    'hybrid': 'Hybrid',
    'no': 'No',
    'yes': 'Yes',
    'enabled': 'Enabled',
    'disconnected': 'Media disconnected',
    'preferred': '(Preferred)',
}

TEXTS = {'fr': FRENCH, 'en': ENGLISH}

# ipconfig's labels. The English ones are written out: Windows puts the dots on odd columns,
# except after the two « Suffix » labels. The French ones follow one rule (see `field`).
ENGLISH_FIELDS = {
    'host': '   Host Name . . . . . . . . . . . . : ',
    'primary_suffix': '   Primary Dns Suffix  . . . . . . . : ',
    'node_type': '   Node Type . . . . . . . . . . . . : ',
    'routing': '   IP Routing Enabled. . . . . . . . : ',
    'wins': '   WINS Proxy Enabled. . . . . . . . : ',
    'media': '   Media State . . . . . . . . . . . : ',
    'suffix': '   Connection-specific DNS Suffix  . : ',
    'description': '   Description . . . . . . . . . . . : ',
    'physical': '   Physical Address. . . . . . . . . : ',
    'dhcp': '   DHCP Enabled. . . . . . . . . . . : ',
    'autoconfig': '   Autoconfiguration Enabled . . . . : ',
    'ipv4': '   IPv4 Address. . . . . . . . . . . : ',
    'mask': '   Subnet Mask . . . . . . . . . . . : ',
    'gateway': '   Default Gateway . . . . . . . . . : ',
    'dns': '   DNS Servers . . . . . . . . . . . : ',
    'netbios': '   NetBIOS over Tcpip. . . . . . . . : ',
}

FRENCH_LABELS = {
    'host': 'Nom de l’hôte',
    'primary_suffix': 'Suffixe DNS principal',
    'node_type': 'Type de noeud',
    'routing': 'Routage IP activé',
    'wins': 'Proxy WINS activé',
    'media': 'Statut du média',
    'suffix': 'Suffixe DNS propre à la connexion',
    'description': 'Description',
    'physical': 'Adresse physique',
    'dhcp': 'DHCP activé',
    'autoconfig': 'Configuration automatique activée',
    'ipv4': 'Adresse IPv4',
    'mask': 'Masque de sous-réseau',
    'gateway': 'Passerelle par défaut',
    'dns': 'Serveurs DNS',
    'netbios': 'NetBIOS sur Tcpip',
}
COMPUTER_FIELDS = ('host', 'primary_suffix', 'node_type', 'routing', 'wins')


def field(language: str, key: str, value: str) -> str:
    """One ipconfig line. In French the dots and spaces alternate from the end of the label up
    to the colon, on column 42 for a card's lines and 37 for the computer's."""
    if language == 'en':
        return (ENGLISH_FIELDS[key] + value).rstrip()
    line, dot = '   ' + FRENCH_LABELS[key], True
    width = 37 if key in COMPUTER_FIELDS else 42
    while len(line) < width:
        line, dot = line + ('.' if dot else ' '), not dot
    return f'{line}: {value}'.rstrip()


# What the lab says, in French whatever the PC's language.
LAB = 'Network LABS : '
SIMULATED = 'arp -a, cls, exit, hostname, ipconfig [/all], ping, tracert, ver'
LAB_TEXTS = {
    'not_simulated': '« {program} » n’est pas simulée sur ce PC (commandes simulées : '
                     f'{SIMULATED}).',
    'help': f'commandes simulées sur ce PC : {SIMULATED}.',
    'ipconfig': 'seuls « ipconfig » et « ipconfig /all » sont simulés.',
    'arp': 'seul « arp -a » (ou « arp -a adresse ») est simulé.',
    'hostname': '« hostname » affiche seulement le nom du PC ; on le change dans le labo.',
    'ping_usage': 'tapez ping suivi d’une adresse IPv4, par exemple « ping 192.168.1.1 » '
                  '(options simulées : -t, -n nombre, -l taille, -w délai en ms, -i TTL).',
    'tracert_usage': 'tapez tracert suivi d’une adresse IPv4, par exemple '
                     '« tracert 192.168.1.1 » (options simulées : -d, -h sauts, -w délai en ms).',
    'names': 'la résolution de noms n’est pas simulée : tapez une adresse IPv4 (A.B.C.D).',
    'not_ipv4': '« {word} » n’est pas une adresse IPv4 (A.B.C.D, de 0 à 255).',
    'option_number': 'l’option -{option} attend un nombre.',
    'option_range': 'l’option -{option} va de {low} à {high}.',
    'option_unknown': 'l’option « {word} » n’est pas simulée.',
    'one_target': 'une seule destination à la fois (« {first} » puis « {second} »).',
    'icmp_code': 'destination inaccessible (ICMP code {code}).',
    'no_route': 'ce PC n’a pas de route vers {target} (passerelle par défaut ?).',
}


def lab_line(key: str, **values) -> str:
    """One sentence of the lab, « Network LABS : » first."""
    return LAB + LAB_TEXTS[key].format(**values)
