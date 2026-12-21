"""What the lab's windows say, in French.

Errors come from the layers below as a code and values (LabError, ProjectError); this
module words them. What a device prints is not here: it is in its system's text.py.
"""

from __future__ import annotations

ERRORS = {
    # changes the lab refuses
    'unknown-model': 'Modèle inconnu : « {model} ».',
    'name-taken': 'Le nom « {name} » est déjà pris.',
    'name-empty': 'Un équipement doit avoir un nom.',
    'same-device': 'Un câble relie deux équipements différents.',
    'port-taken': 'Le port {port} de {device} a déjà un câble.',
    'mac-taken': '« {name} » : ses adresses MAC sont déjà utilisées dans le labo.',
    'mac-count': '« {name} » : ce modèle a {count} adresses MAC.',
    # a project file that cannot be opened
    'unreadable': 'Impossible de lire le fichier « {path} ».',
    'not-a-project': 'Ce fichier n’est pas un projet Network LABS 2.',
    'bad-json': 'Le fichier est abîmé (JSON invalide à la ligne {line}).',
    'too-new': 'Ce projet vient d’une version plus récente de Network LABS (format {version}).',
    'bad-field': 'Le fichier est abîmé : « {field} » doit être une liste.',
    'bad-device': 'Équipement n° {number} : la valeur « {field} » manque ou n’est pas valable.',
    'bad-macs': '« {name} » : adresses MAC illisibles.',
    'bad-language': '« {name} » : langue de Windows inconnue (« {language} »).',
    'bad-vlans': '« {name} » : liste de VLAN illisible.',
    'bad-pc-address': '« {name} » : adresse IPv4, passerelle ou serveur DNS impossible.',
    'bad-internet-address': '« {name} » : adresse IPv4 impossible.',
    'bad-link': 'Câble n° {number} : il faut un équipement et un port à chaque bout.',
    'link-device': 'Câble n° {number} : l’équipement « {name} » n’existe pas.',
    'link-port': 'Câble n° {number} : « {name} » n’a pas de port « {port} ».',
    'bad-ios': '« {name} » : configuration IOS illisible.',
    'bad-fortios': '« {name} » : configuration FortiOS illisible.',
    'bad-windows': '« {name} » : réglages Windows illisibles.',
    'bad-linux': '« {name} » : réglages Ubuntu illisibles.',
}

REFUSED = '« {name} » : son système a refusé la ligne « {line} » en démarrant.'


def error_text(error) -> str:
    """The French sentence for a LabError or a ProjectError."""
    return ERRORS[error.code].format(**error.data)


# ---- the device windows ----

WINDOW_TITLE = '{name} – {model}'
TABS = {'cli': 'CLI', 'config': 'Configuration', 'ip': 'Configuration IP',
        'cmd': 'Invite de commandes', 'internet': 'Internet', 'linux': 'Réglages',
        'terminal': 'Terminal'}
CMD_CLOSED = 'L’invite de commandes est fermée (commande exit).'
CMD_OPEN = 'Ouvrir l’invite de commandes'
TERMINAL_CLOSED = 'La session est fermée (exit, logout ou Ctrl+D).'
TERMINAL_OPEN = 'Ouvrir une session'
ABORT_HINT = {'ios': 'Interrompre un ping ou un traceroute : Ctrl+Maj+6, puis X\n'
                     'À « --More-- » : Espace = écran suivant, Entrée = ligne suivante, '
                     'autre touche = arrêter',
              'fortios': 'Interrompre un ping, un traceroute ou le sniffer : Ctrl+C\n'
                         'À « --More-- » : Entrée = ligne suivante, Q = arrêter, '
                         'autre touche = écran suivant',
              'windows': 'Interrompre une commande : Ctrl+C',
              'bash': 'Interrompre une commande : Ctrl+C. Flèche haut : l’historique du shell'}

PC = {
    'heading': 'Paramètres IP de {name}',
    'note': 'Comme dans Windows : Propriétés de Protocole Internet version 4 (TCP/IPv4).',
    'automatic': 'Obtenir une adresse IP automatiquement',
    'manual': 'Utiliser l’adresse IP suivante :',
    'address': 'Adresse IP :',
    'mask': 'Masque de sous-réseau :',
    'gateway': 'Passerelle par défaut :',
    'dns': 'Serveur DNS préféré :',
    'apply': 'Appliquer',
    'applied': 'Paramètres appliqués.',
    'applied_dhcp': 'Paramètres appliqués : le PC demande son adresse, sa passerelle et son '
                    'serveur DNS à un serveur DHCP. Dans l’invite de commandes, « ipconfig /all » '
                    'montre ce qu’il a reçu.',
    'mac': 'Adresse physique : {mac}',
    'language': 'Langue de Windows :',
    'fr': 'Français',
    'en': 'English',
}

PC_ERRORS = {
    'address': 'Network LABS : « {value} » n’est pas une adresse IPv4.',
    'mask': 'Network LABS : « {value} » n’est pas un masque de sous-réseau '
            '(exemple : 255.255.255.0).',
    'mask-missing': 'Network LABS : indiquez aussi le masque de sous-réseau.',
    'gateway': 'Network LABS : passerelle « {value} » : ce n’est pas une adresse IPv4.',
    'dns': 'Network LABS : serveur DNS « {value} » : ce n’est pas une adresse IPv4.',
    'not-unicast': 'Network LABS : {address} ne peut pas être l’adresse d’un PC.',
    'network-or-broadcast': 'Network LABS : {address} est l’adresse du réseau ou de diffusion '
                            'de {network}, pas celle d’un PC.',
    'gateway-is-self': 'Network LABS : la passerelle ne peut pas être l’adresse du PC lui-même.',
    'gateway-outside': 'Paramètres appliqués. Attention : la passerelle {gateway} n’est pas '
                       'dans le réseau {network} ; le PC ne pourra pas la joindre.',
}

LINUX = {
    'heading': 'Réglages de {name}',
    'note': 'Ce que netplan donne à systemd-networkd pour la carte enp1s0 : le serveur les '
            'applique tout de suite. Dans le terminal, « ip a » et « ip r » montrent le '
            'résultat ; ce que « ip » change est perdu à l’ouverture du projet, comme après '
            'un redémarrage.',
    'dhcp': 'Automatique (DHCP)',
    'manual': 'Manuelle',
    'address': 'Adresse et préfixe :',
    'gateway': 'Passerelle :',
    'dns': 'Serveur DNS :',
    'apply': 'Appliquer',
    'applied': 'Réglages appliqués.',
    'applied_dhcp': 'Réglages appliqués : le serveur demande son adresse à un serveur DHCP '
                    '(« ip a » la montre, « dynamic »).',
    'account': 'Compte',
    'user': 'Utilisateur :',
    'password': 'Nouveau mot de passe :',
    'password_note': 'Laissé vide, le mot de passe ne change pas (au départ : ubuntu).',
    'account_apply': 'Changer le compte',
    'account_applied': 'Compte changé : la session du terminal recommence avec {user}.',
    'mac': 'Adresse MAC de enp1s0 : {mac}',
}

LINUX_ERRORS = {
    'address': 'Network LABS : « {value} » : il faut une adresse IPv4 et son préfixe '
               '(exemple : 192.168.1.10/24).',
    'gateway': 'Network LABS : passerelle « {value} » : ce n’est pas une adresse IPv4.',
    'dns': 'Network LABS : serveur DNS « {value} » : ce n’est pas une adresse IPv4.',
    'not-unicast': 'Network LABS : {address} ne peut pas être l’adresse du serveur.',
    'network-or-broadcast': 'Network LABS : {address} est l’adresse du réseau ou de diffusion '
                            'de {network}, pas celle du serveur.',
    'gateway-outside': 'Réglages appliqués. Attention : la passerelle {gateway} n’est pas '
                       'dans le réseau {network} ; networkd n’ajoute pas la route par défaut.',
    'user': 'Network LABS : nom d’utilisateur refusé : une lettre minuscule, puis des '
            'minuscules, des chiffres, « - » ou « _ » (32 caractères au plus), et pas root.',
}

INTERNET = {
    'heading': '{name} : le vrai Internet',
    'note': 'Ce nuage est le routeur du fournisseur d’accès. Un ping ou un traceroute qu’il '
            'reçoit pour une adresse publique part vraiment sur Internet depuis cet ordinateur, '
            'avec le TTL qui lui reste, et la réponse revient dans le labo après le temps réel '
            'qu’elle a mis. Les adresses privées ne passent pas : le routeur relié au nuage '
            'doit les traduire (NAT).',
    'address': 'Adresse IP :',
    'mask': 'Masque de sous-réseau :',
    'apply': 'Appliquer',
    'applied': 'Adresse appliquée.',
    'not-unicast': 'Network LABS : {address} ne peut pas être l’adresse d’un routeur.',
    'network-or-broadcast': 'Network LABS : {address} est l’adresse du réseau ou de diffusion '
                            'de {network}.',
    'real': 'Connexion réelle',
    'online': 'Cet ordinateur peut envoyer de vrais pings ({prober}). Ils sortent sur Internet '
              's’il y est connecté.',
    'udp-as-echo': 'Les sondes UDP de traceroute (routeurs IOS) partent comme des pings, avec '
                   'le même TTL.',
    'offline': 'Cet ordinateur ne peut pas envoyer de vrais pings : {reason}',
    'linux': 'Sous Linux, les « ping sockets » le permettent sans droits d’administrateur : '
             'sudo sysctl -w net.ipv4.ping_group_range="0 2147483647"',
    'router': 'Sur le routeur relié au nuage (exemple : le nuage sur GigabitEthernet0/1, le '
              'LAN 192.168.1.0/24 sur GigabitEthernet0/0)',
    'commands': 'enable\n'
                'configure terminal\n'
                'interface GigabitEthernet0/1\n'
                ' ip address {router} {mask}\n'
                ' ip nat outside\n'
                ' no shutdown\n'
                'interface GigabitEthernet0/0\n'
                ' ip nat inside\n'
                'exit\n'
                'ip route 0.0.0.0 0.0.0.0 {node}\n'
                'access-list 1 permit 192.168.1.0 0.0.0.255\n'
                'ip nat inside source list 1 interface GigabitEthernet0/1 overload\n'
                'end',
}

IOS = {
    'commands': 'Commandes IOS équivalentes',
    'general': 'Général',
    'hostname': 'Nom d’hôte :',
    'apply': 'Appliquer',
    'save': 'Enregistrer la configuration (write memory)',
    'interface_title': 'Interface',
    'interface': 'Interface :',
    'address': 'Adresse IP :',
    'mask': 'Masque :',
    'description': 'Description :',
    'enabled': 'Port activé (no shutdown)',
    'state': 'État : {state}',
    'states': {'up': 'actif (câble branché)', 'down': 'inactif (pas de liaison)',
               'admin': 'désactivé (shutdown)'},
    'port_title': 'Port',
    'port': 'Port :',
    'mode': 'Mode :',
    'modes': {'access': 'accès (access)', 'trunk': 'trunk', 'dynamic auto': 'dynamic auto',
              'dynamic desirable': 'dynamic desirable'},
    'access_vlan': 'VLAN d’accès :',
    'vlans_title': 'VLAN',
    'vlan_number': 'Numéro :',
    'vlan_name': 'Nom :',
    'add_vlan': 'Créer / renommer',
    'remove_vlan': 'Supprimer le VLAN choisi',
    'management_title': 'Gestion (Vlan1)',
    'default_gateway': 'Passerelle par défaut :',
    'routes_title': 'Routes statiques',
    'network': 'Réseau :',
    'next_hop': 'Saut suivant :',
    'add_route': 'Ajouter',
    'remove_route': 'Supprimer la route choisie',
}


# ---- the main window ----

APP = 'Network LABS 2'
UNTITLED = 'Sans titre'
TITLE = '{name}{star} – Network LABS 2'
FILE_TYPE = 'Projets Network LABS'

MENUS = {
    'file': 'Fichier',
    'new': 'Nouveau',
    'open': 'Ouvrir…',
    'samples': 'Labs d’exemple',
    'save': 'Enregistrer',
    'save_as': 'Enregistrer sous…',
    'quit': 'Quitter',
    'view': 'Affichage',
    'dark': 'Thème sombre',
    'ports': 'Noms des ports',
    'addresses': 'Adresses IP des PC',
    'help': 'Aide',
    'about': 'À propos',
}

ABOUT = ('Network LABS 2 – version {version}\n\n'
         'Un simulateur de réseau pour apprendre : routeurs et switches Cisco IOS, '
         'pare-feu FortiGate, PC Windows, trames suivies une par une.\n\n'
         'Licence GPL-3.0 ou ultérieure.')

BRAND = 'Network LABS'
TOOLS = {'select': 'Sélection', 'cable': 'Câble', 'realtime': 'Temps réel',
         'simulation': 'Simulation', 'badge': 'V2'}
BUTTONS = {'open': 'Ouvrir…', 'save': 'Enregistrer'}
PALETTE = 'Équipements'
MODEL_LABELS = {'cisco-2911': 'Routeur\nCisco 2911', 'cisco-csr1000v': 'Routeur\nCisco CSR1000V',
                'cisco-2960': 'Switch\nCatalyst 2960', 'fortigate-vm': 'Pare-feu\nFortiGate-VM',
                'pc': 'PC', 'server': 'Serveur', 'ubuntu-server': 'Serveur\nUbuntu',
                'internet': 'Internet'}
NOTES_TAB = 'Consignes'
INSPECTOR = {
    'tab': 'Équipement',
    'empty': 'Cliquez sur un équipement du schéma : ses interfaces, leur câble et leur adresse '
             's’affichent ici.',
    'console': 'Console', 'settings': 'Configuration', 'interfaces': 'INTERFACES',
    'up': 'actif', 'down': 'inactif', 'free': 'sans câble',
    'other': '1 autre port sans câble', 'others': '{count} autres ports sans câble',
    'systems': {'ios': 'Cisco IOS', 'fortios': 'FortiOS', 'windows': 'Windows',
                'linux': 'Ubuntu', 'none': 'Internet réel'},
}
SIMULATION_TAB = 'Simulation'

HINTS = {
    'empty': 'Pour commencer, choisissez un équipement à gauche, puis cliquez sur le schéma.',
    'place': 'Cliquez sur le schéma pour poser : {model}. Échap pour annuler.',
    'cable-first': 'Câble : cliquez sur le premier équipement et choisissez son port. '
                   'Échap pour annuler.',
    'cable-second': 'Câble : cliquez sur le second équipement ({device} {port} est choisi). '
                    'Échap pour annuler.',
    'no-cable': 'Reliez les équipements : outil Câble, puis cliquez sur deux équipements.',
    'ready': 'Double-cliquez sur un équipement pour le configurer. Clic droit : '
             'renommer, supprimer.',
    'simulation': 'Simulation : lancez un ping depuis un équipement, puis cliquez '
                  'sur « Suivant ».',
}
CLOCK = 'Temps du labo : {time} s'

SCHEMA = {
    'taken': '{port}  →  {device} {other}',
    'open': 'Ouvrir',
    'rename': 'Renommer…',
    'delete': 'Supprimer',
    'unplug': 'Débrancher le câble',
}

DIALOGS = {
    'save_changes': 'Enregistrer les modifications de « {name} » ?',
    'open': 'Ouvrir un projet',
    'save': 'Enregistrer le projet',
    'save_failed': 'Impossible d’enregistrer « {path} » :\n{reason}',
    'rename': 'Renommer',
    'rename_prompt': 'Nouveau nom de {name} :',
    'delete': 'Supprimer {name} et ses câbles ?',
    'refused': 'Lignes refusées à l’ouverture',
    'error': 'Network LABS',
    'crash': 'Une erreur inattendue s’est produite dans Network LABS (ce n’est pas une '
             'réponse de l’équipement). Enregistrez votre projet sous un autre nom.\n\n'
             'Pour la signaler, copiez ces lignes (Ctrl+C sous Windows) :\n\n{details}',
}

SIMULATION = {
    'step': 'Suivant',
    'play': 'Lecture',
    'pause': 'Pause',
    'clear': 'Effacer la liste',
    'capture': 'Enregistrer (.pcap)',
    'capture_title': 'Enregistrer les trames de la liste',
    'capture_type': 'Capture Wireshark',
    'captured': 'Capture enregistrée : {count} trames, que Wireshark ouvre.',
    'nothing_captured': 'Aucune trame à enregistrer : lancez d’abord un ping.',
    'show': 'Afficher :',
    'details': 'Détails',
    'pick': 'Cliquez sur une trame de la liste pour voir ses en-têtes.',
    'off': 'Le labo est en temps réel. Passez en mode Simulation (en haut à droite) pour '
           'suivre les trames une par une.',
    'idle': 'Rien à simuler pour l’instant : lancez un ping depuis un PC ou un routeur.',
    'done': 'Plus rien ne circule : toutes les trames sont arrivées.',
    'internet': 'En attente de la réponse du vrai Internet…',
}


def summary(devices: int, links: int) -> str:
    """'3 équipements · 2 liaisons': the size of a lab (French plurals start at 2)."""
    return (f'{devices} équipement{"s" if devices > 1 else ""} · '
            f'{links} liaison{"s" if links > 1 else ""}')
