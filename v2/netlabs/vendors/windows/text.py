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
    'pinging_name': 'Envoi d’une requête \'ping\' sur {name} [{address}] avec {size} octets '
                    'de données :',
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
    'tracing_name': 'Détermination de l’itinéraire vers {name} [{address}]\n'
                    'avec un maximum de {hops} sauts :',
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
    'pinging_name': 'Pinging {name} [{address}] with {size} bytes of data:',
    'ping_not_found': 'Ping request could not find host {name}. Please check the name and '
                      'try again.',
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
    'tracing_name': 'Tracing route to {name} [{address}]\nover a maximum of {hops} hops:',
    'tracert_not_found': 'Unable to resolve target system name {name}.',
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
    # ipconfig /renew and /release (a French Windows' wording is not known: see LAB_TEXTS)
    'renew_failed': 'An error occurred while renewing interface {name} : unable to contact '
                    'your DHCP server. Request has timed out.',
    'no_match': 'The operation failed as no adapter is in the state permissible for\n'
                'this operation.',
    'not_dhcp': 'Adapter {name} is not enabled for DHCP.',
    'media_sense': 'No operation can be performed on {name} while it has its media '
                   'disconnected.',
    'zero_address': 'IP Address for adapter {name} has already been released.',
}

TEXTS = {'fr': FRENCH, 'en': ENGLISH}

# ipconfig's labels, copied from real outputs: Windows puts the dots where its translators
# did, not by one rule (« Serveurs DNS. . .  . . . »). A label and its value make a line.
ENGLISH_FIELDS = {
    'host': '   Host Name . . . . . . . . . . . . : ',
    'primary_suffix': '   Primary Dns Suffix  . . . . . . . : ',
    'node_type': '   Node Type . . . . . . . . . . . . : ',
    'routing': '   IP Routing Enabled. . . . . . . . : ',
    'wins': '   WINS Proxy Enabled. . . . . . . . : ',
    'search_list': '   DNS Suffix Search List. . . . . . : ',
    'media': '   Media State . . . . . . . . . . . : ',
    'suffix': '   Connection-specific DNS Suffix  . : ',
    'description': '   Description . . . . . . . . . . . : ',
    'physical': '   Physical Address. . . . . . . . . : ',
    'dhcp': '   DHCP Enabled. . . . . . . . . . . : ',
    'autoconfig': '   Autoconfiguration Enabled . . . . : ',
    'ipv4': '   IPv4 Address. . . . . . . . . . . : ',
    'mask': '   Subnet Mask . . . . . . . . . . . : ',
    'lease_obtained': '   Lease Obtained. . . . . . . . . . : ',
    'lease_expires': '   Lease Expires . . . . . . . . . . : ',
    'gateway': '   Default Gateway . . . . . . . . . : ',
    'dhcp_server': '   DHCP Server . . . . . . . . . . . : ',
    'dns': '   DNS Servers . . . . . . . . . . . : ',
    'netbios': '   NetBIOS over Tcpip. . . . . . . . : ',
}

FRENCH_FIELDS = {
    'host': '   Nom de l’hôte . . . . . . . . . . : ',
    'primary_suffix': '   Suffixe DNS principal . . . . . . : ',
    'node_type': '   Type de noeud. . . . . . . . . .  : ',
    'routing': '   Routage IP activé . . . . . . . . : ',
    'wins': '   Proxy WINS activé . . . . . . . . : ',
    'search_list': '   Liste de recherche du suffixe DNS.: ',
    'media': '   Statut du média. . . . . . . . . . . . : ',
    'suffix': '   Suffixe DNS propre à la connexion. . . : ',
    'description': '   Description. . . . . . . . . . . . . . : ',
    'physical': '   Adresse physique . . . . . . . . . . . : ',
    'dhcp': '   DHCP activé. . . . . . . . . . . . . . : ',
    'autoconfig': '   Configuration automatique activée. . . : ',
    'ipv4': '   Adresse IPv4. . . . . . . . . . . . . .: ',
    'mask': '   Masque de sous-réseau. . . . . . . . . : ',
    'lease_obtained': '   Bail obtenu. . . . . . . . . . . . . . : ',
    'lease_expires': '   Bail expirant. . . . . . . . . . . . . : ',
    'gateway': '   Passerelle par défaut. . . . . . . . . : ',
    'dhcp_server': '   Serveur DHCP . . . . . . . . . . . . . : ',
    'dns': '   Serveurs DNS. . .  . . . . . . . . . . : ',
    'netbios': '   NetBIOS sur Tcpip. . . . . . . . . . . : ',
}
CONTINUATION = ' ' * 39  # a second gateway or DNS server, in both languages


def field(language: str, key: str, value: str = '') -> str:
    """One ipconfig line: the label and its value."""
    labels = ENGLISH_FIELDS if language == 'en' else FRENCH_FIELDS
    return (labels[key] + value).rstrip()


# Dates as ipconfig shows a lease: the long date and time of the PC's region.
DAYS = {'fr': ('lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche'),
        'en': ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday')}
MONTHS = {'fr': ('janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août',
                 'septembre', 'octobre', 'novembre', 'décembre'),
          'en': ('January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
                 'September', 'October', 'November', 'December')}


def long_date(language: str, moment) -> str:
    """« mardi 8 octobre 2024 13:33:44 » or « Monday, December 12, 2022 7:42:31 PM »."""
    day, month = DAYS[language][moment.weekday()], MONTHS[language][moment.month - 1]
    if language == 'fr':
        return f'{day} {moment.day} {month} {moment.year} {moment:%H:%M:%S}'
    hour = moment.hour % 12 or 12
    noon = 'AM' if moment.hour < 12 else 'PM'
    return f'{day}, {month} {moment.day}, {moment.year} {hour}:{moment:%M:%S} {noon}'


# What the lab says, in French whatever the PC's language.
LAB = 'Network LABS : '
UNCHECKED = ' (le message de Windows en français n’est pas vérifié).'
SIMULATED = ('arp -a, cls, exit, hostname, ipconfig [/all | /renew | /release], '
             'nslookup nom [serveur], ping, tracert, ver')
LAB_TEXTS = {
    'not_simulated': '« {program} » n’est pas simulée sur ce PC (commandes simulées : '
                     f'{SIMULATED}).',
    'help': f'commandes simulées sur ce PC : {SIMULATED}.',
    'ipconfig': 'seuls « ipconfig », « ipconfig /all », « ipconfig /renew » et '
                '« ipconfig /release » sont simulés (avec ou sans nom de carte).',
    'arp': 'seul « arp -a » (ou « arp -a adresse ») est simulé.',
    'hostname': '« hostname » affiche seulement le nom du PC ; on le change dans le labo.',
    'ping_usage': 'tapez ping suivi d’une adresse IPv4 ou d’un nom, par exemple '
                  '« ping 192.168.1.1 » (options simulées : -t, -n nombre, -l taille, '
                  '-w délai en ms, -i TTL).',
    'tracert_usage': 'tapez tracert suivi d’une adresse IPv4 ou d’un nom, par exemple '
                     '« tracert 192.168.1.1 » (options simulées : -d, -h sauts, '
                     '-w délai en ms).',
    'ping_not_found': 'la requête Ping n’a pas pu trouver l’hôte {name}' + UNCHECKED,
    'tracert_not_found': 'Windows ne trouve pas l’adresse de {name}' + UNCHECKED,
    'nslookup': 'seul « nslookup nom [serveur] » (ou une adresse IPv4 à la place du nom) est '
                'simulé : ni le mode interactif ni les options.',
    'nslookup_server': 'tapez le serveur DNS en adresse IPv4 (« {word} » n’en est pas une).',
    'nslookup_no_server': 'ce PC n’a pas de serveur DNS (ipconfig /all) ; ce que Windows '
                          'affiche ici n’est pas encore vérifié.',
    'nslookup_rcode': 'le serveur {server} a répondu {code} ; ce que Windows affiche ici '
                      'n’est pas encore vérifié.',
    'nslookup_empty': 'le serveur ne donne aucune adresse pour « {name} » ; ce que Windows '
                      'affiche ici n’est pas encore vérifié.',
    'names_local': 'Windows répond lui-même pour « {name} », avec une adresse IPv6, que ce '
                   'labo ne simule pas : tapez une adresse IPv4.',
    'single_label': 'pour un nom sans point (« {name} ») et sans suffixe DNS, Windows '
                    'utiliserait LLMNR et NetBIOS, que ce labo ne simule pas : tapez un nom '
                    'complet (exemple.com) ou une adresse IPv4.',
    'dns_name': '« {name} » ne tient pas dans une question DNS (lettres sans accent, 63 '
                'caractères au plus entre deux points) ; ce que Windows affiche ici n’est '
                'pas encore vérifié.',
    'not_ipv4': '« {word} » n’est pas une adresse IPv4 (A.B.C.D, de 0 à 255).',
    'option_number': 'l’option -{option} attend un nombre.',
    'option_range': 'l’option -{option} va de {low} à {high}.',
    'option_unknown': 'l’option « {word} » n’est pas simulée.',
    'one_target': 'une seule destination à la fois (« {first} » puis « {second} »).',
    'icmp_code': 'destination inaccessible (ICMP code {code}).',
    'icmp_admin': '{source} refuse ce paquet (liste d’accès : ICMP code 13) ; ce que '
                  'Windows affiche ici n’est pas encore vérifié.',
    'no_route': 'ce PC n’a pas de route vers {target} (passerelle par défaut ?).',
    # what a French Windows prints here is not known (docs/FIDELITY.md)
    'renew_failed': 'aucun serveur DHCP n’a répondu à la carte {name}' + UNCHECKED,
    'no_match': 'aucune carte de ce PC n’est dans un état qui permet cette opération '
                '(adresse fixe, ou nom de carte inconnu)' + UNCHECKED,
    'not_dhcp': 'la carte {name} a une adresse fixe : elle n’utilise pas DHCP' + UNCHECKED,
    'media_sense': 'la carte {name} n’a pas de câble branché : Windows ne fait rien'
                   + UNCHECKED,
    'zero_address': 'la carte {name} n’a pas d’adresse : elle est déjà libérée' + UNCHECKED,
    'apipa': 'aucun serveur DHCP n’a répondu : Windows se donnerait une adresse 169.254.x.x '
             '(APIPA), que ce labo ne simule pas.',
}


def lab_line(key: str, **values) -> str:
    """One sentence of the lab, « Network LABS : » first."""
    return LAB + LAB_TEXTS[key].format(**values)
