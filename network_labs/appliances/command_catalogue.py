"""The commands each node's terminal accepts, as a catalogue to browse: syntax, what it does, an example.

One catalogue per vendor syntax (Cisco IOS, Arista EOS, Huawei VRP, Junos, PAN-OS, FortiOS, RouterOS) and one for
the BusyBox shell of hosts and generic Linux nodes. Each entry says in which mode it is typed, for which roles it
exists (router, switch, firewall), and gives an example written with the node's own port names. The tests run every
example through the same parser the terminal uses, and every show command through the same show code, so the
catalogue lists only what really works.

Entry: (topic, mode, syntax, help, example lines, roles). Roles: 'R' router, 'S' switch, 'F' firewall.
Example lines use {p0}, {p1}, {p2}: the node's first ports as its vendor names them, and {name}: the node's name.
"""
import ipaddress
import re

from . import ios_store, vendor_config, vendor_show

ROUTER, SWITCH, FIREWALL = 'R', 'S', 'F'
ALL = 'RSF'

# How each mode is reached, shown above the commands of that mode.
MODES = {
    'ios': {'exec': 'au démarrage (R1>) ; « enable » donne R1#', 'config': 'configure terminal (depuis R1#)',
            'config-if': 'interface PORT (depuis config)', 'config-subif': 'interface PORT.N (depuis config)',
            'config-router': 'router ospf N ou router bgp AS (depuis config)',
            'config-ext-nacl': 'ip access-list extended NOM (depuis config)', 'dhcp-config': 'ip dhcp pool NOM (depuis config)',
            'config-line': 'line con 0 ou line vty 0 4 (depuis config)', 'config-rip': 'router rip (depuis config)',
            'config-eigrp': 'router eigrp AS (depuis config)', 'config-vlan': 'vlan N (depuis config, sur un switch)'},
    'vrp': {'user': 'au démarrage (<R1>)', 'system': 'system-view (depuis <R1>)', 'interface': 'interface PORT (depuis system)',
            'ospf': 'ospf N (depuis system)', 'ospf-area': 'area 0 (depuis ospf)', 'bgp': 'bgp AS (depuis system)',
            'bgp-af-ipv4': 'ipv4-family unicast (depuis bgp)', 'acl-basic': 'acl number 2000 (depuis system)',
            'acl-adv': 'acl number 3000 ou acl name NOM advance (depuis system)', 'ip-pool': 'ip pool NOM (depuis system)',
            'rip': 'rip 1 (depuis system)', 'ui': 'user-interface vty 0 4 (depuis system)', 'aaa': 'aaa (depuis system)',
            'vlan': 'vlan N (depuis system, sur un switch)'},
    'junos': {'operational': 'au démarrage (admin@R1>)', 'configuration': 'configure (puis commit pour appliquer)'},
    'panos': {'operational': 'au démarrage (admin@FW1>)', 'configuration': 'configure (puis commit pour appliquer)'},
    'fortios': {'exec': 'au démarrage (FW1 #)', 'config': 'config SECTION … end (appliqué à « end »)'},
    'routeros': {'exec': 'au démarrage ([admin@R1] >)', 'config': 'chaque ligne /menu … est appliquée aussitôt'},
    'shell': {'shell': 'au démarrage (root@VM1:~#)'},
}
MODES['eos'] = MODES['ios']

_IOS_COMMON = [
    ('Modes', 'exec', 'enable', 'Passer en mode privilégié (R1#).', ['enable'], ALL),
    ('Modes', 'exec', 'disable', 'Revenir au mode utilisateur (R1>).', ['disable'], ALL),
    ('Modes', 'exec', 'configure terminal', 'Entrer en configuration (depuis R1#). Les lignes sont appliquées au nœud en marche à « end ».',
     ['configure terminal'], ALL),
    ('Modes', 'config', 'end', 'Quitter la configuration et appliquer les lignes tapées au nœud en marche.', ['end'], ALL),
    ('Modes', 'config', 'exit', 'Sortir du sous-mode (interface, router, …) vers config.', ['exit'], ALL),
    ('Vérification', 'exec', 'show running-config', 'La configuration courante, dans la syntaxe du constructeur.',
     ['show running-config'], ALL),
    ('Vérification', 'exec', 'show running-config interface PORT', 'La configuration courante d’une seule interface.',
     ['show running-config interface {p0}'], ALL),
    ('Vérification', 'exec', 'show ip interface brief', 'Les ports, leur adresse et leur état, lus dans la micro-VM.',
     ['show ip interface brief'], ALL),
    ('Vérification', 'exec', 'show ip route', 'La table de routage réelle (C, L, S, O, B).', ['show ip route'], ALL),
    ('Vérification', 'exec', 'ping A.B.C.D', 'Envoyer 5 échos ICMP depuis ce nœud (!!!!! = réponses).', ['ping {gw}'], ALL),
    ('Vérification', 'exec', 'traceroute A.B.C.D', 'Le chemin jusqu’à la destination, routeur par routeur (sondes réelles '
     'depuis la micro-VM).', ['traceroute {gw}'], ALL),
    ('Accès distant', 'exec', 'telnet A.B.C.D', 'Ouvrir une session Telnet sur un équipement (line vty : login, password).',
     ['telnet {gw}'], ALL),
    ('Accès distant', 'exec', 'ssh -l NOM A.B.C.D', 'Ouvrir une session SSH (username, login local, crypto key generate rsa).',
     ['ssh -l admin {gw}'], ALL),
    ('Système', 'config', 'hostname NOM', 'Nom de l’équipement (il doit rester celui du lab).', ['hostname {name}'], ALL),
    ('Interfaces', 'config', 'interface PORT', 'Configurer un port (mode config-if).', ['interface {p0}'], ALL),
    ('Interfaces', 'config-if', 'description TEXTE', 'Commentaire sur le port.', ['interface {p0}', 'description vers-LAN'], ALL),
    ('Interfaces', 'config-if', 'no shutdown', 'Activer le port (le lien remonte dans la micro-VM).',
     ['interface {p0}', 'no shutdown'], ALL),
    ('Interfaces', 'config-if', 'shutdown', 'Désactiver le port : son lien est coupé dans la micro-VM (administratively down).',
     ['interface {p0}', 'shutdown'], ALL),
    ('Routage statique', 'config', 'no ip route RÉSEAU MASQUE', 'Supprimer une route statique.',
     ['ip route 10.99.0.0 255.255.0.0 {gw}', 'no ip route 10.99.0.0 255.255.0.0'], 'R'),
    ('Routage inter-VLAN', 'config', 'ip route RÉSEAU MASQUE SAUT-SUIVANT',
     'Route statique d’un switch de niveau 3 (ip routing) : par l’interface vlan dont le réseau contient le saut suivant.',
     ['ip route 10.99.0.0 255.255.0.0 192.0.2.254'], 'S'),
    ('Routage inter-VLAN', 'config', 'no ip route RÉSEAU MASQUE [SAUT-SUIVANT]', 'Supprimer une route statique du switch.',
     ['ip route 10.99.0.0 255.255.0.0 192.0.2.254', 'no ip route 10.99.0.0 255.255.0.0'], 'S'),
]
_IOS_L3 = [
    ('Interfaces', 'config-if', 'ip address A.B.C.D MASQUE [secondary]',
     'Adresse IPv4 du port (une par port dans le lab : « secondary » est refusé, la première adresse reste).',
     ['interface {p0}', 'ip address {ip0} {mask0}'], 'RF'),
    ('Interfaces', 'config', 'interface PORT.N', 'Sous-interface 802.1Q (routeur sur un lien, inter-VLAN).',
     ['interface {p2}.10', 'encapsulation dot1Q 10', 'ip address 10.10.0.1 255.255.255.0'], 'RF'),
    ('Interfaces', 'config', 'no interface PORT.N', 'Supprimer une sous-interface.',
     ['interface {p2}.30', 'encapsulation dot1Q 30', 'ip address 10.30.0.1 255.255.255.0', 'no interface {p2}.30'], 'RF'),
    ('Interfaces', 'config-subif', 'encapsulation dot1Q VLAN', 'Le VLAN que porte la sous-interface.',
     ['interface {p2}.20', 'encapsulation dot1Q 20', 'ip address 10.20.0.1 255.255.255.0'], 'RF'),
    ('Routage statique', 'config', 'ip route RÉSEAU MASQUE PASSERELLE', 'Route statique (0.0.0.0 0.0.0.0 pour la route par défaut).',
     ['ip route 10.99.0.0 255.255.0.0 {gw}'], 'RF'),
    ('Routage statique', 'config', 'ip route RÉSEAU MASQUE PORT', 'Route par un port, sans passerelle : le routeur voisin répond '
     'par proxy ARP.', ['ip route 10.98.0.0 255.255.0.0 {p1}'], 'R'),
    ('Routage statique', 'config-if', 'ip proxy-arp', 'Répondre aux ARP pour les adresses joignables par un autre port (défaut).',
     ['interface {p0}', 'no ip proxy-arp', 'ip proxy-arp'], 'R'),
    ('DHCP', 'config', 'ip dhcp excluded-address A.B.C.D [A.B.C.D]', 'Adresses que le serveur DHCP ne distribue pas.',
     ['ip dhcp excluded-address {ip0}', 'ip dhcp pool LAN', 'network {net0} {mask0}'], 'RF'),
    ('DHCP', 'config', 'ip dhcp pool NOM', 'Serveur DHCP sur le réseau d’un port (mode dhcp-config).',
     ['ip dhcp pool LAN', 'network {net0} {mask0}', 'default-router {ip0}'], 'RF'),
    ('DHCP', 'dhcp-config', 'network RÉSEAU MASQUE', 'Le réseau distribué : celui d’un port du routeur.',
     ['ip dhcp pool LAN', 'network {net0} {mask0}'], 'RF'),
    ('DHCP', 'dhcp-config', 'default-router A.B.C.D', 'La passerelle donnée aux clients.',
     ['ip dhcp pool LAN', 'network {net0} {mask0}', 'default-router {ip0}'], 'RF'),
    ('DHCP', 'dhcp-config', 'dns-server A.B.C.D [A.B.C.D]', 'Les serveurs DNS donnés aux clients.',
     ['ip dhcp pool LAN', 'network {net0} {mask0}', 'dns-server {h0b}'], 'RF'),
    ('DHCP', 'dhcp-config', 'lease JOURS [HEURES [MINUTES]]', 'Durée du bail.',
     ['ip dhcp pool LAN', 'network {net0} {mask0}', 'lease 0 2'], 'RF'),
    ('DHCP', 'config', 'no ip dhcp pool NOM', 'Arrêter le serveur DHCP.', ['no ip dhcp pool LAN'], 'RF'),
]
_IOS_OSPF = [
    ('OSPF', 'exec', 'show ip ospf neighbor', 'Les voisins OSPF et l’état des adjacences (FULL).', ['show ip ospf neighbor'], 'R'),
    ('OSPF', 'exec', 'show ip ospf interface brief', 'Les ports où OSPF tourne : coût, état (P2P, DR, BDR, DOWN), '
     'voisins pleins/total.', ['show ip ospf interface brief'], 'R'),
    ('OSPF', 'config', 'router ospf N', 'Démarrer OSPF (zone 0) ; mode config-router. Retirer d’abord les routes statiques : '
     'OSPF apprend les routes.', ['router ospf 1', 'network {net1} {wild1} area 0'], 'R'),
    ('OSPF', 'config-router', 'router-id A.B.C.D', 'Identifiant OSPF du routeur.',
     ['router ospf 1', 'network {net1} {wild1} area 0', 'router-id 1.1.1.1'], 'R'),
    ('OSPF', 'config-router', 'network A.B.C.D JOKER area 0', 'Activer OSPF sur les ports de ce réseau (masque joker).',
     ['router ospf 1', 'network {net1} {wild1} area 0'], 'R'),
    ('OSPF', 'config-router', 'passive-interface PORT', 'Annoncer le réseau du port sans y former de voisinage.',
     ['router ospf 1', 'network {net0} {wild0} area 0', 'network {net1} {wild1} area 0', 'passive-interface {p0}'], 'R'),
    ('OSPF', 'config-if', 'ip ospf cost N', 'Coût OSPF du port (1..65535).',
     ['router ospf 1', 'network {net1} {wild1} area 0', 'interface {p1}', 'ip ospf cost 50'], 'R'),
    ('OSPF', 'config-if', 'ip ospf network point-to-point|broadcast', 'Type de réseau OSPF du port.',
     ['router ospf 1', 'network {net1} {wild1} area 0', 'interface {p1}', 'ip ospf network broadcast'], 'R'),
    ('OSPF', 'config-if', 'ip ospf priority N', 'Priorité pour l’élection du DR (réseau broadcast).',
     ['router ospf 1', 'network {net1} {wild1} area 0', 'interface {p1}', 'ip ospf network broadcast', 'ip ospf priority 10'], 'R'),
    ('OSPF', 'config', 'no router ospf N', 'Arrêter OSPF.', ['no router ospf 1'], 'R'),
]
_IOS_BGP = [
    ('BGP', 'exec', 'show ip bgp summary', 'Les voisins BGP, leur AS et l’état des sessions.', ['show ip bgp summary'], 'R'),
    ('BGP', 'exec', 'show ip bgp', 'La table BGP : réseaux, prochain saut, chemin d’AS.', ['show ip bgp'], 'R'),
    ('BGP', 'config', 'router bgp AS', 'Démarrer BGP dans cet AS ; mode config-router (il faut au moins un voisin).',
     ['router bgp 65001', 'neighbor {gw} remote-as 65002'], 'R'),
    ('BGP', 'config-router', 'bgp router-id A.B.C.D', 'Identifiant BGP du routeur.',
     ['router bgp 65001', 'neighbor {gw} remote-as 65002', 'bgp router-id 1.1.1.1'], 'R'),
    ('BGP', 'config-router', 'neighbor A.B.C.D remote-as AS', 'Voisin eBGP (directement connecté, autre AS).',
     ['router bgp 65001', 'neighbor {gw} remote-as 65002'], 'R'),
    ('BGP', 'config-router', 'no neighbor A.B.C.D', 'Supprimer un voisin.',
     ['router bgp 65001', 'neighbor {gw} remote-as 65002', 'neighbor {peer0} remote-as 65010', 'no neighbor {peer0}'], 'R'),
    ('BGP', 'config', 'no router bgp AS', 'Arrêter BGP.', ['no router bgp 65001'], 'R'),
]
_IOS_ACL = [
    ('ACL', 'exec', 'show access-lists', 'Les listes d’accès et leurs entrées.', ['show access-lists'], 'R'),
    ('ACL', 'config', 'ip access-list extended NOM', 'Créer une liste d’accès étendue (mode config-ext-nacl).',
     ['ip access-list extended INVITES'], 'R'),
    ('ACL', 'config-ext-nacl', '[SEQ] permit|deny ip|icmp|tcp|udp SOURCE DESTINATION [eq PORT]',
     'Une entrée : any, host A.B.C.D ou A.B.C.D JOKER ; la fin de la liste refuse tout.',
     ['ip access-list extended INVITES', 'deny tcp {net0} {wild0} host 198.51.100.10 eq 22', 'permit ip any any'], 'R'),
    ('ACL', 'config-ext-nacl', 'remark TEXTE', 'Commentaire dans la liste.', ['ip access-list extended INVITES', 'remark invites'], 'R'),
    ('ACL', 'config-ext-nacl', 'no SEQ', 'Supprimer l’entrée de ce numéro.',
     ['ip access-list extended INVITES', 'permit icmp any any', 'permit ip any any', 'no 10'], 'R'),
    ('ACL', 'config-if', 'ip access-group NOM in', 'Appliquer la liste en entrée du port.',
     ['ip access-list extended INVITES', 'permit ip any any', 'interface {p0}', 'ip access-group INVITES in'], 'R'),
    ('ACL', 'config', 'no ip access-list extended NOM', 'Supprimer la liste (et ses applications).',
     ['ip access-list extended INVITES', 'permit ip any any', 'no ip access-list extended INVITES'], 'R'),
]
_IOS_SWITCH = [
    ('VLAN', 'exec', 'show vlan brief', 'Les VLAN et leurs ports d’accès.', ['show vlan brief'], 'S'),
    ('VLAN', 'config', 'vlan N', 'Créer le VLAN N (mode config-vlan : name).', ['vlan 30'], 'S'),
    ('Gestion', 'config', 'interface vlan N', 'L’interface de gestion du switch (éteinte au départ : no shutdown).',
     ['interface vlan 1', 'ip address 192.0.2.250 255.255.255.0', 'no shutdown'], 'S'),
    ('Gestion', 'config-if', 'ip address A.B.C.D MASQUE [secondary]',
     'L’adresse de gestion du switch (sur interface vlan N ; une seule : « secondary » est refusé).',
     ['interface vlan 1', 'ip address 192.0.2.250 255.255.255.0'], 'S'),
    ('Gestion', 'config', 'no interface vlan N', 'Supprimer l’interface de gestion.', ['interface vlan 1', 'no interface vlan 1'], 'S'),
    ('VLAN', 'config', 'no vlan N', 'Supprimer le VLAN N.', ['vlan 30', 'no vlan 30'], 'S'),
    ('VLAN', 'config-if', 'switchport mode access|trunk', 'Port d’accès (un VLAN) ou trunk 802.1Q.',
     ['interface {p2}', 'switchport mode trunk'], 'S'),
    ('VLAN', 'config-if', 'switchport access vlan VLAN', 'Le VLAN d’un port d’accès.',
     ['interface {p0}', 'switchport access vlan 20'], 'S'),
    ('VLAN', 'config-if', 'switchport trunk native vlan VLAN', 'Le VLAN natif (non étiqueté) du trunk.',
     ['interface {p2}', 'switchport mode trunk', 'switchport trunk native vlan 10'], 'S'),
    ('VLAN', 'config-if', 'switchport trunk allowed vlan LISTE', 'Les VLAN portés par le trunk (10,20 ou 10-20).',
     ['interface {p2}', 'switchport mode trunk', 'switchport trunk allowed vlan 10,20'], 'S'),
    ('VLAN', 'config-if', 'switchport trunk allowed vlan add LISTE', 'Ajouter ces VLAN à la liste du trunk.',
     ['interface {p2}', 'switchport mode trunk', 'switchport trunk allowed vlan 10,20', 'switchport trunk allowed vlan add 30'], 'S'),
    ('VLAN', 'config-if', 'switchport trunk allowed vlan remove LISTE', 'Retirer ces VLAN de la liste du trunk.',
     ['interface {p2}', 'switchport mode trunk', 'switchport trunk allowed vlan remove 20'], 'S'),
    ('VLAN', 'config-if', 'switchport trunk allowed vlan except LISTE', 'Tous les VLAN sauf ceux-là.',
     ['interface {p2}', 'switchport mode trunk', 'switchport trunk allowed vlan except 1-9'], 'S'),
    ('VLAN', 'config-if', 'switchport trunk allowed vlan all', 'Tous les VLAN (par défaut).',
     ['interface {p2}', 'switchport mode trunk', 'switchport trunk allowed vlan all'], 'S'),
    ('VLAN', 'config-if', 'switchport trunk allowed vlan none', 'Aucun VLAN sur le trunk.',
     ['interface {p2}', 'switchport mode trunk', 'switchport trunk allowed vlan none'], 'S'),
]


def _eos(entries):
    """EOS entries from IOS ones: prefix-length forms where EOS uses them, 'show vlan'; no access lists and no IOS DHCP pools."""
    replace = [('ip address {ip0} {mask0}', 'ip address {ip0}/{len0}'),
               ('ip address 10.10.0.1 255.255.255.0', 'ip address 10.10.0.1/24'),
               ('ip address A.B.C.D MASQUE', 'ip address A.B.C.D/N'),
               ('ip route 10.99.0.0 255.255.0.0 {gw}', 'ip route 10.99.0.0/16 {gw}'),
               ('ip route RÉSEAU MASQUE PASSERELLE', 'ip route RÉSEAU/N PASSERELLE'),
               ('no ip route 10.99.0.0 255.255.0.0', 'no ip route 10.99.0.0/16'),
               ('no ip route RÉSEAU MASQUE', 'no ip route RÉSEAU/N'),
               ('ip address 10.20.0.1 255.255.255.0', 'ip address 10.20.0.1/24'),
               ('network {net1} {wild1} area 0', 'network {net1}/{len1} area 0.0.0.0'),
               ('network {net0} {wild0} area 0', 'network {net0}/{len0} area 0.0.0.0'),
               ('show vlan brief', 'show vlan')]
    result = []
    for topic, mode, syntax, text, example, roles in entries:
        if topic in ('ACL', 'DHCP'):
            continue
        for old, new in replace:
            syntax = syntax.replace(old, new)
            example = [line.replace(old, new) for line in example]
        result.append((topic, mode, syntax, text, example, roles))
    return result


_IOS_BGP_NETWORK = [('BGP', 'config-router', 'network A.B.C.D mask MASQUE',
                     'Annoncer ce réseau (il doit être dans la table de routage, à l’identique).',
                     ['router bgp 65001', 'neighbor {gw} remote-as 65002', 'network {net0} mask {mask0}'], 'R'),
                    ('BGP', 'config-router', 'no network A.B.C.D mask MASQUE', 'Ne plus annoncer ce réseau.',
                     ['router bgp 65001', 'neighbor {gw} remote-as 65002', 'network {net0} mask {mask0}',
                      'no network {net0} mask {mask0}'], 'R')]
_EOS_BGP_NETWORK = [('BGP', 'config-router', 'network A.B.C.D/N', 'Annoncer ce réseau (présent à l’identique dans la table).',
                     ['router bgp 65001', 'neighbor {gw} remote-as 65002', 'network {net0}/{len0}'], 'R')]
_EOS_OSPF_NETWORK = [('OSPF', 'config-router', 'network A.B.C.D/N area 0.0.0.0', 'Activer OSPF sur les ports de ce réseau.',
                      ['router ospf 1', 'network {net1}/{len1} area 0.0.0.0'], 'R')]

_IOS_MORE = [
    ('HSRP', 'config-if', 'standby [N] ip A.B.C.D',
     'Passerelle virtuelle du groupe HSRP N (0 sans numéro), dans le réseau du port : le routeur actif y répond avec la MAC '
     '0000.0c07.acNN ; les PC la prennent pour passerelle.', ['interface {p0}', 'standby 1 ip {peer0}'], 'R'),
    ('HSRP', 'config-if', 'standby [N] priority N', 'Priorité dans le groupe (100 par défaut) : la plus haute devient le routeur actif.',
     ['interface {p0}', 'standby 1 ip {peer0}', 'standby 1 priority 110'], 'R'),
    ('HSRP', 'config-if', 'standby [N] preempt',
     'Reprendre le rôle actif dès que ce routeur a la plus haute priorité (sans preempt, il attend la panne de l’actif).',
     ['interface {p0}', 'standby 1 ip {peer0}', 'standby 1 preempt'], 'R'),
    ('HSRP', 'config-if', 'standby [N] timers N N',
     'Hello et hold en secondes (3 et 10 par défaut) : sans hello de l’actif pendant hold, le standby prend la relève.',
     ['interface {p0}', 'standby 1 ip {peer0}', 'standby 1 timers 1 4'], 'R'),
    ('HSRP', 'config-if', 'standby [N] authentication TEXTE', 'Mot de passe en clair du groupe (8 caractères au plus, cisco par défaut).',
     ['interface {p0}', 'standby 1 ip {peer0}', 'standby 1 authentication LAB'], 'R'),
    ('HSRP', 'config-if', 'standby version 1|2', 'Version de HSRP (2 : groupes jusqu’à 4095, MAC virtuelle 0000.0c9f.fNNN).',
     ['interface {p0}', 'standby version 2'], 'R'),
    ('HSRP', 'config-if', 'no standby [N]', 'Retirer le groupe N de ce port (sans numéro : tous ses groupes).',
     ['interface {p0}', 'standby 1 ip {peer0}', 'no standby 1'], 'R'),
    ('HSRP', 'exec', 'show standby', 'Chaque groupe HSRP : état (Active, Standby, Listen…), adresse et MAC virtuelles, routeurs actif '
     'et standby avec leur priorité (lus dans la micro-VM).', ['show standby'], 'R'),
    ('HSRP', 'exec', 'show standby brief', 'Un groupe par ligne : priorité, P (preempt), état, actif, standby, adresse virtuelle.',
     ['show standby brief'], 'R'),
    ('VRRP', 'config-if', 'vrrp N ip A.B.C.D',
     'Passerelle virtuelle du groupe VRRP N (1 à 255), dans le réseau du port : le master y répond avec la MAC 0000.5e00.01NN. '
     'L’adresse même du port fait de ce routeur le propriétaire (priorité 255).', ['interface {p0}', 'vrrp 1 ip {peer0}'], 'R'),
    ('VRRP', 'config-if', 'vrrp N priority N', 'Priorité dans le groupe (1 à 254, 100 par défaut) : la plus haute devient master.',
     ['interface {p0}', 'vrrp 1 ip {peer0}', 'vrrp 1 priority 110'], 'R'),
    ('VRRP', 'config-if', 'no vrrp N preempt',
     'Ne plus prendre le rôle de master à un routeur moins prioritaire (VRRP préempte par défaut).',
     ['interface {p0}', 'vrrp 1 ip {peer0}', 'no vrrp 1 preempt'], 'R'),
    ('VRRP', 'config-if', 'vrrp N timers advertise N',
     'Intervalle des annonces du master en secondes (1 par défaut) : sans annonce pendant trois intervalles, un backup prend la relève.',
     ['interface {p0}', 'vrrp 1 ip {peer0}', 'vrrp 1 timers advertise 2'], 'R'),
    ('VRRP', 'config-if', 'vrrp N authentication text TEXTE', 'Mot de passe en clair du groupe (8 caractères au plus).',
     ['interface {p0}', 'vrrp 1 ip {peer0}', 'vrrp 1 authentication text LAB'], 'R'),
    ('VRRP', 'config-if', 'vrrp N description TEXTE', 'Nom du groupe, affiché par show vrrp.',
     ['interface {p0}', 'vrrp 1 ip {peer0}', 'vrrp 1 description LAN'], 'R'),
    ('VRRP', 'config-if', 'vrrp N shutdown', 'Arrêter le groupe sur ce port (le garder configuré) ; no vrrp N shutdown le relance.',
     ['interface {p0}', 'vrrp 1 ip {peer0}', 'vrrp 1 shutdown'], 'R'),
    ('VRRP', 'config-if', 'no vrrp N', 'Retirer le groupe N de ce port.', ['interface {p0}', 'vrrp 1 ip {peer0}', 'no vrrp 1'], 'R'),
    ('VRRP', 'exec', 'show vrrp', 'Chaque groupe VRRP : état (Master, Backup, Init), adresse et MAC virtuelles, priorité, master et '
     'intervalles (lus dans la micro-VM).', ['show vrrp'], 'R'),
    ('VRRP', 'exec', 'show vrrp brief', 'Un groupe par ligne : priorité, temps (master down), propriétaire, preempt, état, master, '
     'adresse du groupe.', ['show vrrp brief'], 'R'),
    ('Services', 'exec', 'ping NOM', 'Ping vers un nom : la table « ip host », puis le serveur DNS de « ip name-server ».',
     ['ping www.lab.local'], 'RS'),
    ('Services', 'exec', 'show hosts', 'Les serveurs DNS et la table d’hôtes (ip host).', ['show hosts'], 'RSF'),
    ('Services', 'exec', 'show ntp status', 'Horloge synchronisée ou non, strate, référence (ntp server, ntp master).',
     ['show ntp status'], 'RSF'),
    ('Services', 'exec', 'show ntp associations', 'Le serveur NTP et son état (* : celui qu’on suit).', ['show ntp associations'], 'RSF'),
    ('Services', 'exec', 'show logging', 'Le journal en mémoire et les serveurs syslog (logging host, logging trap).', ['show logging'],
     'RSF'),
    ('Services', 'exec', 'copy running-config tftp:', 'Sauvegarder la configuration sur un serveur TFTP (adresse, puis nom du fichier).',
     ['copy running-config tftp:'], 'RS'),
    ('Services', 'exec', 'copy tftp: running-config',
     'Reprendre une configuration d’un serveur TFTP (ses lignes s’ajoutent, comme sur IOS).',
     ['copy tftp: running-config'], 'RS'),
    ('Vérification', 'exec', 'show version', 'Le modèle, la mémoire, les ports, la durée de fonctionnement.', ['show version'], ALL),
    ('Vérification', 'exec', 'show interfaces', 'L’état détaillé de chaque port.', ['show interfaces'], ALL),
    ('Vérification', 'exec', 'show interfaces description', 'Chaque port, son état et la description tapée dessus.',
     ['show interfaces description'], ALL),
    ('Vérification', 'exec', 'show cdp neighbors', 'Les équipements Cisco voisins, par câble.', ['show cdp neighbors'], ALL),
    ('Vérification', 'exec', 'show cdp neighbors detail', 'Les voisins CDP avec leur adresse.', ['show cdp neighbors detail'], ALL),
    ('Vérification', 'exec', 'show startup-config', 'La configuration enregistrée (copy run start).', ['show startup-config'], ALL),
    ('Vérification', 'exec', 'show history', 'Les dernières commandes tapées.', ['show history'], ALL),
    ('Vérification', 'exec', 'show clock', 'L’heure de l’équipement.', ['show clock'], ALL),
    ('Vérification', 'exec', 'show users', 'Les sessions ouvertes.', ['show users'], ALL),
    ('Vérification', 'exec', 'show privilege', 'Le niveau de privilège courant.', ['show privilege'], ALL),
    ('Vérification', 'exec', 'show ip protocols', 'Les protocoles de routage configurés.', ['show ip protocols'], 'R'),
    ('EIGRP', 'exec', 'show ip eigrp neighbors', 'Les voisins EIGRP (lus dans eigrpd de la micro-VM).', ['show ip eigrp neighbors'], 'R'),
    ('NAT', 'exec', 'show ip nat translations', 'Les traductions en cours (lues dans le noyau de la micro-VM).',
     ['show ip nat translations'], 'R'),
    ('NAT', 'exec', 'show ip nat statistics', 'Les règles de NAT actives et leurs ports.', ['show ip nat statistics'], 'R'),
    ('VLAN', 'exec', 'show interfaces trunk', 'Les trunks et leurs VLAN.', ['show interfaces trunk'], 'S'),
    ('VLAN', 'exec', 'show mac address-table', 'Les adresses MAC apprises par le switch, par VLAN et par port (lues dans la micro-VM).',
     ['show mac address-table'], 'S'),
    ('Vérification', 'exec', 'show arp', 'La table ARP : adresses IP voisines et leur adresse MAC (lue dans la micro-VM).',
     ['show arp'], 'RF'),
    ('Vérification', 'exec', 'show ip arp', 'La table ARP (même chose que show arp).', ['show ip arp'], 'RF'),
    ('Vérification', 'exec', 'show ip route connected|static|rip|eigrp|ospf|bgp', 'Seulement les routes de ce type.',
     ['show ip route static'], 'R'),
    ('DHCP', 'exec', 'show ip dhcp binding', 'Les adresses que le serveur DHCP du routeur a données (lues dans la micro-VM).',
     ['show ip dhcp binding'], 'R'),
    ('VLAN', 'exec', 'show interfaces status', 'Chaque port : état (connected, notconnect, disabled), VLAN ou trunk.',
     ['show interfaces status'], 'S'),
    ('EtherChannel', 'config-if', 'channel-group N mode active|passive|on|desirable|auto',
     'Regrouper ce port dans le Port-channel N, en LACP (active négocie, passive répond ; il faut un côté actif). '
     'Les modes on, desirable et auto (sans LACP, ou PAgP) ne sont pas pris en charge sur les switchs micro-VM.',
     ['interface {p0}', 'channel-group 1 mode active'], 'S'),
    ('EtherChannel', 'config-if', 'no channel-group', 'Sortir ce port de son Port-channel (il garde ses réglages switchport).',
     ['interface {p0}', 'channel-group 1 mode active', 'no channel-group'], 'S'),
    ('EtherChannel', 'config', 'interface port-channel N', 'Le Port-channel N : ses réglages switchport valent pour tous ses ports.',
     ['interface port-channel 1', 'switchport mode trunk'], 'S'),
    ('EtherChannel', 'config', 'no interface port-channel N', 'Supprimer le Port-channel N : ses ports redeviennent indépendants.',
     ['interface port-channel 1', 'exit', 'no interface port-channel 1'], 'S'),
    ('Sécurité des ports', 'exec', 'show port-security',
     'Les ports sécurisés : maximum, adresses, violations et action (lus dans la micro-VM).', ['show port-security'], 'S'),
    ('Sécurité des ports', 'exec', 'show port-security interface PORT',
     'Un port sécurisé : état (Secure-up ou Secure-shutdown), adresses, dernière adresse source, violations.',
     ['show port-security interface {p0}'], 'S'),
    ('Sécurité des ports', 'exec', 'show port-security address', 'La table des adresses sécurisées (configurées, sticky, apprises).',
     ['show port-security address'], 'S'),
    ('EtherChannel', 'exec', 'show etherchannel summary',
     'Chaque Port-channel et ses ports : P groupé, I indépendant, D coupé ; SU en service (lu dans les bonds LACP de la micro-VM).',
     ['show etherchannel summary'], 'S'),
    ('Spanning tree', 'exec', 'show spanning-tree [vlan N]',
     'L’arbre 802.1D du switch : la racine, le coût jusqu’à elle, le rôle et l’état de chaque port (Root, Desg, Altn BLK).',
     ['show spanning-tree'], 'S'),
    ('Spanning tree', 'config', 'spanning-tree vlan N',
     'Activer le spanning tree du switch (il l’est dès qu’un câble ferme une boucle).', ['spanning-tree vlan 1'], 'S'),
    ('Spanning tree', 'config', 'no spanning-tree vlan N priority', 'Rendre au pont la priorité par défaut (32768).',
     ['spanning-tree vlan 1 priority 4096', 'no spanning-tree vlan 1 priority'], 'S'),
    ('Spanning tree', 'config-if', 'no spanning-tree cost|port-priority', 'Rendre au port son coût (ou sa priorité) par défaut.',
     ['interface {p0}', 'spanning-tree cost 100', 'no spanning-tree cost'], 'S'),
    ('Système', 'exec', 'copy running-config startup-config', 'Enregistrer la configuration (aussi : wr).',
     ['copy running-config startup-config'], ALL),
    ('Système', 'exec', 'write memory', 'Enregistrer la configuration.', ['write memory'], ALL),
    ('Système', 'exec', 'erase startup-config', 'Effacer la configuration enregistrée.', ['erase startup-config'], ALL),
    ('Système', 'exec', 'clock set HH:MM:SS JOUR MOIS ANNÉE', 'Régler l’heure.', ['clock set 10:30:00 18 nov 2026'], ALL),
    ('Système', 'exec', 'terminal length N', 'Lignes par page (0 : sans --More--).', ['terminal length 0'], ALL),
    ('ACL', 'config', 'access-list N permit|deny SOURCE',
     'Liste d’accès standard numérotée (1-99) : filtre la source (any, host A.B.C.D ou A.B.C.D JOKER).',
     ['access-list 1 permit {net0} {wild0}'], 'R'),
    ('ACL', 'config', 'access-list N permit|deny ip|icmp|tcp|udp SOURCE DESTINATION [eq PORT]',
     'Liste d’accès étendue numérotée (100-199).', ['access-list 101 deny tcp any host 198.51.100.10 eq 22',
                                                    'access-list 101 permit ip any any'], 'R'),
    ('ACL', 'config', 'no access-list N', 'Supprimer une liste numérotée.',
     ['access-list 1 permit any', 'no access-list 1'], 'R'),
    ('Interfaces', 'config', 'interface range PORT - N', 'Configurer plusieurs ports à la fois.',
     ['interface range {p0} - 1', 'description utilisateurs'], 'S'),
]

_VRP_STORED = ' (configuration enregistrée ; sans effet sur le trafic du lab pour l’instant)'
_VRP_LOGIN = ' (configuration enregistrée ; les sessions du lab ne se ferment pas d’elles-mêmes)'
_VRP_POOL = ['dhcp enable', 'ip pool LAN', 'gateway-list {ip0}', 'network {net0} mask {mask0}']
_VRP_ACL2000 = ['acl number 2000', 'rule 5 permit source {net0} {wild0}', 'quit']
_VRP_MORE = [
    ('ACL', 'user', 'display acl all|N', 'Les ACL et leurs règles, numérotées de 5 en 5.', ['display acl all'], 'R'),
    ('ACL', 'user', 'display acl name NOM', 'Une ACL nommée.', ['display acl name WEB'], 'R'),
    ('ACL', 'system', 'acl [number] N', 'Créer une ACL et entrer dans sa vue : de base 2000-2999 (la source), avancée 3000-3999.',
     ['acl number 3000', 'rule 5 deny tcp destination-port eq www', 'rule 10 permit ip'], 'R'),
    ('ACL', 'system', 'acl name NOM advance', 'Une ACL avancée nommée (VRP lui donne un numéro libre, de 3999 en descendant).',
     ['acl name WEB advance', 'rule permit tcp destination-port eq 443'], 'R'),
    ('ACL', 'acl-basic', 'rule [N] permit|deny source A.B.C.D JOKER', 'Règle d’une ACL de base (sans N : de 5 en 5).',
     ['acl number 2000', 'rule 5 permit source {net0} {wild0}'], 'R'),
    ('ACL', 'acl-adv', 'rule [N] permit|deny ip|tcp|udp|icmp [source A.B.C.D JOKER] [destination A.B.C.D JOKER] '
     '[destination-port eq N]', 'Règle d’une ACL avancée (any, ou 0 pour une seule adresse ; www, telnet… ou un numéro).',
     ['acl number 3000', 'rule 5 deny tcp destination {peer0} 0 destination-port eq telnet', 'rule 10 permit ip'], 'R'),
    ('ACL', 'acl-adv', 'undo rule N', 'Retirer une règle.', ['acl number 3000', 'rule 5 deny ip', 'undo rule 5'], 'R'),
    ('ACL', 'system', 'undo acl number N', 'Supprimer une ACL (undo acl all : toutes).', _VRP_ACL2000 + ['undo acl number 2000'], 'R'),
    ('ACL', 'interface', 'traffic-filter inbound acl N|name NOM',
     'Filtrer ce qui entre par ce port ; un paquet qu’aucune règle ne refuse passe (VRP).',
     ['acl number 3000', 'rule 5 deny tcp destination-port eq telnet', 'quit', 'interface {p0}', 'traffic-filter inbound acl 3000'], 'R'),
    ('DHCP', 'user', 'display ip pool', 'Les pools DHCP et leurs adresses (utilisées, libres).', ['display ip pool'], 'R'),
    ('DHCP', 'user', 'display ip pool name NOM [used]', 'Un pool : bail, DNS, passerelle ; used : les adresses données.',
     ['display ip pool name LAN used'], 'R'),
    ('DHCP', 'user', 'display ip pool interface PORT [used]', 'Le pool d’un port (dhcp select interface).',
     ['display ip pool interface {p0}'], 'R'),
    ('DHCP', 'user', 'display dhcp relay all', 'Les ports qui relaient DHCP et leur serveur.', ['display dhcp relay all'], 'R'),
    ('DHCP', 'system', 'dhcp enable', 'Activer DHCP sur le routeur (serveur et relais).', ['dhcp enable'], 'R'),
    ('DHCP', 'system', 'ip pool NOM', 'Créer un pool global et entrer dans sa vue.', _VRP_POOL, 'R'),
    ('DHCP', 'ip-pool', 'gateway-list A.B.C.D', 'La passerelle donnée aux clients.', _VRP_POOL, 'R'),
    ('DHCP', 'ip-pool', 'network A.B.C.D mask MASQUE', 'Le réseau du pool.', _VRP_POOL, 'R'),
    ('DHCP', 'ip-pool', 'excluded-ip-address A.B.C.D [A.B.C.D]', 'Des adresses à ne pas distribuer (une ou une plage).',
     _VRP_POOL + ['excluded-ip-address {h0a} {h0b}'], 'R'),
    ('DHCP', 'ip-pool', 'dns-list A.B.C.D [A.B.C.D]', 'Les serveurs DNS donnés aux clients (trois au plus dans le lab).',
     _VRP_POOL + ['dns-list {gw}'], 'R'),
    ('DHCP', 'ip-pool', 'lease day N [hour N [minute N]]', 'La durée du bail (d’une minute à une semaine dans le lab).',
     _VRP_POOL + ['lease day 2 hour 12'], 'R'),
    ('DHCP', 'interface', 'dhcp select global|interface|relay',
     'Ce que fait le port d’une requête DHCP : le pool global de son réseau, son propre pool, ou le relais.',
     _VRP_POOL + ['quit', 'interface {p0}', 'dhcp select global'], 'R'),
    ('DHCP', 'interface', 'dhcp server dns-list A.B.C.D', 'Les DNS du pool du port (dhcp select interface).',
     ['dhcp enable', 'interface {p0}', 'dhcp select interface', 'dhcp server dns-list {gw}'], 'R'),
    ('DHCP', 'interface', 'dhcp server excluded-ip-address A.B.C.D [A.B.C.D]', 'Des adresses que le pool du port ne donne pas.',
     ['dhcp enable', 'interface {p0}', 'dhcp select interface', 'dhcp server excluded-ip-address {h0a} {h0b}'], 'R'),
    ('DHCP', 'interface', 'dhcp server lease day N', 'Le bail du pool du port.',
     ['dhcp enable', 'interface {p0}', 'dhcp select interface', 'dhcp server lease day 3'], 'R'),
    ('DHCP', 'interface', 'dhcp relay server-ip A.B.C.D', 'Relayer les requêtes DHCP du port vers ce serveur.',
     ['dhcp enable', 'interface {p0}', 'dhcp select relay', 'dhcp relay server-ip {gw}'], 'R'),
    ('NAT', 'user', 'display nat outbound', 'Les NAT source des ports de sortie (easyip, pat, no-pat).', ['display nat outbound'], 'R'),
    ('NAT', 'user', 'display nat static', 'Les NAT statiques.', ['display nat static'], 'R'),
    ('NAT', 'user', 'display nat address-group', 'Les groupes d’adresses publiques.', ['display nat address-group'], 'R'),
    ('NAT', 'user', 'display nat session all', 'Les connexions traduites en ce moment (lues dans la micro-VM).',
     ['display nat session all'], 'R'),
    ('NAT', 'system', 'nat address-group N A.B.C.D A.B.C.D', 'Un groupe d’adresses publiques pour la NAT source.',
     ['nat address-group 1 198.51.100.10 198.51.100.20'], 'R'),
    ('NAT', 'interface', 'nat outbound N', 'Easy IP : les sources de l’ACL N sortent avec l’adresse de ce port.',
     _VRP_ACL2000 + ['interface {p1}', 'nat outbound 2000'], 'R'),
    ('NAT', 'interface', 'nat outbound N address-group N [no-pat]',
     'Les sources de l’ACL sortent avec les adresses du groupe (no-pat : une adresse publique par poste).',
     ['nat address-group 1 198.51.100.10 198.51.100.20'] + _VRP_ACL2000 + ['interface {p1}', 'nat outbound 2000 address-group 1'], 'R'),
    ('NAT', 'interface', 'nat static global A.B.C.D inside A.B.C.D',
     'NAT statique sur le port de sortie : une adresse publique pour un poste du réseau interne.',
     ['interface {p1}', 'nat static global 198.51.100.5 inside {peer0}'], 'R'),
    ('VRRP', 'user', 'display vrrp [brief]', 'Les groupes VRRP : état (Master, Backup), priorité, adresse virtuelle.',
     ['display vrrp brief'], 'R'),
    ('VRRP', 'interface', 'vrrp vrid N virtual-ip A.B.C.D', 'Un groupe VRRP : la passerelle que les routeurs du groupe partagent.',
     ['interface {p0}', 'vrrp vrid 1 virtual-ip {h0a}'], 'R'),
    ('VRRP', 'interface', 'vrrp vrid N priority N', 'Priorité dans le groupe (la plus haute est Master ; 100 par défaut).',
     ['interface {p0}', 'vrrp vrid 1 virtual-ip {h0a}', 'vrrp vrid 1 priority 120'], 'R'),
    ('VRRP', 'interface', 'vrrp vrid N preempt-mode disable', 'Ne pas reprendre le rôle de Master à un routeur moins prioritaire.',
     ['interface {p0}', 'vrrp vrid 1 virtual-ip {h0a}', 'vrrp vrid 1 preempt-mode disable'], 'R'),
    ('VRRP', 'interface', 'vrrp vrid N timer advertise N', 'Intervalle des annonces du Master (secondes).',
     ['interface {p0}', 'vrrp vrid 1 virtual-ip {h0a}', 'vrrp vrid 1 timer advertise 2'], 'R'),
    ('VRRP', 'interface', 'vrrp vrid N authentication-mode simple plain TEXTE', 'Un mot de passe en clair dans les annonces.',
     ['interface {p0}', 'vrrp vrid 1 virtual-ip {h0a}', 'vrrp vrid 1 authentication-mode simple plain Lab123'], 'R'),
    ('RIP', 'user', 'display rip', 'Le processus RIP : version, réseaux, ports silencieux.', ['display rip'], 'R'),
    ('RIP', 'user', 'display rip N route', 'Les routes apprises de chaque voisin RIP.', ['display rip 1 route'], 'R'),
    ('RIP', 'system', 'rip [N]', 'Démarrer RIP et entrer dans sa vue (pas avec OSPF sur le même routeur du lab).',
     ['rip 1', 'version 2', 'network {net0}'], 'R'),
    ('RIP', 'rip', 'version 1|2', 'La version de RIP (2 dans le lab par défaut).', ['rip 1', 'version 2', 'network {net0}'], 'R'),
    ('RIP', 'rip', 'network A.B.C.D', 'Activer RIP sur les ports de ce réseau, écrit par classe (10.0.0.0, 192.168.1.0).',
     ['rip 1', 'network {net0}'], 'R'),
    ('RIP', 'rip', 'silent-interface PORT', 'Annoncer le réseau du port sans y envoyer de mises à jour.',
     ['rip 1', 'network {net0}', 'silent-interface {p0}'], 'R'),
    ('RIP', 'rip', 'default-route originate', 'Annoncer une route par défaut.' + _VRP_STORED, ['rip 1', 'default-route originate'], 'R'),
    ('RIP', 'system', 'undo rip N', 'Arrêter RIP.', ['rip 1', 'network {net0}', 'quit', 'undo rip 1'], 'R'),
    ('Accès', 'user', 'telnet A.B.C.D', 'Ouvrir une session Telnet sur un autre équipement du lab.', ['telnet {gw}'], 'R'),
    ('Accès', 'user', 'stelnet A.B.C.D', 'Ouvrir une session SSH (STelnet) : le nom d’utilisateur est demandé.', ['stelnet {gw}'], 'R'),
    ('Accès', 'system', 'user-interface vty 0 4|console 0', 'Les lignes des sessions à distance, ou la console (vue ui).',
     ['user-interface vty 0 4', 'authentication-mode aaa'], 'R'),
    ('Accès', 'ui', 'authentication-mode aaa|password|none',
     'Ce que demande une session Telnet ou SSH : un compte de la vue aaa, le mot de passe de la ligne, ou rien.',
     ['user-interface vty 0 4', 'authentication-mode aaa'], 'R'),
    ('Accès', 'ui', 'set authentication password cipher TEXTE', 'Le mot de passe de la ligne (authentication-mode password).',
     ['user-interface vty 0 4', 'authentication-mode password', 'set authentication password cipher Lab123'], 'R'),
    ('Accès', 'ui', 'protocol inbound telnet|ssh|all', 'Les protocoles acceptés sur les lignes vty.',
     ['user-interface vty 0 4', 'protocol inbound all'], 'R'),
    ('Accès', 'ui', 'idle-timeout N', 'Déconnecter une session inactive (minutes).' + _VRP_LOGIN,
     ['user-interface vty 0 4', 'idle-timeout 10'], 'R'),
    ('Accès', 'system', 'aaa', 'Les comptes locaux (vue aaa).', ['aaa', 'local-user admin password irreversible-cipher Lab123'], 'R'),
    ('Accès', 'aaa', 'local-user NOM password irreversible-cipher TEXTE', 'Un compte local et son mot de passe.',
     ['aaa', 'local-user admin password irreversible-cipher Lab123'], 'R'),
    ('Accès', 'aaa', 'local-user NOM service-type telnet|ssh|terminal', 'Ce que le compte peut ouvrir (telnet, ssh : les deux à la suite).',
     ['aaa', 'local-user admin service-type telnet ssh'], 'R'),
    ('Accès', 'system', 'stelnet server enable', 'Accepter les sessions SSH (avec authentication-mode aaa).',
     ['stelnet server enable'], 'R'),
    ('Accès', 'system', 'undo telnet server enable', 'Refuser les sessions Telnet.', ['undo telnet server enable'], 'R'),
    ('Interfaces', 'user', 'display interface brief', 'L’état physique et protocolaire de chaque port (sans compteurs).',
     ['display interface brief'], ALL),
    ('VLAN', 'system', 'vlan N', 'Créer un VLAN et entrer dans sa vue.', ['vlan 30', 'description Serveurs'], 'S'),
    ('VLAN', 'vlan', 'description TEXTE', 'Le nom du VLAN (display vlan l’affiche).', ['vlan 10', 'description Ventes'], 'S'),
    ('Routage inter-VLAN', 'system', 'interface Vlanif N', 'L’interface d’un VLAN : avec une adresse, le S5700 route entre les VLAN.',
     ['interface Vlanif10', 'ip address 10.10.0.1 255.255.255.0'], 'S'),
    ('Routage inter-VLAN', 'system', 'ip route-static RÉSEAU MASQUE PASSERELLE', 'Une route statique du switch (vers un routeur).',
     ['interface Vlanif10', 'ip address 10.10.0.1 255.255.255.0', 'quit', 'ip route-static 0.0.0.0 0.0.0.0 10.10.0.254'], 'S'),
    ('Spanning tree', 'user', 'display stp brief', 'Le rôle (ROOT, DESI, ALTE) et l’état de chaque port dans l’arbre.',
     ['display stp brief'], 'S'),
    ('Spanning tree', 'user', 'display stp', 'Le pont, la racine, les temporisations et chaque port.', ['display stp'], 'S'),
    ('Spanning tree', 'system', 'stp enable', 'Démarrer le spanning tree (802.1D dans la micro-VM).', ['stp enable'], 'S'),
    ('Spanning tree', 'system', 'stp mode stp|rstp|mstp', 'Le mode.' + ' (configuration enregistrée ; le switch micro-VM fait '
     'tourner 802.1D)', ['stp mode stp'], 'S'),
    ('Spanning tree', 'system', 'stp priority N', 'La priorité du pont (multiple de 4096 ; la plus basse devient la racine).',
     ['stp priority 4096'], 'S'),
    ('Spanning tree', 'system', 'stp root primary|secondary', 'Devenir la racine (priorité 0) ou son secours (4096).',
     ['stp root primary'], 'S'),
    ('Spanning tree', 'system', 'stp bpdu-protection', 'Couper un port edged qui reçoit une BPDU (protection BPDU).',
     ['stp bpdu-protection'], 'S'),
    ('Spanning tree', 'interface', 'stp [instance 0] cost N', 'Le coût du port (802.1t : 20000 pour un port GE).',
     ['interface {p0}', 'stp instance 0 cost 30000'], 'S'),
    ('Spanning tree', 'interface', 'stp [instance 0] port priority N', 'La priorité du port (128 par défaut, multiple de 16).',
     ['interface {p0}', 'stp instance 0 port priority 64'], 'S'),
    ('Spanning tree', 'interface', 'stp edged-port enable', 'Port vers un poste : il passe tout de suite en forwarding.',
     ['interface {p0}', 'stp edged-port enable'], 'S'),
    ('Eth-Trunk', 'user', 'display eth-trunk [N]', 'Les agrégats LACP et leurs ports (Selected ou Unselect).',
     ['display eth-trunk 1'], 'S'),
    ('Eth-Trunk', 'system', 'interface Eth-Trunk N', 'Créer un agrégat de liens (1 à 8) et entrer dans sa vue.',
     ['interface Eth-Trunk1', 'mode lacp'], 'S'),
    ('Eth-Trunk', 'interface', 'mode lacp', 'L’agrégat négocie ses liens en LACP (seul mode du lab).',
     ['interface Eth-Trunk1', 'mode lacp'], 'S'),
    ('Eth-Trunk', 'interface', 'eth-trunk N', 'Mettre ce port dans l’agrégat (le port garde ses réglages VLAN par défaut).',
     ['interface Eth-Trunk1', 'mode lacp', 'quit', 'interface {p2}', 'undo port default vlan', 'eth-trunk 1'], 'S'),
    ('Sécurité des ports', 'user', 'display mac-address [sticky]', 'Les adresses MAC apprises par VLAN et par port (sticky : '
     'celles que la sécurité des ports a retenues).', ['display mac-address'], 'S'),
    ('Sécurité des ports', 'interface', 'port-security enable', 'Limiter les adresses MAC admises sur ce port.',
     ['interface {p0}', 'port-security enable'], 'S'),
    ('Sécurité des ports', 'interface', 'port-security max-mac-num N', 'Le nombre d’adresses admises (1 par défaut).',
     ['interface {p0}', 'port-security enable', 'port-security max-mac-num 2'], 'S'),
    ('Sécurité des ports', 'interface', 'port-security protect-action protect|restrict|shutdown',
     'Que faire d’une adresse de trop : l’ignorer, la signaler, ou couper le port (error-down).',
     ['interface {p0}', 'port-security enable', 'port-security protect-action shutdown'], 'S'),
    ('Sécurité des ports', 'interface', 'port-security mac-address sticky', 'Retenir les adresses apprises dans la configuration.',
     ['interface {p0}', 'port-security enable', 'port-security mac-address sticky'], 'S'),
]

CATALOGUES = {
    'ios': _IOS_COMMON + _IOS_L3 + _IOS_OSPF + _IOS_BGP + _IOS_BGP_NETWORK + _IOS_ACL + _IOS_SWITCH + _IOS_MORE
    + ios_store.catalogue_entries(),
    'eos': _eos(_IOS_COMMON + _IOS_L3 + [e for e in _IOS_OSPF if 'JOKER' not in e[2]] + _EOS_OSPF_NETWORK + _IOS_BGP
                + _EOS_BGP_NETWORK + _IOS_SWITCH),
    'vrp': [
        ('Modes', 'user', 'system-view', 'Entrer en configuration ([R1]). Les lignes sont appliquées à « return ».', ['system-view'], ALL),
        ('Modes', 'system', 'return', 'Quitter la configuration et appliquer les lignes tapées au nœud en marche.', ['return'], ALL),
        ('Modes', 'system', 'quit', 'Remonter d’un niveau (interface, ospf, bgp…).', ['quit'], ALL),
        ('Vérification', 'user', 'display current-configuration', 'La configuration courante (syntaxe VRP).',
         ['display current-configuration'], ALL),
        ('Vérification', 'user', 'display current-configuration interface PORT', 'La configuration d’un seul port.',
         ['display current-configuration interface {p0}'], ALL),
        ('Vérification', 'user', 'display current-configuration | include TEXTE',
         'Seulement les lignes où TEXTE apparaît (une expression régulière) ; « | exclude » les retire, « | begin » part '
         'de la première.', ['display current-configuration | include ip address'], ALL),
        ('Vérification', 'user', 'display version', 'Le modèle, la version de VRP et la durée de fonctionnement.',
         ['display version'], ALL),
        ('Vérification', 'user', 'display ip interface brief', 'Les ports, leur adresse et leur état.',
         ['display ip interface brief'], ALL),
        ('Vérification', 'user', 'display ip routing-table', 'La table de routage réelle.', ['display ip routing-table'], ALL),
        ('Vérification', 'user', 'display arp', 'La table ARP : les adresses du routeur (I) et les voisines apprises (D).',
         ['display arp'], ALL),
        ('Vérification', 'user', 'ping A.B.C.D', 'Envoyer des échos ICMP depuis ce nœud.', ['ping {gw}'], ALL),
        ('Vérification', 'user', 'tracert A.B.C.D', 'Le chemin jusqu’à la destination, routeur par routeur.', ['tracert {gw}'], ALL),
        ('Système', 'system', 'sysname NOM', 'Nom de l’équipement (il doit rester celui du lab).', ['sysname {name}'], ALL),
        ('Interfaces', 'system', 'interface PORT', 'Configurer un port.', ['interface {p0}'], ALL),
        ('Interfaces', 'interface', 'ip address A.B.C.D MASQUE', 'Adresse IPv4 du port.',
         ['interface {p0}', 'ip address {ip0} {mask0}'], 'R'),
        ('Interfaces', 'interface', 'description TEXTE', 'Commentaire sur le port.', ['interface {p0}', 'description vers-LAN'], ALL),
        ('Interfaces', 'interface', 'undo shutdown', 'Activer le port (le lien remonte dans la micro-VM).',
         ['interface {p0}', 'undo shutdown'], ALL),
        ('Interfaces', 'interface', 'shutdown', 'Désactiver le port : son lien est coupé dans la micro-VM.',
         ['interface {p0}', 'shutdown'], ALL),
        ('Routage statique', 'system', 'ip route-static RÉSEAU MASQUE PASSERELLE', 'Route statique.',
         ['ip route-static 10.99.0.0 255.255.0.0 {gw}'], 'R'),
        ('Routage statique', 'system', 'undo ip route-static RÉSEAU MASQUE', 'Supprimer une route statique.',
         ['ip route-static 10.99.0.0 255.255.0.0 {gw}', 'undo ip route-static 10.99.0.0 255.255.0.0'], 'R'),
        ('OSPF', 'user', 'display ospf peer brief', 'Les voisins OSPF.', ['display ospf peer brief'], 'R'),
        ('OSPF', 'system', 'ospf N [router-id A.B.C.D]', 'Démarrer OSPF (mode ospf). Retirer d’abord les routes statiques.',
         ['ospf 1 router-id 1.1.1.1', 'area 0', 'network {net1} {wild1}'], 'R'),
        ('OSPF', 'ospf', 'area 0', 'La zone 0 (seule zone du lab).', ['ospf 1 router-id 1.1.1.1', 'area 0', 'network {net1} {wild1}'], 'R'),
        ('OSPF', 'ospf-area', 'network A.B.C.D JOKER', 'Activer OSPF sur les ports de ce réseau.',
         ['ospf 1 router-id 1.1.1.1', 'area 0', 'network {net1} {wild1}'], 'R'),
        ('OSPF', 'ospf', 'silent-interface PORT', 'Annoncer le port sans voisinage.',
         ['ospf 1 router-id 1.1.1.1', 'area 0', 'network {net0} {wild0}', 'network {net1} {wild1}', 'quit',
          'silent-interface {p0}'], 'R'),
        ('OSPF', 'interface', 'ospf cost N', 'Coût OSPF du port.',
         ['ospf 1 router-id 1.1.1.1', 'area 0', 'network {net1} {wild1}', 'quit', 'quit', 'interface {p1}', 'ospf cost 50'], 'R'),
        ('OSPF', 'interface', 'ospf network-type p2p|broadcast', 'Type de réseau OSPF du port.',
         ['ospf 1 router-id 1.1.1.1', 'area 0', 'network {net1} {wild1}', 'quit', 'quit', 'interface {p1}',
          'ospf network-type broadcast'], 'R'),
        ('OSPF', 'interface', 'ospf dr-priority N', 'Priorité pour l’élection du DR.',
         ['ospf 1 router-id 1.1.1.1', 'area 0', 'network {net1} {wild1}', 'quit', 'quit', 'interface {p1}',
          'ospf network-type broadcast', 'ospf dr-priority 10'], 'R'),
        ('OSPF', 'system', 'undo ospf N', 'Arrêter OSPF.', ['undo ospf 1'], 'R'),
        ('BGP', 'user', 'display bgp peer', 'Les voisins BGP et l’état des sessions.', ['display bgp peer'], 'R'),
        ('BGP', 'user', 'display bgp routing-table', 'La table BGP.', ['display bgp routing-table'], 'R'),
        ('BGP', 'system', 'bgp AS', 'Démarrer BGP dans cet AS (mode bgp ; il faut au moins un voisin).',
         ['bgp 65001', 'peer {gw} as-number 65002'], 'R'),
        ('BGP', 'bgp', 'router-id A.B.C.D', 'Identifiant BGP.', ['bgp 65001', 'peer {gw} as-number 65002', 'router-id 1.1.1.1'], 'R'),
        ('BGP', 'bgp', 'peer A.B.C.D as-number AS', 'Voisin eBGP (directement connecté, autre AS).',
         ['bgp 65001', 'peer {gw} as-number 65002'], 'R'),
        ('BGP', 'bgp', 'undo peer A.B.C.D', 'Supprimer un voisin.',
         ['bgp 65001', 'peer {gw} as-number 65002', 'peer {peer0} as-number 65010', 'undo peer {peer0}'], 'R'),
        ('BGP', 'bgp', 'ipv4-family unicast', 'Famille IPv4 (mode bgp-af-ipv4).',
         ['bgp 65001', 'peer {gw} as-number 65002', 'ipv4-family unicast'], 'R'),
        ('BGP', 'bgp-af-ipv4', 'network A.B.C.D MASQUE', 'Annoncer ce réseau (présent à l’identique dans la table).',
         ['bgp 65001', 'peer {gw} as-number 65002', 'ipv4-family unicast', 'network {net0} {mask0}'], 'R'),
        ('BGP', 'system', 'undo bgp AS', 'Arrêter BGP.', ['undo bgp 65001'], 'R'),
        ('VLAN', 'user', 'display vlan', 'Les VLAN et leurs ports.', ['display vlan'], 'S'),
        ('VLAN', 'system', 'vlan batch N [N…]', 'Créer des VLAN (10 20 ou 10 to 20).', ['vlan batch 30 40'], 'S'),
        ('VLAN', 'system', 'undo vlan N', 'Supprimer un VLAN.', ['vlan batch 30', 'undo vlan 30'], 'S'),
        ('VLAN', 'interface', 'port link-type access|trunk', 'Port d’accès ou trunk.', ['interface {p2}', 'port link-type trunk'], 'S'),
        ('VLAN', 'interface', 'port default vlan N', 'Le VLAN d’un port d’accès.',
         ['interface {p0}', 'port link-type access', 'port default vlan 20'], 'S'),
        ('VLAN', 'interface', 'port trunk pvid vlan N', 'Le VLAN natif du trunk.',
         ['interface {p2}', 'port link-type trunk', 'port trunk pvid vlan 10'], 'S'),
        ('VLAN', 'interface', 'port trunk allow-pass vlan LISTE|all', 'Les VLAN portés par le trunk (10 20 ou 10 to 20).',
         ['interface {p2}', 'port link-type trunk', 'port trunk allow-pass vlan 10 20'], 'S'),
    ] + _VRP_MORE,
    'junos': [
        ('Modes', 'operational', 'configure', 'Entrer en configuration (admin@R1#).', ['configure'], ALL),
        ('Modes', 'configuration', 'commit', 'Appliquer les lignes au nœud en marche.', ['commit'], ALL),
        ('Modes', 'configuration', 'commit check', 'Vérifier la configuration candidate sans l’appliquer.', ['commit check'], ALL),
        ('Modes', 'configuration', 'show', 'La configuration candidate, en accolades (show | display set : en lignes set).',
         ['show'], ALL),
        ('Modes', 'configuration', 'show | compare', 'Ce que le prochain commit change (+ ajouté, - retiré).', ['show | compare'],
         ALL),
        ('Modes', 'configuration', 'edit HIÉRARCHIE', 'Se placer dans une hiérarchie : les set suivants en partent.',
         ['edit protocols ospf'], ALL),
        ('Modes', 'configuration', 'up | top', 'Remonter d’un niveau, ou tout en haut ([edit]).', ['top'], ALL),
        ('Modes', 'configuration', 'rollback 0', 'Abandonner les changements pas encore validés.', ['rollback 0'], ALL),
        ('Modes', 'configuration', 'run COMMANDE', 'Une commande opérationnelle sans quitter la configuration.', ['run show route'],
         ALL),
        ('Modes', 'configuration', 'exit', 'Remonter au niveau d’avant, puis quitter (les lignes non validées sont abandonnées).',
         ['exit'], ALL),
        ('Vérification', 'operational', 'show configuration', 'La configuration validée, en accolades (| display set : en lignes set).',
         ['show configuration'], ALL),
        ('Vérification', 'operational', 'show version', 'Le nom, le modèle et la version de Junos.', ['show version'], ALL),
        ('Vérification', 'operational', 'show system uptime', 'L’heure, le démarrage et la durée de fonctionnement.',
         ['show system uptime'], ALL),
        ('Vérification', 'operational', 'show interfaces terse', 'Les ports, leur adresse et leur état.', ['show interfaces terse'], ALL),
        ('Vérification', 'operational', 'show route', 'La table de routage réelle.', ['show route'], ALL),
        ('Vérification', 'operational', 'show arp [no-resolve]', 'La table ARP : adresses voisines apprises et leur MAC.',
         ['show arp'], ALL),
        ('Vérification', 'operational', 'show route | match TEXTE', 'Filtrer une sortie : match, except, find, last N, count.',
         ['show route | match {gw}'], ALL),
        ('Vérification', 'operational', 'ping A.B.C.D', 'Envoyer des échos ICMP.', ['ping {gw}'], ALL),
        ('Vérification', 'operational', 'ping A.B.C.D count N', 'N échos (1 à 100).', ['ping {gw} count 3'], ALL),
        ('Vérification', 'operational', 'ping A.B.C.D rapid', 'Un ! par écho reçu, un . par écho perdu.', ['ping {gw} rapid'], ALL),
        ('Vérification', 'operational', 'traceroute A.B.C.D [no-resolve]', 'Le chemin jusqu’à la destination, routeur par routeur.',
         ['traceroute {gw}'], ALL),
        ('Système', 'configuration', 'set system host-name NOM', 'Nom (il doit rester celui du lab).',
         ['set system host-name {name}'], ALL),
        ('Interfaces', 'configuration', 'set interfaces PORT unit 0 family inet address A.B.C.D/N', 'Adresse IPv4 du port.',
         ['set interfaces {p0} unit 0 family inet address {ip0}/{len0}'], 'RF'),
        ('Routage statique', 'configuration', 'set routing-options static route RÉSEAU/N next-hop A.B.C.D', 'Route statique.',
         ['set routing-options static route 10.99.0.0/16 next-hop {gw}'], 'RF'),
        ('Routage statique', 'configuration', 'delete routing-options static route RÉSEAU/N', 'Supprimer une route statique.',
         ['set routing-options static route 10.99.0.0/16 next-hop {gw}', 'delete routing-options static route 10.99.0.0/16'], 'R'),
        ('Routage', 'configuration', 'set routing-options router-id A.B.C.D', 'Identifiant du routeur (OSPF et BGP).',
         ['set protocols ospf area 0.0.0.0 interface {p1}.0', 'set routing-options router-id 1.1.1.1'], 'R'),
        ('OSPF', 'operational', 'show ospf neighbor', 'Les voisins OSPF.', ['show ospf neighbor'], 'R'),
        ('OSPF', 'configuration', 'set protocols ospf area 0.0.0.0 interface PORT.0', 'Activer OSPF sur le port.',
         ['set protocols ospf area 0.0.0.0 interface {p1}.0'], 'R'),
        ('OSPF', 'configuration', 'set protocols ospf area 0.0.0.0 interface PORT.0 passive', 'Annoncer le port sans voisinage.',
         ['set protocols ospf area 0.0.0.0 interface {p1}.0', 'set protocols ospf area 0.0.0.0 interface {p0}.0 passive'], 'R'),
        ('OSPF', 'configuration', 'set protocols ospf area 0.0.0.0 interface PORT.0 metric N', 'Coût OSPF du port.',
         ['set protocols ospf area 0.0.0.0 interface {p1}.0 metric 50'], 'R'),
        ('OSPF', 'configuration', 'set protocols ospf area 0.0.0.0 interface PORT.0 interface-type p2p', 'Lien point à point.',
         ['set protocols ospf area 0.0.0.0 interface {p1}.0 interface-type p2p'], 'R'),
        ('OSPF', 'configuration', 'set protocols ospf area 0.0.0.0 interface PORT.0 priority N', 'Priorité pour l’élection du DR.',
         ['set protocols ospf area 0.0.0.0 interface {p1}.0 interface-type broadcast',
          'set protocols ospf area 0.0.0.0 interface {p1}.0 priority 10'], 'R'),
        ('OSPF', 'configuration', 'delete protocols ospf', 'Arrêter OSPF.', ['delete protocols ospf'], 'R'),
        ('BGP', 'operational', 'show bgp summary', 'Les voisins BGP et l’état des sessions.', ['show bgp summary'], 'R'),
        ('BGP', 'configuration', 'set routing-options autonomous-system AS', 'Le numéro d’AS du routeur.',
         ['set routing-options autonomous-system 65001', 'set protocols bgp group EBGP type external',
          'set protocols bgp group EBGP neighbor {gw} peer-as 65002'], 'R'),
        ('BGP', 'configuration', 'set protocols bgp group NOM type external', 'Un groupe de voisins eBGP.',
         ['set routing-options autonomous-system 65001', 'set protocols bgp group EBGP type external',
          'set protocols bgp group EBGP neighbor {gw} peer-as 65002'], 'R'),
        ('BGP', 'configuration', 'set protocols bgp group NOM neighbor A.B.C.D peer-as AS', 'Un voisin eBGP et son AS.',
         ['set routing-options autonomous-system 65001', 'set protocols bgp group EBGP neighbor {gw} peer-as 65002'], 'R'),
        ('BGP', 'configuration', 'set protocols bgp group NOM peer-as AS', 'L’AS commun aux voisins du groupe.',
         ['set routing-options autonomous-system 65001', 'set protocols bgp group EBGP peer-as 65002',
          'set protocols bgp group EBGP neighbor {gw}'], 'R'),
        ('BGP', 'configuration', 'set protocols bgp group NOM export POLITIQUE', 'Annoncer ce que la politique accepte.',
         ['set routing-options autonomous-system 65001', 'set protocols bgp group EBGP neighbor {gw} peer-as 65002',
          'set policy-options policy-statement LAN term 1 from route-filter {net0}/{len0} exact',
          'set policy-options policy-statement LAN term 1 then accept', 'set protocols bgp group EBGP export LAN'], 'R'),
        ('BGP', 'configuration', 'set policy-options policy-statement NOM term T from route-filter RÉSEAU/N exact',
         'Le réseau qu’une politique d’export annonce (présent à l’identique dans la table).',
         ['set routing-options autonomous-system 65001', 'set protocols bgp group EBGP neighbor {gw} peer-as 65002',
          'set policy-options policy-statement LAN term 1 from route-filter {net0}/{len0} exact',
          'set policy-options policy-statement LAN term 1 then accept', 'set protocols bgp group EBGP export LAN'], 'R'),
        ('BGP', 'configuration', 'set policy-options policy-statement NOM term T then accept', 'Accepter ce que le terme sélectionne.',
         ['set routing-options autonomous-system 65001', 'set protocols bgp group EBGP neighbor {gw} peer-as 65002',
          'set policy-options policy-statement LAN term 1 from route-filter {net0}/{len0} exact',
          'set policy-options policy-statement LAN term 1 then accept', 'set protocols bgp group EBGP export LAN'], 'R'),
        ('BGP', 'configuration', 'delete protocols bgp', 'Arrêter BGP.', ['delete protocols bgp'], 'R'),
    ],
    'panos': [
        ('Modes', 'operational', 'configure', 'Entrer en configuration (admin@FW1#).', ['configure'], 'F'),
        ('Modes', 'configuration', 'commit', 'Appliquer les lignes au nœud en marche.', ['commit'], 'F'),
        ('Modes', 'configuration', 'exit', 'Quitter (les lignes non validées sont abandonnées).', ['exit'], 'F'),
        ('Vérification', 'operational', 'show config running', 'La configuration courante (lignes set).', ['show config running'], 'F'),
        ('Vérification', 'operational', 'show system info', 'Le nom, le modèle, la version de PAN-OS et la durée de '
         'fonctionnement.', ['show system info'], 'F'),
        ('Vérification', 'operational', 'show clock', 'L’heure du pare-feu.', ['show clock'], 'F'),
        ('Vérification', 'operational', 'show interface all', 'Les ports et leur adresse.', ['show interface all'], 'F'),
        ('Vérification', 'operational', 'show routing route', 'La table de routage réelle.', ['show routing route'], 'F'),
        ('Vérification', 'operational', 'show arp all', 'La table ARP : adresses voisines apprises et leur MAC.', ['show arp all'],
         'F'),
        ('Vérification', 'operational', 'ping host A.B.C.D', 'Envoyer des échos ICMP.', ['ping host {gw}'], 'F'),
        ('Vérification', 'operational', 'traceroute host A.B.C.D', 'Le chemin jusqu’à la destination, routeur par routeur.',
         ['traceroute host {gw}'], 'F'),
        ('Système', 'configuration', 'set deviceconfig system hostname NOM', 'Nom (il doit rester celui du lab).',
         ['set deviceconfig system hostname {name}'], 'F'),
        ('Interfaces', 'configuration', 'set network interface ethernet PORT layer3 ip A.B.C.D/N', 'Adresse IPv4 du port.',
         ['set network interface ethernet {p0} layer3 ip {ip0}/{len0}'], 'F'),
        ('Zones', 'configuration', 'set zone NOM network layer3 PORT', 'Une zone de sécurité (un port par zone).',
         ['set zone inside network layer3 {p0}', 'set zone outside network layer3 {p1}'], 'F'),
        ('Routage statique', 'configuration',
         'set network virtual-router default routing-table ip static-route NOM destination RÉSEAU/N nexthop ip-address A.B.C.D',
         'Route statique.', ['set network virtual-router default routing-table ip static-route vers-lab destination 10.99.0.0/16 '
                             'nexthop ip-address {gw}'], 'F'),
        ('Politique', 'configuration', 'set rulebase security rules NOM from ZONE to ZONE source any destination any '
         'application any service any|service-http|service-https|tcp-N|udp-N action allow|deny',
         'Une règle de sécurité (évaluées dans l’ordre, refus par défaut).',
         ['set zone inside network layer3 {p0}', 'set zone outside network layer3 {p1}',
          'set rulebase security rules web from inside to outside source any destination any application any '
          'service service-http action allow'], 'F'),
        ('Politique', 'configuration', 'delete rulebase security rules NOM', 'Supprimer une règle.',
         ['set zone inside network layer3 {p0}', 'set zone outside network layer3 {p1}',
          'set rulebase security rules web from inside to outside source any destination any application any '
          'service service-http action allow', 'delete rulebase security rules web'], 'F'),
    ],
    'fortios': [
        ('Vérification', 'exec', 'show full-configuration', 'La configuration courante (blocs config … end).',
         ['show full-configuration'], 'F'),
        ('Vérification', 'exec', 'get system status', 'La version de FortiOS, le nom, le mode et l’heure.', ['get system status'],
         'F'),
        ('Vérification', 'exec', 'get system interface', 'Les ports et leur adresse.', ['get system interface'], 'F'),
        ('Vérification', 'exec', 'get router info routing-table all', 'La table de routage réelle.',
         ['get router info routing-table all'], 'F'),
        ('Vérification', 'exec', 'get system arp', 'La table ARP : adresses voisines apprises et leur MAC.', ['get system arp'],
         'F'),
        ('Vérification', 'exec', 'execute ping A.B.C.D', 'Envoyer des échos ICMP.', ['execute ping {gw}'], 'F'),
        ('Vérification', 'exec', 'execute traceroute A.B.C.D', 'Le chemin jusqu’à la destination, routeur par routeur.',
         ['execute traceroute {gw}'], 'F'),
        ('Système', 'config', 'config system global / set hostname NOM / end', 'Nom (il doit rester celui du lab).',
         ['config system global', 'set hostname {name}', 'end'], 'F'),
        ('Interfaces', 'config', 'config system interface / edit PORT / set ip A.B.C.D MASQUE / next / end', 'Adresse IPv4 du port.',
         ['config system interface', 'edit {p0}', 'set ip {ip0} {mask0}', 'next', 'end'], 'F'),
        ('Routage statique', 'config', 'config router static / edit N / set dst RÉSEAU MASQUE / set gateway A.B.C.D / '
         'set device PORT / next / end', 'Route statique.',
         ['config router static', 'edit 1', 'set dst 10.99.0.0 255.255.0.0', 'set gateway {gw}', 'set device {p1}',
          'next', 'end'], 'F'),
        ('Politique', 'config', 'config firewall policy / edit N / set srcintf / set dstintf / set srcaddr / set dstaddr / '
         'set action accept|deny / set service / set schedule always / [set nat enable] / next / end',
         'Une politique de sécurité (dans l’ordre, refus par défaut) ; nat enable masque la source.',
         ['config firewall policy', 'edit 3', 'set name web', 'set srcintf {p0}', 'set dstintf {p1}', 'set srcaddr all',
          'set dstaddr all', 'set action accept', 'set service HTTP', 'set schedule always', 'set nat enable', 'next', 'end'], 'F'),
        ('Politique', 'config', 'config firewall policy / delete N / end', 'Supprimer une politique.',
         ['config firewall policy', 'delete 1', 'end'], 'F'),
        ('NAT', 'config', 'config firewall vip / edit NOM / set extip / set mappedip / set extintf / [set portforward enable / '
         'set protocol tcp / set extport / set mappedport] / next / end', 'Une Virtual IP : NAT de destination (publication).',
         ['config firewall vip', 'edit web', 'set extip {ip1}', 'set mappedip {h0a}', 'set extintf {p1}',
          'set portforward enable', 'set protocol tcp', 'set extport 8080', 'set mappedport 80', 'next', 'end'], 'F'),
        ('DHCP', 'config', 'config system dhcp server / edit 1 / set interface / set default-gateway / set netmask / '
         'set dns-server1 / config ip-range / edit 1 / set start-ip / set end-ip / next / end / next / end',
         'Serveur DHCP sur un port (un seul serveur).',
         ['config system dhcp server', 'edit 1', 'set interface {p0}', 'set default-gateway {ip0}', 'set netmask {mask0}',
          'set dns-server1 {h0b}', 'config ip-range', 'edit 1', 'set start-ip {h0a}', 'set end-ip {h0b}', 'next',
          'end', 'next', 'end'], 'F'),
    ],
    'routeros': [
        ('Vérification', 'exec', '/export', 'La configuration courante.', ['/export'], 'RS'),
        ('Vérification', 'exec', '/system identity print', 'Le nom de l’équipement.', ['/system identity print'], 'RS'),
        ('Vérification', 'exec', '/system resource print', 'La durée de fonctionnement, la version, la mémoire, la carte.',
         ['/system resource print'], 'RS'),
        ('Vérification', 'exec', '/system clock print', 'L’heure et la date de l’équipement.', ['/system clock print'], 'RS'),
        ('Vérification', 'exec', '/interface print', 'Les ports et leur état.', ['/interface print'], 'RS'),
        ('Vérification', 'exec', '/ip address print', 'Les adresses des ports.', ['/ip address print'], 'RS'),
        ('Vérification', 'exec', '/ip route print', 'La table de routage réelle.', ['/ip route print'], 'RS'),
        ('Vérification', 'exec', '/ip arp print', 'La table ARP : adresses voisines apprises et leur MAC.', ['/ip arp print'], 'RS'),
        ('Vérification', 'exec', '/ping A.B.C.D', 'Envoyer des échos ICMP.', ['/ping {gw}'], 'RS'),
        ('Vérification', 'exec', '/tool traceroute A.B.C.D', 'Le chemin jusqu’à la destination : un saut par ligne, sa perte et '
         'ses temps.', ['/tool traceroute {gw}'], 'RS'),
        ('Système', 'config', '/system identity set name=NOM', 'Nom (il doit rester celui du lab).',
         ['/system identity set name={name}'], 'RS'),
        ('Interfaces', 'config', '/ip address add address=A.B.C.D/N interface=PORT', 'Adresse IPv4 du port (appliquée aussitôt).',
         ['/ip address add address={ip0}/{len0} interface={p0}'], 'R'),
        ('Routage statique', 'config', '/ip route add dst-address=RÉSEAU/N gateway=A.B.C.D', 'Route statique.',
         ['/ip route add dst-address=10.99.0.0/16 gateway={gw}'], 'R'),
        ('Routage statique', 'config', '/ip route remove [find dst-address=RÉSEAU/N]', 'Supprimer une route statique.',
         ['/ip route add dst-address=10.99.0.0/16 gateway={gw}', '/ip route remove [find dst-address=10.99.0.0/16]'], 'R'),
        ('DHCP', 'exec', '/ip pool print', 'Les pools d’adresses et leurs plages.', ['/ip pool print'], 'R'),
        ('DHCP', 'exec', '/ip pool used print', 'Les adresses que le serveur DHCP a données, pool par pool.', ['/ip pool used print'], 'R'),
        ('DHCP', 'exec', '/ip dhcp-server print', 'Les serveurs DHCP : leur port, leur pool, leur bail (X : désactivé).',
         ['/ip dhcp-server print'], 'R'),
        ('DHCP', 'exec', '/ip dhcp-server network print', 'La passerelle et les serveurs DNS donnés aux clients de chaque réseau.',
         ['/ip dhcp-server network print'], 'R'),
        ('DHCP', 'exec', '/ip dhcp-server lease print', 'Les baux : les statiques, puis ceux que le serveur a donnés (D).',
         ['/ip dhcp-server lease print'], 'R'),
        ('DHCP', 'exec', '/ip dhcp-relay print', 'Les relais DHCP et le serveur de chacun.', ['/ip dhcp-relay print'], 'R'),
        ('DHCP', 'config', '/ip pool add name=NOM ranges=A.B.C.D-A.B.C.D', 'Un pool : la plage d’adresses à distribuer.',
         ['/ip pool add name=lan ranges={h0a}-{h0b}'], 'R'),
        ('DHCP', 'config', '/ip dhcp-server add name=NOM interface=PORT address-pool=NOM disabled=no',
         'Le serveur DHCP du port (RouterOS l’ajoute désactivé : disabled=no le met en marche).',
         ['/ip pool add name=lan ranges={h0a}-{h0b}', '/ip dhcp-server add address-pool=lan disabled=no interface={p0} name=dhcp-lan',
          '/ip dhcp-server network add address={net0}/{len0} gateway={ip0}'], 'R'),
        ('DHCP', 'config', '/ip dhcp-server network add address=RÉSEAU/N gateway=A.B.C.D dns-server=A.B.C.D',
         'La passerelle et le DNS que reçoivent les clients de ce réseau.',
         ['/ip dhcp-server network add address={net0}/{len0} dns-server={ip0} gateway={ip0}'], 'R'),
        ('DHCP', 'config', '/ip dhcp-server set NOM lease-time=DURÉE', 'La durée du bail (10m par défaut ; 1h, 1d…).',
         ['/ip pool add name=lan ranges={h0a}-{h0b}', '/ip dhcp-server add address-pool=lan disabled=no interface={p0} name=dhcp-lan',
          '/ip dhcp-server set dhcp-lan lease-time=1h'], 'R'),
        ('DHCP', 'config', '/ip dhcp-server disable|enable NOM', 'Arrêter ou remettre en marche un serveur.',
         ['/ip pool add name=lan ranges={h0a}-{h0b}', '/ip dhcp-server add address-pool=lan disabled=no interface={p0} name=dhcp-lan',
          '/ip dhcp-server disable dhcp-lan'], 'R'),
        ('DHCP', 'config', '/ip dhcp-server lease add address=A.B.C.D mac-address=MAC',
         'Un bail statique : ce client reçoit toujours cette adresse.',
         ['/ip dhcp-server lease add address={h0a} mac-address=02:00:00:00:00:10'], 'R'),
        ('DHCP', 'config', '/ip dhcp-relay add interface=PORT dhcp-server=A.B.C.D disabled=no',
         'Relais DHCP : les demandes reçues sur le port vont au serveur A.B.C.D (relais ajouté désactivé sans disabled=no).',
         ['/ip dhcp-relay add dhcp-server={gw} disabled=no interface={p0}'], 'R'),
        ('NAT', 'exec', '/ip firewall nat print', 'Les règles de NAT, dans l’ordre où elles s’appliquent.', ['/ip firewall nat print'],
         'R'),
        ('NAT', 'exec', '/ip firewall connection print', 'Les connexions suivies ; les traduites sont marquées s (srcnat) ou d (dstnat).',
         ['/ip firewall connection print'], 'R'),
        ('NAT', 'config', '/ip firewall nat add chain=srcnat action=masquerade out-interface=PORT',
         'Masquerade : le LAN sort avec l’adresse du port de sortie.',
         ['/ip firewall nat add action=masquerade chain=srcnat out-interface={p1}'], 'R'),
        ('NAT', 'config', '/ip firewall nat add chain=srcnat action=src-nat src-address=RÉSEAU/N to-addresses=A.B.C.D',
         'NAT source vers une adresse choisie (out-interface=PORT : sur ce port seulement).',
         ['/ip firewall nat add action=src-nat chain=srcnat out-interface={p1} src-address={net0}/{len0} to-addresses={ip1}'], 'R'),
        ('NAT', 'config', '/ip firewall nat add chain=dstnat action=dst-nat protocol=tcp dst-port=N to-addresses=A.B.C.D to-ports=N',
         'Redirection de port : publier un serveur du LAN (in-interface=PORT : le port d’arrivée).',
         ['/ip firewall nat add action=dst-nat chain=dstnat dst-port=8080 in-interface={p1} protocol=tcp to-addresses={peer0} '
          'to-ports=80'], 'R'),
        ('NAT', 'config', '/ip firewall nat remove N', 'Retirer une règle (son numéro dans print).',
         ['/ip firewall nat add action=masquerade chain=srcnat out-interface={p1}', '/ip firewall nat remove 0'], 'R'),
        ('RIP', 'exec', '/routing rip route print', 'Les routes RIP : les réseaux des ports (C), puis celles apprises (R).',
         ['/routing rip route print'], 'R'),
        ('RIP', 'exec', '/routing rip print', 'Les réglages de RIP : ce qu’il redistribue (rien) et ses minuteries.',
         ['/routing rip print'], 'R'),
        ('RIP', 'exec', '/routing rip network print', 'Les réseaux où RIP tourne.', ['/routing rip network print'], 'R'),
        ('RIP', 'exec', '/routing rip interface print', 'Les ports réglés : passifs ou non.', ['/routing rip interface print'], 'R'),
        ('RIP', 'config', '/routing rip network add network=RÉSEAU/N', 'RIP (version 2) sur les ports de ce réseau, qui l’annoncent.',
         ['/routing rip network add network={net0}/{len0}', '/routing rip network add network={net1}/{len1}'], 'R'),
        ('RIP', 'config', '/routing rip interface add interface=PORT passive=yes',
         'Port passif : son réseau est annoncé, il n’envoie pas de mises à jour.',
         ['/routing rip network add network={net0}/{len0}', '/routing rip interface add interface={p0} passive=yes'], 'R'),
        ('OSPF', 'exec', '/routing ospf neighbor print', 'Les voisins OSPF et l’état de l’adjacence (Full).',
         ['/routing ospf neighbor print'], 'R'),
        ('OSPF', 'exec', '/routing ospf interface print', 'Les ports où OSPF tourne : coût, priorité, type de réseau.',
         ['/routing ospf interface print'], 'R'),
        ('OSPF', 'exec', '/routing ospf network print', 'Les réseaux annoncés (zone backbone).', ['/routing ospf network print'], 'R'),
        ('OSPF', 'exec', '/routing ospf instance print', 'L’instance par défaut et son identifiant de routeur.',
         ['/routing ospf instance print'], 'R'),
        ('OSPF', 'config', '/routing ospf network add network=RÉSEAU/N area=backbone', 'OSPF sur les ports de ce réseau (zone backbone).',
         ['/routing ospf network add area=backbone network={net1}/{len1}'], 'R'),
        ('OSPF', 'config', '/routing ospf instance set default router-id=A.B.C.D', 'L’identifiant du routeur.',
         ['/routing ospf network add area=backbone network={net1}/{len1}', '/routing ospf instance set default router-id=1.1.1.1'], 'R'),
        ('OSPF', 'config', '/routing ospf interface add interface=PORT cost=N passive=yes|no network-type=broadcast|point-to-point '
         'priority=N', 'Le coût, le mode passif, le type de réseau et la priorité d’un port.',
         ['/routing ospf network add area=backbone network={net1}/{len1}',
          '/routing ospf interface add cost=50 interface={p1} network-type=broadcast priority=10'], 'R'),
        ('Accès distant', 'exec', '/user print', 'Les comptes qui peuvent se connecter en Telnet ou en SSH.', ['/user print'], 'R'),
        ('Accès distant', 'exec', '/ip service print', 'Les services (telnet, ssh…), leur port et d’où ils acceptent.',
         ['/ip service print'], 'R'),
        ('Accès distant', 'config', '/user add name=NOM group=full|read|write password=MOT', 'Un compte pour Telnet et SSH.',
         ['/user add group=full name=bob password=Lab123'], 'R'),
        ('Accès distant', 'config', '/user set admin password=MOT', 'Le mot de passe d’admin (vide sur un RouterOS neuf).',
         ['/user set admin password=Lab123'], 'R'),
        ('Accès distant', 'config', '/ip service disable telnet|ssh', 'Fermer un service (enable : le rouvrir).',
         ['/ip service disable telnet'], 'R'),
        ('Accès distant', 'config', '/ip service set telnet|ssh address=RÉSEAU/N', 'N’accepter un service que depuis ce réseau.',
         ['/ip service set ssh address={net0}/{len0}'], 'R'),
    ],
    'shell': [
        ('Vérification', 'shell', 'ip addr', 'Les ports et leurs adresses (sortie BusyBox).', ['ip addr'], 'H'),
        ('Vérification', 'shell', 'ip route', 'La table de routage du nœud.', ['ip route'], 'H'),
        ('Vérification', 'shell', 'ifconfig', 'Les ports en service : MAC, adresse, masque et compteurs (sortie BusyBox).', ['ifconfig'],
         'H'),
        ('Vérification', 'shell', 'ip link', 'Les ports et leur adresse MAC.', ['ip link'], 'H'),
        ('Vérification', 'shell', 'ping A.B.C.D', 'Envoyer 4 échos ICMP.', ['ping {gw}'], 'H'),
        ('Vérification', 'shell', 'traceroute A.B.C.D', 'Le chemin jusqu’à la destination, routeur par routeur.', ['traceroute {gw}'],
         'H'),
        ('Vérification', 'shell', 'tracert A.B.C.D', 'Le même chemin, affiché comme sur un PC Windows (Packet Tracer).',
         ['tracert {gw}'], 'H'),
        ('Vérification', 'shell', 'ipconfig', 'Adresse, masque et passerelle du PC (comme sur un PC Windows).', ['ipconfig'], 'H'),
        ('Vérification', 'shell', 'ipconfig /all', 'Avec l’adresse MAC et le DHCP.', ['ipconfig /all'], 'H'),
        ('Vérification', 'shell', 'arp -a', 'La table ARP du PC (voisins et leur adresse MAC).', ['arp -a'], 'H'),
        ('Vérification', 'shell', 'ip neigh', 'La même table, comme Linux l’écrit.', ['ip neigh'], 'H'),
        ('Accès distant', 'shell', 'telnet A.B.C.D', 'Se connecter en Telnet à un routeur ou un switch (exit pour revenir).',
         ['telnet {gw}'], 'H'),
        ('Accès distant', 'shell', 'ssh -l NOM A.B.C.D', 'Se connecter en SSH (le compte username du routeur).',
         ['ssh -l admin {gw}'], 'H'),
        ('Adressage', 'shell', 'ip addr add A.B.C.D/N dev PORT', 'Donner une adresse IPv4 au port (appliquée aussitôt).',
         ['ip addr add 192.0.2.10/24 dev {p0}'], 'H'),
        ('Adressage', 'shell', 'ip addr del A.B.C.D/N dev PORT', 'Retirer l’adresse du port.', ['ip addr del {ip0}/{len0} dev {p0}'], 'H'),
        ('Adressage', 'shell', 'ip route add default via A.B.C.D', 'La passerelle par défaut (sur le réseau du port).',
         ['ip route add default via {peer0}'], 'H'),
        ('Adressage', 'shell', 'ip route add RÉSEAU/N via A.B.C.D', 'Une route statique.', ['ip route add 10.99.0.0/16 via {peer0}'], 'H'),
        ('Adressage', 'shell', 'ip route del default|RÉSEAU/N via A.B.C.D', 'Supprimer une route.',
         ['ip route del default via {peer0}'], 'H'),
        ('Services', 'shell', 'nslookup NOM [SERVEUR]', 'Demander l’adresse d’un nom au serveur DNS du poste (ou à SERVEUR).',
         ['nslookup www.lab.local'], 'H'),
        ('Services', 'shell', 'ping NOM', 'Ping vers un nom (résolu par le serveur DNS du poste).', ['ping www.lab.local'], 'H'),
        ('Services', 'shell', 'curl http://ADRESSE/PAGE',
         'Afficher une page d’un serveur web (nom ou adresse ; curl -i : avec les en-têtes).',
         ['curl http://{gw}/'], 'H'),
        ('Services', 'shell', 'wget -qO- http://ADRESSE/PAGE', 'La même page, avec wget.', ['wget -qO- http://{gw}/'], 'H'),
        ('Services', 'shell', 'logread', 'Les messages reçus par le service Syslog du serveur.', ['logread'], 'H'),
        ('Services', 'shell', 'ls -l /tftpboot', 'Les fichiers du service TFTP du serveur (cat /tftpboot/NOM pour en lire un).',
         ['ls -l /tftpboot'], 'H'),
        ('Système', 'shell', 'hostname', 'Le nom du nœud.', ['hostname'], 'H'),
        ('Système', 'shell', 'clear', 'Effacer l’écran du terminal.', ['clear'], 'H'),
        ('Système', 'shell', 'exit', 'Fermer le terminal.', ['exit'], 'H'),
    ],
}
# A Windows PC or server (its model): the Command Prompt's commands, in place of the Linux shell's.
WINDOWS = [
    ('Vérification', 'shell', 'ipconfig', 'Adresse IPv4, masque et passerelle de chaque carte réseau.', ['ipconfig'], 'H'),
    ('Vérification', 'shell', 'ipconfig /all', 'Avec l’adresse physique (MAC), le DHCP et le nom du PC.', ['ipconfig /all'], 'H'),
    ('Vérification', 'shell', 'ping A.B.C.D', 'Envoyer 4 échos ICMP (ping -n N A.B.C.D : N échos).', ['ping {gw}'], 'H'),
    ('Vérification', 'shell', 'tracert A.B.C.D', 'Le chemin jusqu’à la destination, routeur par routeur.', ['tracert {gw}'], 'H'),
    ('Vérification', 'shell', 'pathping A.B.C.D', 'Le chemin, puis la perte de paquets à chaque saut.', ['pathping {gw}'], 'H'),
    ('Vérification', 'shell', 'arp -a', 'La table ARP du PC (voisins et leur adresse physique).', ['arp -a'], 'H'),
    ('Vérification', 'shell', 'route print', 'La table de routage du PC.', ['route print'], 'H'),
    ('Vérification', 'shell', 'netstat -an', 'Les connexions et les ports en écoute (lab démarré).', ['netstat -an'], 'H'),
    ('Adressage', 'shell', 'netsh interface ip set address "Ethernet" static A.B.C.D MASQUE PASSERELLE',
     'Une adresse fixe, son masque et la passerelle de la carte.',
     ['netsh interface ip set address "Ethernet" static 192.0.2.10 255.255.255.0 {peer0}'], 'H'),
    ('Adressage', 'shell', 'netsh interface ip set address "Ethernet" dhcp', 'L’adresse donnée par un serveur DHCP.',
     ['netsh interface ip set address "Ethernet" dhcp'], 'H'),
    ('Adressage', 'shell', 'netsh interface ip set dns "Ethernet" static A.B.C.D', 'Le serveur DNS de la carte.',
     ['netsh interface ip set dns "Ethernet" static {peer0}'], 'H'),
    ('Adressage', 'shell', 'netsh interface ip show config', 'La configuration IP de chaque carte.', ['netsh interface ip show config'],
     'H'),
    ('Adressage', 'shell', 'ipconfig /release', 'Rendre l’adresse obtenue par DHCP.', ['ipconfig /release'], 'H'),
    ('Adressage', 'shell', 'ipconfig /renew', 'Demander une adresse au serveur DHCP.', ['ipconfig /renew'], 'H'),
    ('Accès distant', 'shell', 'telnet A.B.C.D', 'Se connecter en Telnet à un routeur ou un switch (exit pour revenir).',
     ['telnet {gw}'], 'H'),
    ('Accès distant', 'shell', 'ssh -l NOM A.B.C.D', 'Se connecter en SSH (le compte username du routeur).', ['ssh -l admin {gw}'], 'H'),
    ('Services', 'shell', 'nslookup NOM [SERVEUR]', 'Demander l’adresse d’un nom au serveur DNS du PC (ou à SERVEUR).',
     ['nslookup www.lab.local'], 'H'),
    ('Services', 'shell', 'ping NOM', 'Ping vers un nom (résolu par le serveur DNS du PC).', ['ping www.lab.local'], 'H'),
    ('Services', 'shell', 'curl http://ADRESSE/PAGE', 'Afficher une page d’un serveur web (nom ou adresse).', ['curl http://{gw}/'], 'H'),
    ('Système', 'shell', 'hostname', 'Le nom du PC.', ['hostname'], 'H'),
    ('Système', 'shell', 'ver', 'La version de Windows.', ['ver'], 'H'),
    ('Système', 'shell', 'cls', 'Effacer l’écran.', ['cls'], 'H'),
    ('Système', 'shell', 'exit', 'Fermer l’invite de commandes.', ['exit'], 'H'),
]

# The prompt suffix and catalogue mode each context-entering line gives, per dialect (line order matters).
CONTEXTS = {
    'ios': [(r'interface range .+', 'config-if-range'), (r'interface \S+\.\d+', 'config-subif'), (r'interface .+', 'config-if'),
            (r'line (con|console|vty|aux) .+', 'config-line'), (r'router rip', 'config-rip'), (r'router eigrp \d+', 'config-eigrp'),
            (r'vlan \d+', 'config-vlan'),
            (r'router (ospf|bgp) \d+', 'config-router'),
            (r'ip access-list extended \S+', 'config-ext-nacl'), (r'ip dhcp pool \S+', 'dhcp-config')],
    'vrp': [(r'interface .+', 'interface'), (r'ospf \d+.*', 'ospf'), (r'area \S+', 'ospf-area'), (r'bgp \d+', 'bgp'),
            (r'ipv4-family( unicast)?', 'bgp-af-ipv4'), (r'acl (number )?2\d{3}( match-order config)?', 'acl-basic'),
            (r'acl (number )?3\d{3}( match-order config)?', 'acl-adv'), (r'acl name \S+( advance| 3\d{3})?', 'acl-adv'),
            (r'ip pool \S+', 'ip-pool'), (r'rip( \d+)?', 'rip'), (r'user-interface (con|console|vty) \d+( \d+)?', 'ui'),
            (r'aaa', 'aaa'), (r'vlan \d+', 'vlan')],
}
CONTEXTS['eos'] = CONTEXTS['ios']
VRP_PARENT = {'ospf-area': 'ospf', 'bgp-af-ipv4': 'bgp', 'interface': 'system', 'ospf': 'system', 'bgp': 'system',
              'acl-basic': 'system', 'acl-adv': 'system', 'ip-pool': 'system', 'rip': 'system', 'ui': 'system', 'aaa': 'system',
              'vlan': 'system'}


def syntax_of(node):
    """The catalogue a node uses: its vendor syntax, or 'shell' for hosts and generic Linux nodes."""
    if node.get('role') == 'host':
        return 'shell'
    return vendor_config.dialect(node) or 'shell'


def _role_letter(node):
    return {'router': ROUTER, 'switch': SWITCH, 'firewall': FIREWALL}.get(node.get('role'), 'H')


LAYER3_ONLY = ('ip routing',)  # and the « Routage inter-VLAN » topic


def entries(node):
    """The node's catalogue: [{'topic', 'mode', 'syntax', 'help', 'example'}], examples with its own port names."""
    syntax = syntax_of(node)
    shown = vendor_config.port_names(node) if syntax != 'shell' else {p: p for p in node.get('interfaces', {})}
    values = placeholders(node, shown)
    letter = _role_letter(node)
    from .svi import layer3
    layer2 = node.get('role') == 'switch' and node.get('runtime') == 'firecracker' and not layer3(node)
    from .service_commands import windows
    found = []
    for topic, mode, text, explanation, example, roles in (WINDOWS if syntax == 'shell' and windows(node) else CATALOGUES[syntax]):
        if syntax != 'shell' and letter not in roles:
            continue
        if layer2 and (text in LAYER3_ONLY or topic == 'Routage inter-VLAN'):
            continue  # a 2960 refuses them, as on IOS; a 9200L routes
        found.append({'topic': topic, 'mode': mode, 'syntax': text, 'help': explanation,
                      'example': [line.format(**values) for line in example]})
    return found


def placeholders(node, shown):
    """The values examples are written with: the node's port names, its networks and a next hop on its second port."""
    ports = list(shown.values()) + ['PORT'] * 3
    values = {'p0': ports[0], 'p1': ports[1], 'p2': ports[2], 'name': node.get('name', 'R1')}
    found = [ipaddress.IPv4Interface(a) for a in node.get('interfaces', {}).values() if a and '/' in a]
    first = found[0] if found else ipaddress.IPv4Interface('192.0.2.1/24')
    second = found[1] if len(found) > 1 else (ipaddress.IPv4Interface('203.0.113.1/30') if not found else first)
    for index, interface in ((0, first), (1, second)):
        network = interface.network
        values.update({f'ip{index}': str(interface.ip), f'net{index}': str(network.network_address),
                       f'mask{index}': str(network.netmask), f'wild{index}': str(network.hostmask), f'len{index}': network.prefixlen})
    hosts = lambda network, own: [h for h in network.hosts() if h != own]
    values['gw'] = str((hosts(second.network, second.ip) or [second.ip])[0])
    lan = hosts(first.network, first.ip) or [first.ip]
    values['peer0'] = str(lan[0])
    values['h0a'], values['h0b'] = str(lan[min(99, len(lan) - 1)]), str(lan[min(149, len(lan) - 1)])
    return values


def mode_hint(node, mode, name=None):
    """How MODE is reached, with this node's own prompt (MODES writes it for an example R1, FW1 or VM1): NAME, or the
    node's hostname; « C:\\> » for a Windows PC's Command Prompt."""
    syntax = syntax_of(node)
    from .service_commands import windows
    if syntax == 'shell' and windows(node):
        return 'au démarrage (C:\\>)'
    if name is None:
        name = ios_store.hostname(node) if syntax in ('ios', 'eos') else node.get('name', 'R1')
    return own_prompts(MODES.get(syntax, {}).get(mode, ''), name)


def own_prompts(text, name):
    """TEXT with the example prompts (« R1# », « R1(config)# », « admin@FW1> », « FW1 # », « root@VM1:~# », « <R1> »)
    written for NAME; the example names elsewhere (« sur R2 ») stay."""
    return re.sub(r'\b(R1|FW1|VM1)(?=[#>(:\]]| [#>])', lambda match: name, text)


def topics(node):
    seen = []
    for entry in entries(node):
        if entry['topic'] not in seen:
            seen.append(entry['topic'])
    return seen


def search(node, text='', topic=None, mode=None):
    """Entries whose syntax or help contains every word of TEXT (any case), optionally of one topic or mode."""
    words = text.lower().split()
    return [e for e in entries(node) if (topic is None or e['topic'] == topic) and (mode is None or e['mode'] == mode)
            and all(w in (e['syntax'] + ' ' + e['help'] + ' ' + e['topic']).lower() for w in words)]


def context(syntax, line):
    """The catalogue mode a configuration line enters, or None."""
    low = ' '.join(line.split()).lower()
    for pattern, mode in CONTEXTS.get(syntax, []):
        if re.fullmatch(pattern, low):
            return mode
    return None


def _words(syntax):
    """The literal words of a syntax line, up to its first placeholder (A.B.C.D, PORT, NOM…)."""
    literal = []
    for word in syntax.split():
        if word.startswith('[') or any(c.isupper() for c in word) or '|' in word or '/' == word:
            break
        literal.append(word)
    return literal


def help_for(node, mode, typed):
    """Context help, IOS style: the commands of MODE that start with what is TYPED; in a sub-mode with nothing
    matching, those of the modes above it (IOS accepts global commands there and leaves the sub-mode)."""
    syntax = syntax_of(node)
    prefix = ' '.join(typed.split()).lower()

    def matching(modes):
        return [e for e in entries(node) if e['mode'] in modes and (not prefix or e['syntax'].lower().startswith(prefix)
                                                                    or ' '.join(_words(e['syntax'])).startswith(prefix))]
    visible = _modes_visible(syntax, mode)
    own = matching({mode} & visible or visible)
    if syntax in ('ios', 'eos', 'vrp') and mode not in ('exec', 'user'):
        return own or matching(visible)
    return matching(visible)


def global_command(node, low):
    """True when LOW starts like a command of the global configuration mode (IOS leaves a sub-mode for it)."""
    for entry in entries(node):
        words = ' '.join(_words(entry['syntax'])).lower()
        if entry['mode'] == 'config' and words and (low == words or low.startswith(words + ' ')):
            return True
    return False


def system_command(node, context, low):
    """True when LOW is a command of VRP's system view and not one of the CONTEXT view's: VRP runs it in the view above
    (« dhcp enable » typed in an ACL's view) and the prompt goes back to the system view."""
    def starts(entry):
        words = ' '.join(_words(entry['syntax'])).lower()
        return bool(words) and (low == words or low.startswith(words + ' '))
    listed = entries(node)
    return any(e['mode'] == 'system' and starts(e) for e in listed) and not any(e['mode'] == context and starts(e) for e in listed)


def _modes_visible(syntax, mode):
    """Modes whose commands make sense at MODE: the mode itself, and for exec modes the show and ping commands."""
    if syntax in ('ios', 'eos'):
        sub_mode = mode.startswith('config-') or mode == 'dhcp-config'
        return {mode} | ({'exec'} if mode in ('exec', 'enable') else set()) | ({'config'} if sub_mode else set())
    if syntax == 'vrp':  # a view takes the system view's commands, and the displays of every view
        return {mode, 'system', 'user'} if mode != 'user' else {'user'}
    if syntax == 'routeros':
        return {'exec', 'config'}  # RouterOS applies each /menu line at once: no configuration mode
    return {mode}


ABBREVIATING = ('ios', 'eos', 'vrp', 'junos', 'routeros', 'fortios')  # PAN-OS wants whole words


def expand(node, line, mode=None):
    """IOS-style abbreviations: each keyword typed as a unique prefix of the words the catalogue allows at that place
    (« int g0/0/0 », « ip add », « no shut », « sw mo acc ») becomes the full word; values are left as typed. With MODE,
    only that mode's commands count (« sh » is show in EXEC, not shutdown)."""
    syntax = syntax_of(node)
    if syntax not in ABBREVIATING:
        return line
    listed = entries(node) if mode is None else _ios_entries(node, mode, own=True)
    patterns = [v.split() for e in listed for v in _variants(e['syntax'])]  # keywords are lower case, placeholders upper case
    typed, done = line.split(), []
    for index, word in enumerate(typed):
        low = word.lower()
        options, value = set(), False
        for pattern in patterns:
            if len(pattern) <= index or any(not _fits(pattern[i], w) for i, w in enumerate(done)):
                continue
            options.update(c for c in pattern[index].split('|') if c.isascii() and c.islower() and not c.startswith('['))
            value = value or _fits(pattern[index], '\0')  # a placeholder there (« standby [N] … »: the group number)
        chosen = [o for o in options if o.startswith(low)]
        if low in options or len(chosen) != 1:
            done.append(low if low in options else word)
            if low not in options and not chosen and not value:
                done.extend(typed[index + 1:])
                break
            continue
        done.append(chosen[0])
    return ' '.join(done)


def _fits(pattern_word, word):
    """Whether a typed (expanded) word fits one word of a syntax line: a keyword, its alternatives, or a placeholder."""
    alternatives = pattern_word.split('|')
    if any(not (a.isascii() and a.islower()) or a.startswith('[') for a in alternatives):
        return True  # a placeholder (A.B.C.D, PORT, NOM…) takes any value
    return word.lower() in alternatives


def completions(node, mode, buffer):
    """Words that can follow BUFFER (for tab completion): the next literal word of the matching commands."""
    typed = buffer.lower().split()
    partial = '' if buffer.endswith(' ') or not buffer else typed.pop()
    result = set()
    for entry in help_for(node, mode, ''):
        words = [w.lower() for w in _words(entry['syntax'])]
        if words[:len(typed)] == typed and len(words) > len(typed) and words[len(typed)].startswith(partial):
            result.add(words[len(typed)])
    return sorted(result)


def show_commands(syntax):
    """Every show command the catalogue lists for SYNTAX (tests check each against vendor_show)."""
    return [e[4][0] for e in CATALOGUES[syntax] if e[1] in ('exec', 'user', 'operational')
            and e[4][0].startswith(('show ', 'display ', 'get ', '/')) and not e[4][0].startswith(('/ping', '/tool traceroute'))]


def check_known_shows():
    """Show commands the catalogue lists that the show code does not answer (empty when consistent)."""
    missing = []
    from .ios_exec import SHOWS
    from .vendor_arp import COMMANDS as ARP
    from .vendor_status import COMMANDS as STATUS
    running = {'show running-config', 'display current-configuration', 'show configuration', 'show config running',
               'show full-configuration', '/export', *SHOWS, *(command for commands in ARP.values() for command in commands),
               *(command for commands in STATUS.values() for command in commands)}
    from .routeros_show import known as routeros_print
    from .vrp_show import known as vrp_display
    for syntax in CATALOGUES:
        if syntax == 'shell':
            continue
        for command in show_commands(syntax):
            command = command.split(' | ')[0]  # a Junos pipe filters what the command prints
            if command in vendor_show.COMMANDS[syntax] or command in running or syntax == 'vrp' and vrp_display(command):
                continue
            if not (syntax == 'routeros' and routeros_print(command)):
                missing.append((syntax, command))
    return missing


# ---- IOS context help and errors, as Packet Tracer and the real CLI give them ----

GREEDY = {'TEXTE', 'SOURCE', 'DESTINATION'}  # take the rest of the line (free text, ACL address forms)
BOUNDED = {'VLAN': (1, 4094)}  # a number IOS checks as it is typed: out of range, the ^ goes under it
ADDRESSES = {'A.B.C.D', 'MASQUE', 'JOKER'}  # a dotted IPv4 address, checked as it is typed (a next hop may be a port)
PLACEHOLDERS = {'A.B.C.D': ('A.B.C.D', 'Adresse IPv4'), 'MASQUE': ('A.B.C.D', 'Masque de sous-réseau'),
                'JOKER': ('A.B.C.D', 'Masque joker (inverse)'), 'PASSERELLE': ('A.B.C.D', 'Adresse du prochain saut'),
                'RÉSEAU': ('A.B.C.D', 'Réseau de destination'), 'AS': ('<1-4294967295>', 'Numéro d’AS'),
                'N': ('<1-65535>', 'Nombre'), 'VLAN': ('<1-4094>', 'Numéro de VLAN'), 'NOM': ('WORD', 'Nom'),
                'TEXTE': ('LINE', 'Texte libre'), 'SEQ': ('<1-2147483647>', 'Numéro de séquence'),
                'LISTE': ('WORD', 'Liste de VLAN (10,20 ou 10-20)'), 'JOURS': ('<0-365>', 'Jours'),
                'HEURES': ('<0-23>', 'Heures'), 'MINUTES': ('<0-59>', 'Minutes'),
                'SOURCE': ('any | host A.B.C.D | A.B.C.D JOKER', 'Source'),
                'DESTINATION': ('any | host A.B.C.D | A.B.C.D JOKER', 'Destination')}
KEYWORD_HELP = {'ip': 'Configuration IPv4', 'ospf': 'Paramètres OSPF', 'dhcp': 'Serveur DHCP', 'route': 'Route statique',
                'router': 'Protocole de routage', 'show': 'Afficher l’état du système', 'no': 'Annuler une commande',
                'interface': 'Choisir une interface', 'switchport': 'Port de switch (VLAN)', 'access-list': 'Liste d’accès',
                'access-group': 'Appliquer une liste d’accès', 'bgp': 'Paramètres BGP', 'neighbor': 'Voisin BGP',
                'network': 'Réseau annoncé', 'trunk': 'Port trunk 802.1Q', 'access': 'Port d’accès', 'mode': 'Mode du port',
                'vlan': 'VLAN', 'interface-brief': '', 'running-config': 'Configuration courante',
                'configure': 'Entrer en configuration', 'terminal': 'Depuis ce terminal', 'ping': 'Écho ICMP',
                'traceroute': 'Chemin jusqu’à une destination', 'standby': 'Groupe HSRP (passerelle de secours)',
                # the type before a password or a secret (« enable password 7 … »), as IOS's « ? » tells them apart
                'privilege': 'Niveau de privilège du compte (15 : tout)',
                '0': 'Le mot de passe suit en clair', '5': 'Le secret suit haché (MD5, type 5)',
                '7': 'Le mot de passe suit chiffré (type 7)', '9': 'Le secret suit haché (scrypt, type 9)'}


# What a word after « show » displays, where the command it starts goes on (« show ip ? », « show ip ospf ? »); a word
# that ends a command takes that command's own help.
SHOW_HELP = {'show ip': 'Informations IP : routes, interfaces, protocoles', 'show ip bgp': 'La table BGP',
             'show ip dhcp': 'Le serveur DHCP', 'show ip eigrp': 'Informations EIGRP', 'show ip interface': 'L’état IP des interfaces',
             'show ip nat': 'Informations NAT', 'show ip ospf': 'Informations OSPF', 'show ip ospf interface': 'Les interfaces OSPF',
             'show ip route': 'La table de routage IP', 'show ip route connected': 'Les réseaux directement connectés',
             'show ip route static': 'Les routes statiques', 'show ip route rip': 'Les routes RIP',
             'show ip route eigrp': 'Les routes EIGRP', 'show ip route ospf': 'Les routes OSPF', 'show ip route bgp': 'Les routes BGP',
             'show mac': 'Informations MAC', 'show cdp': 'Informations CDP', 'show etherchannel': 'Informations EtherChannel',
             'show ntp': 'Informations NTP', 'show port-security interface': 'Un port sécurisé',
             'show interfaces trunk': 'Les ports trunk : VLAN natif et VLAN autorisés', 'show standby': 'Les groupes HSRP',
             'show vrrp': 'Les groupes VRRP', 'show running-config': 'La configuration courante',
             'show vlan': 'Les VLAN et leurs ports', 'show spanning-tree': 'L’arbre recouvrant (spanning tree)'}
# IOS takes these in privileged EXEC (R1#) only: at R1> they are « Invalid input » and « ? » leaves them out.
PRIVILEGED = ('configure', 'show running-config', 'show startup-config', 'copy', 'erase', 'write', 'reload', 'debug', 'undebug')


def privileged_only(syntax):
    return any(syntax == word or syntax.startswith(word + ' ') for word in PRIVILEGED)


def _tokens(syntax):
    return syntax.split()


def _variants(syntax):
    """The flat forms of a syntax line: each optional group of several words (« [privilege N] ») typed or left out.
    One-word options, nested ones and « [eq PORT] » are matched as they are (_match)."""
    match = re.search(r'\[([^\[\]]* [^\[\]]*)\]', syntax)
    if not match or match[1].startswith('eq '):
        return [syntax]
    typed = syntax[:match.start()] + match[1] + syntax[match.end():]
    left_out = ' '.join((syntax[:match.start()] + syntax[match.end():]).split())
    return _variants(typed) + _variants(left_out)


def _keyword(token):
    """The keyword alternatives of a token ('permit|deny'), or None for a placeholder."""
    if token.startswith('['):
        return None
    alternatives = [a for a in token.split('|')]
    if all(a.isascii() and a.islower() for a in alternatives):
        return alternatives
    return None


def _match(tokens, words, i=0, k=0):
    """('ok' | 'incomplete' | 'invalid', furthest word index reached) for WORDS against one syntax's TOKENS."""
    if k == len(words):
        required = [t for t in tokens[i:] if not t.startswith('[')]
        return ('ok', k) if not required else ('incomplete', k)
    if i == len(tokens):
        return 'invalid', k
    token = tokens[i]
    if token.startswith('['):
        skipped = _match(tokens, words, i + 1, k)
        inner = token.strip('[]')
        if inner.split('|')[0] == 'eq':
            used = _match(tokens, words, i + 2, k + 2) if words[k].lower() == 'eq' else ('invalid', k)
        else:  # a one-word option: one of its keywords (« [local] », « [0|7] »), or a value its placeholder takes
            used = _match(tokens, words, i + 1, k + 1) if _stands_for(token, words[k]) else ('invalid', k)
        return max(skipped, used, key=lambda r: ({'ok': 2, 'incomplete': 1, 'invalid': 0}[r[0]], r[1]))
    if token in GREEDY and _keyword(token) is None:
        return 'ok', len(words)
    if _stands_for(token, words[k]):
        return _match(tokens, words, i + 1, k + 1)
    return 'invalid', k


def _keywords_of(token):
    """The keyword alternatives of a syntax token, an option's too (its digits as well: « [0|7] »; a plain « 0 », as in
    « line vty 0 4 », stays a number to fill), or None for a placeholder."""
    if token.startswith('['):
        inner = token.strip('[]')
        return _keyword(inner) or (inner.split('|') if re.fullmatch(r'\d+(?:\|\d+)*', inner) else None)
    return _keyword(token)


def _stands_for(token, word):
    """Whether WORD stands for one syntax TOKEN: one of its keywords, or a value its placeholder takes (a VLAN in
    range, a dotted address)."""
    keyword = _keywords_of(token)
    if keyword is not None:
        return word.lower() in keyword
    token = token.strip('[]')
    low, high = BOUNDED.get(token, (None, None))
    if low is not None and not (re.fullmatch(r'[0-9]{1,9}', word) and low <= int(word) <= high):
        return False
    return token not in ADDRESSES or bool(re.fullmatch(ios_store.IP, word))


def _ios_entries(node, mode, own=False):
    """The commands typed at MODE; for a check, a sub-mode also takes global commands (IOS leaves the sub-mode for
    them), while « ? » (OWN) lists the sub-mode's own."""
    visible = {mode} if own and mode not in ('exec', 'enable', 'config') else _modes_visible(syntax_of(node), mode)
    if not own and mode not in ('exec', 'enable'):
        visible |= {'config'}
    return [e for e in entries(node) if e['mode'] in visible]


def check(node, mode, line, abbreviated=False):
    """('ok' | 'incomplete' | 'invalid' | 'ambiguous', position) for LINE against the catalogue at MODE: position is
    the character index of the word at fault (the end of the line when it is incomplete). ABBREVIATED: the words may be
    the start of the keywords (« dis ip » on VRP), as the brands but PAN-OS take them."""
    starts = [found.start() for found in re.finditer(r'\S+', line)]
    words = (expand(node, line, mode) if abbreviated else line).split()  # one word for one: the positions still hold
    if not words:
        return 'ok', 0
    results = [_match(_tokens(v), words) for e in _ios_entries(node, mode) for v in _variants(e['syntax'])]
    if any(status == 'ok' for status, _ in results):
        return 'ok', 0
    if any(status == 'incomplete' for status, _ in results):
        return 'incomplete', len(line.rstrip())
    furthest = max((index for _, index in results), default=0)
    position = starts[furthest] if furthest < len(starts) else len(line.rstrip())
    if furthest < len(words):
        options = {o for e in _ios_entries(node, mode) for v in _variants(e['syntax'])
                   for o in _next_keywords(_tokens(v), words[:furthest])}
        if len([o for o in options if o.startswith(words[furthest].lower())]) > 1:
            return 'ambiguous', position
    return 'invalid', position


def ios_check(node, mode, line):
    """('ok' | 'incomplete' | 'invalid' | 'ambiguous', detail): detail is the character index of the faulty word for
    'invalid', the typed text for 'ambiguous'."""
    status, position = check(node, mode, line)
    return status, {'invalid': position, 'ambiguous': line}.get(status)


def _next_keywords(tokens, words):
    """The keywords a syntax allows right after WORDS (empty if WORDS do not fit it)."""
    found = set()

    def walk(i, k):
        if k == len(words):
            while i < len(tokens):
                keyword = _keywords_of(tokens[i])
                if keyword:
                    found.update(keyword)
                if not tokens[i].startswith('['):
                    break
                i += 1
            return
        if i >= len(tokens):
            return
        token = tokens[i]
        keyword = _keyword(token)
        if token.startswith('['):
            walk(i + 1, k)
            if _stands_for(token, words[k]):
                walk(i + 1, k + 1)
        elif keyword is None:
            if token not in GREEDY:
                walk(i + 1, k + 1)
        elif words[k].lower() in keyword:
            walk(i + 1, k + 1)
    walk(0, 0)
    return found


def ios_help(node, mode, typed, privileged=True):
    """What « ? » shows on IOS: after a space, the next words with what they do (and <cr> when the command can end);
    right after a word, the keywords that complete it. In user EXEC (R1>, not PRIVILEGED) the privileged commands
    are left out."""
    words = typed.split()
    known = [e for e in _ios_entries(node, mode, own=True) if privileged or not privileged_only(e['syntax'])]
    if typed and not typed.endswith(' '):
        partial, words = words[-1].lower(), expand(node, ' '.join(words[:-1]), mode).split()  # « sh ip ro? »: abbreviations too
        options = sorted({o for e in known for v in _variants(e['syntax'])
                          for o in _next_keywords(_tokens(v), words)
                          if o.startswith(partial)})
        return '  '.join(options) if options else '% Unrecognized command'
    words = expand(node, ' '.join(words), mode).split()  # « sh mac address-table ? » as « show mac address-table ? »
    rows, complete = {}, False
    for entry, tokens in [(e, _tokens(v)) for e in known for v in _variants(e['syntax'])]:
        status, _ = _match(tokens, words)
        if status == 'ok' and words:
            complete = True
        for word in _next_keywords(tokens, words):
            path = ' '.join([*words, word]).lower()
            if words[:1] != ['show']:
                rows.setdefault(word, KEYWORD_HELP.get(word) or entry['help'])
            elif path in SHOW_HELP:  # « show ip ? »: what each word displays, not what it configures
                rows[word] = SHOW_HELP[path]
            elif len(tokens) == len(words) + 1:  # the word ends this command: its own help
                rows[word] = entry['help']
            else:
                rows.setdefault(word, entry['help'])
        if status in ('incomplete', 'ok'):
            index = _position(tokens, words)
            while index is not None and index < len(tokens):  # the value to type next, past the options (« [0|7] »)
                if _keywords_of(tokens[index]) is None:
                    name = tokens[index].strip('[]').split('|')[0]
                    shown, text = PLACEHOLDERS.get(name, (name, entry['help']))
                    if name == 'PORT.N':
                        break
                    if name == 'PORT':
                        for label in vendor_config.port_names(node).values():
                            rows.setdefault(vendor_config.ios_name(label) if syntax_of(node) == 'ios' else label, 'Interface')
                    else:
                        rows.setdefault(shown, text)
                if not tokens[index].startswith('['):
                    break
                index += 1
    if not rows and not complete:
        return '% Unrecognized command'
    width = max([len(k) for k in rows] + [4]) + 2
    lines = [f'  {word:<{width}}{text}' for word, text in sorted(rows.items())]
    if complete:
        lines.append('  <cr>')
    return '\n'.join(lines)


def _position(tokens, words):
    """The index of the token right after WORDS in one syntax, following its simplest path (None if it does not fit)."""
    i = 0
    for word in words:
        while i < len(tokens) and tokens[i].startswith('[') and word.lower() not in (_keywords_of(tokens[i]) or []):
            if len(words) and i + 1 < len(tokens):
                break
            i += 1
        if i >= len(tokens):
            return None
        keyword = _keywords_of(tokens[i])
        if keyword is not None and word.lower() not in keyword:
            return None
        if tokens[i].strip('[]') in GREEDY:
            return None
        i += 1
    return i
