"""Write the sample labs of the labs/ folder: python tools/make_samples.py (from v2/).

Each lab is built the way a student would: devices, cables, then commands typed in the
consoles. tests/test_samples.py checks that the files match what this script makes.
"""

from __future__ import annotations

import sys
from ipaddress import IPv4Address, IPv4Interface
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from netlabs.project import Project  # noqa: E402

LABS = Path(__file__).resolve().parent.parent / 'labs'


def typed(project: Project, name: str, *lines: str) -> None:
    session = project.systems[name].session()
    session.start()
    for line in ('enable', 'configure terminal') + lines + ('end', 'write memory'):
        session.execute(line)
    session.close()


def forti(project: Project, name: str, *lines: str) -> None:
    """LINES typed on a FortiGate's console, its admin password left as from the factory."""
    session = project.systems[name].session(quiet=True)
    for line in lines:
        assert not session.execute(line).failed, line
    session.close()


def cable(project: Project, a: str, a_port: str, b: str, b_port: str) -> None:
    project.lab.plug(project.lab.port(a, a_port), project.lab.port(b, b_port))


def pc(project: Project, name: str, position, address: str | None, gateway: str | None):
    device = project.add('pc', name, position)
    if address is not None:
        device.configure(IPv4Interface(address), IPv4Address(gateway) if gateway else None)


def two_pcs() -> Project:
    project = Project()
    project.notes = ('Deux PC sur un switch, dans le même réseau 192.168.1.0/24.\n'
                     'Ouvrez l’invite de commandes de PC1 et tapez : ping 192.168.1.11')
    project.add('cisco-2960', 'SW1', (400, 150))
    pc(project, 'PC1', (250, 350), '192.168.1.10/24', None)
    pc(project, 'PC2', (550, 350), '192.168.1.11/24', None)
    cable(project, 'PC1', 'Ethernet', 'SW1', 'FastEthernet0/1')
    cable(project, 'PC2', 'Ethernet', 'SW1', 'FastEthernet0/2')
    typed(project, 'SW1', 'hostname SW1')
    return project


def _two_networks(project: Project) -> None:
    project.add('cisco-2911', 'R1', (400, 80))
    project.add('cisco-2960', 'SW1', (220, 220))
    project.add('cisco-2960', 'SW2', (580, 220))
    cable(project, 'R1', 'GigabitEthernet0/0', 'SW1', 'GigabitEthernet0/1')
    cable(project, 'R1', 'GigabitEthernet0/1', 'SW2', 'GigabitEthernet0/1')
    pc(project, 'PC1', (220, 380), '192.168.1.10/24', '192.168.1.1')
    pc(project, 'PC2', (580, 380), '192.168.2.10/24', '192.168.2.1')
    cable(project, 'PC1', 'Ethernet', 'SW1', 'FastEthernet0/1')
    cable(project, 'PC2', 'Ethernet', 'SW2', 'FastEthernet0/1')
    typed(project, 'SW1', 'hostname SW1')
    typed(project, 'SW2', 'hostname SW2')


def two_networks() -> Project:
    project = Project()
    project.notes = ('Un routeur relie deux réseaux : 192.168.1.0/24 et 192.168.2.0/24.\n'
                     'Depuis PC1 : ping 192.168.2.10 puis tracert 192.168.2.10.\n'
                     'Sur R1 : show ip interface brief, show ip route.')
    _two_networks(project)
    typed(project, 'R1', 'hostname R1', 'interface GigabitEthernet0/0',
          'ip address 192.168.1.1 255.255.255.0', 'no shutdown',
          'interface GigabitEthernet0/1', 'ip address 192.168.2.1 255.255.255.0',
          'no shutdown')
    return project


def to_configure() -> Project:
    project = Project()
    project.notes = ('Exercice : les PC sont prêts, le routeur R1 sort d’usine.\n'
                     'Configurez R1 pour que PC1 (192.168.1.10) joigne PC2 (192.168.2.10) :\n'
                     'adresse 192.168.1.1/24 sur GigabitEthernet0/0, 192.168.2.1/24 sur '
                     'GigabitEthernet0/1, sans oublier no shutdown.')
    _two_networks(project)
    return project


def vlans() -> Project:
    project = Project()
    project.notes = ('Deux VLAN sur un switch, routés par R1 (router-on-a-stick) :\n'
                     'VLAN 10 ETUDIANTS (192.168.10.0/24) et VLAN 20 PROFS (192.168.20.0/24).\n'
                     'Sur SW1 : show vlan brief. Depuis PC1 : ping 192.168.20.10.')
    project.add('cisco-2911', 'R1', (400, 80))
    project.add('cisco-2960', 'SW1', (400, 230))
    pc(project, 'PC1', (250, 380), '192.168.10.10/24', '192.168.10.1')
    pc(project, 'PC2', (550, 380), '192.168.20.10/24', '192.168.20.1')
    cable(project, 'R1', 'GigabitEthernet0/0', 'SW1', 'GigabitEthernet0/1')
    cable(project, 'PC1', 'Ethernet', 'SW1', 'FastEthernet0/1')
    cable(project, 'PC2', 'Ethernet', 'SW1', 'FastEthernet0/2')
    typed(project, 'SW1', 'hostname SW1', 'vlan 10', 'name ETUDIANTS', 'vlan 20', 'name PROFS',
          'interface FastEthernet0/1', 'switchport mode access', 'switchport access vlan 10',
          'interface FastEthernet0/2', 'switchport mode access', 'switchport access vlan 20',
          'interface GigabitEthernet0/1', 'switchport mode trunk')
    typed(project, 'R1', 'hostname R1', 'interface GigabitEthernet0/0', 'no shutdown',
          'interface GigabitEthernet0/0.10', 'encapsulation dot1Q 10',
          'ip address 192.168.10.1 255.255.255.0', 'interface GigabitEthernet0/0.20',
          'encapsulation dot1Q 20', 'ip address 192.168.20.1 255.255.255.0')
    return project


def dhcp() -> Project:
    project = Project()
    project.notes = ('R1 donne par DHCP les adresses du réseau 192.168.1.0/24 (pool LAN) ; '
                     'PC1 et PC2 les demandent :\n'
                     '« Obtenir une adresse IP automatiquement » dans leur configuration IP.\n'
                     'Depuis PC1 : ipconfig /all, puis ipconfig /release et ipconfig /renew.\n'
                     'Sur R1 : show ip dhcp binding, show ip dhcp pool.\n'
                     'En mode simulation, ipconfig /renew montre DISCOVER, OFFER, REQUEST, ACK.')
    project.add('cisco-2911', 'R1', (400, 80))
    project.add('cisco-2960', 'SW1', (400, 230))
    for name, x in (('PC1', 250), ('PC2', 550)):
        project.add('pc', name, (x, 380)).use_dhcp()
    cable(project, 'R1', 'GigabitEthernet0/0', 'SW1', 'GigabitEthernet0/1')
    cable(project, 'PC1', 'Ethernet', 'SW1', 'FastEthernet0/1')
    cable(project, 'PC2', 'Ethernet', 'SW1', 'FastEthernet0/2')
    typed(project, 'SW1', 'hostname SW1')
    typed(project, 'R1', 'hostname R1', 'interface GigabitEthernet0/0',
          'ip address 192.168.1.1 255.255.255.0', 'no shutdown', 'exit',
          'ip dhcp excluded-address 192.168.1.1 192.168.1.9', 'ip dhcp pool LAN',
          'network 192.168.1.0 255.255.255.0', 'default-router 192.168.1.1',
          'dns-server 8.8.8.8', 'domain-name lab.local')
    return project


def internet() -> Project:
    project = Project()
    project.notes = ('Le nuage « Internet » relie le labo au vrai Internet, à travers cet '
                     'ordinateur : un ping ou un traceroute vers une adresse publique part '
                     'vraiment, et sa réponse revient dans le labo.\n'
                     'R1 sort par GigabitEthernet0/1 (203.0.113.2/24) avec une route par '
                     'défaut vers le nuage (203.0.113.1), et remplace les adresses de '
                     '192.168.1.0/24 par la sienne (NAT avec overload).\n'
                     'Depuis PC1 : ping 8.8.8.8, puis tracert -d 8.8.8.8 : après R1 et le '
                     'nuage, ce sont les vrais routeurs qui répondent.\n'
                     'Sur R1 : show ip nat translations, traceroute 8.8.8.8.\n'
                     'Double-cliquez sur le nuage : il dit si cet ordinateur peut envoyer les '
                     'sondes.')
    project.add('internet', 'Internet', (400, 60))
    project.add('cisco-2911', 'R1', (400, 190))
    project.add('cisco-2960', 'SW1', (400, 320))
    pc(project, 'PC1', (250, 450), '192.168.1.10/24', '192.168.1.1')
    pc(project, 'PC2', (550, 450), '192.168.1.11/24', '192.168.1.1')
    cable(project, 'R1', 'GigabitEthernet0/1', 'Internet', 'Ethernet')
    cable(project, 'R1', 'GigabitEthernet0/0', 'SW1', 'GigabitEthernet0/1')
    cable(project, 'PC1', 'Ethernet', 'SW1', 'FastEthernet0/1')
    cable(project, 'PC2', 'Ethernet', 'SW1', 'FastEthernet0/2')
    typed(project, 'SW1', 'hostname SW1')
    typed(project, 'R1', 'hostname R1', 'interface GigabitEthernet0/0',
          'ip address 192.168.1.1 255.255.255.0', 'ip nat inside', 'no shutdown',
          'interface GigabitEthernet0/1', 'ip address 203.0.113.2 255.255.255.0',
          'ip nat outside', 'no shutdown', 'exit', 'ip route 0.0.0.0 0.0.0.0 203.0.113.1',
          'access-list 1 permit 192.168.1.0 0.0.0.255',
          'ip nat inside source list 1 interface GigabitEthernet0/1 overload')
    return project


def vxlan() -> Project:
    project = Project()
    project.notes = ('Deux sites reliés par un réseau routé (WAN), et un seul réseau '
                     '192.168.10.0/24 étendu entre eux par VXLAN.\n'
                     'R1 et R2 (CSR1000V, IOS XE) prennent les trames de leur '
                     'GigabitEthernet2 (service instance 1, bridge-domain 10) et les '
                     'envoient dans des paquets VXLAN (VNI 6001), de la loopback de l’un à '
                     'celle de l’autre.\n'
                     'Depuis PC1 : ping 192.168.10.12. En mode simulation, suivez la trame '
                     'dans son paquet VXLAN.\n'
                     'Sur R1 : show nve peers, show nve vni, show bridge-domain 10, '
                     'show running-config.')
    project.add('cisco-2911', 'WAN', (380, 70))
    for name, x in (('R1', 200), ('R2', 560)):
        project.add('cisco-csr1000v', name, (x, 180))
    for name, x in (('SW1', 200), ('SW2', 560)):
        project.add('cisco-2960', name, (x, 300))
    pc(project, 'PC1', (200, 420), '192.168.10.11/24', None)
    pc(project, 'PC2', (560, 420), '192.168.10.12/24', None)
    cable(project, 'R1', 'GigabitEthernet1', 'WAN', 'GigabitEthernet0/0')
    cable(project, 'R2', 'GigabitEthernet1', 'WAN', 'GigabitEthernet0/1')
    cable(project, 'R1', 'GigabitEthernet2', 'SW1', 'GigabitEthernet0/1')
    cable(project, 'R2', 'GigabitEthernet2', 'SW2', 'GigabitEthernet0/1')
    cable(project, 'PC1', 'Ethernet', 'SW1', 'FastEthernet0/1')
    cable(project, 'PC2', 'Ethernet', 'SW2', 'FastEthernet0/1')
    typed(project, 'SW1', 'hostname SW1')
    typed(project, 'SW2', 'hostname SW2')
    typed(project, 'WAN', 'hostname WAN', 'interface GigabitEthernet0/0',
          'ip address 10.0.1.1 255.255.255.252', 'no shutdown',
          'interface GigabitEthernet0/1', 'ip address 10.0.2.1 255.255.255.252',
          'no shutdown', 'exit', 'ip route 1.1.1.1 255.255.255.255 10.0.1.2',
          'ip route 2.2.2.2 255.255.255.255 10.0.2.2')
    for name, me, peer, wan in (('R1', '1.1.1.1', '2.2.2.2', '10.0.1'),
                                ('R2', '2.2.2.2', '1.1.1.1', '10.0.2')):
        typed(project, name, f'hostname {name}', 'interface Loopback0',
              f'ip address {me} 255.255.255.255', 'interface GigabitEthernet1',
              f'ip address {wan}.2 255.255.255.252', 'no shutdown',
              'interface GigabitEthernet2', 'no shutdown', 'service instance 1 ethernet',
              'encapsulation untagged', 'exit', 'exit', 'bridge-domain 10',
              'member vni 6001', 'member GigabitEthernet2 service-instance 1', 'exit',
              'interface nve1', 'no shutdown', 'source-interface Loopback0',
              'member vni 6001', f'ingress-replication {peer}', 'exit', 'exit',
              f'ip route {peer} 255.255.255.255 {wan}.1')
    return project


def acl() -> Project:
    project = Project()
    project.notes = ('R1 filtre le trafic : sa liste d’accès 110, en entrée de '
                     'GigabitEthernet0/0, refuse les ping de PC3 vers le réseau 192.168.2.0.\n'
                     'Depuis PC1 puis PC3 : ping 192.168.2.10.\n'
                     'Sur R1 : show access-lists, show running-config.')
    _two_networks(project)
    pc(project, 'PC3', (80, 380), '192.168.1.11/24', '192.168.1.1')
    cable(project, 'PC3', 'Ethernet', 'SW1', 'FastEthernet0/2')
    typed(project, 'R1', 'hostname R1',
          'access-list 110 remark PC3 ne doit pas pinguer le reseau 192.168.2.0',
          'access-list 110 deny icmp host 192.168.1.11 192.168.2.0 0.0.0.255 echo',
          'access-list 110 permit ip any any', 'interface GigabitEthernet0/0',
          'ip address 192.168.1.1 255.255.255.0', 'ip access-group 110 in', 'no shutdown',
          'interface GigabitEthernet0/1', 'ip address 192.168.2.1 255.255.255.0',
          'no shutdown')
    return project


def ospf() -> Project:
    project = Project()
    project.notes = ('Trois routeurs qui apprennent leurs routes par OSPF (processus 1) : R1 et '
                     'R2 sont dans l’area 0, R2 et R3 dans l’area 1 ; R2 est le routeur de '
                     'bordure (ABR).\n'
                     'Deux routeurs deviennent voisins (état FULL) en 40 secondes environ, '
                     'et les routes suivent : attendez une bonne minute, puis depuis PC1 : '
                     'ping 192.168.3.10 et tracert 192.168.3.10.\n'
                     'Sur R2 : show ip ospf neighbor, show ip route ospf, show ip ospf '
                     'interface brief, show ip ospf database.\n'
                     'En mode simulation, regardez passer les Hello toutes les 10 secondes.')
    for name, x in (('R1', 150), ('R2', 400), ('R3', 650)):
        project.add('cisco-2911', name, (x, 100))
    pc(project, 'PC1', (150, 320), '192.168.1.10/24', '192.168.1.1')
    pc(project, 'PC2', (650, 320), '192.168.3.10/24', '192.168.3.1')
    cable(project, 'R1', 'GigabitEthernet0/0', 'R2', 'GigabitEthernet0/0')
    cable(project, 'R2', 'GigabitEthernet0/1', 'R3', 'GigabitEthernet0/0')
    cable(project, 'R1', 'GigabitEthernet0/1', 'PC1', 'Ethernet')
    cable(project, 'R3', 'GigabitEthernet0/1', 'PC2', 'Ethernet')
    typed(project, 'R1', 'hostname R1', 'interface Loopback0',
          'ip address 1.1.1.1 255.255.255.255', 'interface GigabitEthernet0/0',
          'ip address 10.0.12.1 255.255.255.252', 'no shutdown',
          'interface GigabitEthernet0/1', 'ip address 192.168.1.1 255.255.255.0',
          'no shutdown', 'router ospf 1', 'router-id 1.1.1.1',
          'passive-interface GigabitEthernet0/1', 'network 1.1.1.1 0.0.0.0 area 0',
          'network 10.0.12.0 0.0.0.3 area 0', 'network 192.168.1.0 0.0.0.255 area 0')
    typed(project, 'R2', 'hostname R2', 'interface Loopback0',
          'ip address 2.2.2.2 255.255.255.255', 'interface GigabitEthernet0/0',
          'ip address 10.0.12.2 255.255.255.252', 'no shutdown',
          'interface GigabitEthernet0/1', 'ip address 10.0.23.1 255.255.255.252',
          'no shutdown', 'router ospf 1', 'router-id 2.2.2.2',
          'network 2.2.2.2 0.0.0.0 area 0', 'network 10.0.12.0 0.0.0.3 area 0',
          'network 10.0.23.0 0.0.0.3 area 1')
    typed(project, 'R3', 'hostname R3', 'interface Loopback0',
          'ip address 3.3.3.3 255.255.255.255', 'interface GigabitEthernet0/0',
          'ip address 10.0.23.2 255.255.255.252', 'no shutdown',
          'interface GigabitEthernet0/1', 'ip address 192.168.3.1 255.255.255.0',
          'no shutdown', 'router ospf 1', 'router-id 3.3.3.3',
          'passive-interface GigabitEthernet0/1', 'network 3.3.3.3 0.0.0.0 area 1',
          'network 10.0.23.0 0.0.0.3 area 1', 'network 192.168.3.0 0.0.0.255 area 1')
    return project


def fortigate() -> Project:
    project = Project()
    project.notes = ('FGT1 protège le LAN 192.168.1.0/24 (port2). Sa politique 1 accepte ce qui '
                     'va du LAN vers port1 et le traduit (NAT) avec l’adresse de port1, '
                     '203.0.113.2 : R1 ne connaît pas le LAN, et répond quand même.\n'
                     'Depuis PC1 : ping 10.2.2.10, puis tracert 10.2.2.10.\n'
                     'Sur FGT1 (login admin, mot de passe vide : FortiOS en demande un nouveau) '
                     ': get router info routing-table all, show firewall policy, puis après un '
                     'ping : diagnose sys session list.\n'
                     'Pour voir la politique décider : diagnose debug flow filter addr '
                     '10.2.2.10, diagnose debug flow trace start 10, diagnose debug enable, '
                     'et un ping depuis PC1.')
    pc(project, 'PC1', (120, 300), '192.168.1.10/24', '192.168.1.99')
    project.add('fortigate-vm', 'FGT1', (300, 150))
    project.add('cisco-2911', 'R1', (520, 150))
    pc(project, 'PC2', (700, 300), '10.2.2.10/24', '10.2.2.1')
    cable(project, 'PC1', 'Ethernet', 'FGT1', 'port2')
    cable(project, 'FGT1', 'port1', 'R1', 'GigabitEthernet0/0')
    cable(project, 'R1', 'GigabitEthernet0/1', 'PC2', 'Ethernet')
    typed(project, 'R1', 'hostname R1', 'interface GigabitEthernet0/0',
          'ip address 203.0.113.1 255.255.255.0', 'no shutdown',
          'interface GigabitEthernet0/1', 'ip address 10.2.2.1 255.255.255.0', 'no shutdown')
    forti(project, 'FGT1', 'config system global', 'set hostname FGT1', 'end',
          'config system interface', 'edit port1', 'set ip 203.0.113.2 255.255.255.0',
          'set allowaccess ping https ssh', 'set role wan', 'next', 'edit port2',
          'set ip 192.168.1.99 255.255.255.0', 'set allowaccess ping https ssh',
          'set role lan', 'next', 'end',
          'config router static', 'edit 1', 'set gateway 203.0.113.1', 'set device port1',
          'next', 'end',
          'config firewall policy', 'edit 1', 'set name "LAN-vers-WAN"', 'set srcintf port2',
          'set dstintf port1', 'set srcaddr all', 'set dstaddr all', 'set action accept',
          'set schedule always', 'set service ALL', 'set nat enable', 'next', 'end')
    return project


def linux() -> Project:
    project = Project()
    project.notes = ('SRV1 est un Ubuntu Server 24.04 (réglages : 192.168.1.10/24, passerelle '
                     '192.168.1.1). Son terminal s’ouvre connecté : utilisateur ubuntu, mot de '
                     'passe ubuntu.\n'
                     'Dans le terminal : ip a, ip r, ping -c 4 192.168.2.10, '
                     'tracepath -n 192.168.2.10.\n'
                     'Changer les tables du noyau demande root : ip route add 10.9.0.0/16 via '
                     '192.168.1.1, puis la même ligne après sudo, puis ip r.\n'
                     'Depuis PC1 : ping 192.168.1.10.')
    project.add('cisco-2911', 'R1', (400, 80))
    project.add('cisco-2960', 'SW1', (220, 220))
    project.add('cisco-2960', 'SW2', (580, 220))
    server = project.add('ubuntu-server', 'SRV1', (220, 380))
    server.configure(IPv4Interface('192.168.1.10/24'), IPv4Address('192.168.1.1'))
    pc(project, 'PC1', (580, 380), '192.168.2.10/24', '192.168.2.1')
    cable(project, 'R1', 'GigabitEthernet0/0', 'SW1', 'GigabitEthernet0/1')
    cable(project, 'R1', 'GigabitEthernet0/1', 'SW2', 'GigabitEthernet0/1')
    cable(project, 'SRV1', 'enp1s0', 'SW1', 'FastEthernet0/1')
    cable(project, 'PC1', 'Ethernet', 'SW2', 'FastEthernet0/1')
    typed(project, 'SW1', 'hostname SW1')
    typed(project, 'SW2', 'hostname SW2')
    typed(project, 'R1', 'hostname R1', 'interface GigabitEthernet0/0',
          'ip address 192.168.1.1 255.255.255.0', 'no shutdown',
          'interface GigabitEthernet0/1', 'ip address 192.168.2.1 255.255.255.0',
          'no shutdown')
    return project


SAMPLES = {
    '01-deux-pc.netlab': two_pcs,
    '02-deux-reseaux.netlab': two_networks,
    '03-vlans-et-routeur.netlab': vlans,
    '04-exercice-routeur.netlab': to_configure,
    '05-dhcp.netlab': dhcp,
    '06-internet.netlab': internet,
    '07-vxlan.netlab': vxlan,
    '08-acl.netlab': acl,
    '09-ospf.netlab': ospf,
    '10-fortigate.netlab': fortigate,
    '11-linux.netlab': linux,
}


def main() -> None:
    LABS.mkdir(exist_ok=True)
    for name, build in SAMPLES.items():
        build().save(str(LABS / name))
        print(LABS / name)


if __name__ == '__main__':
    main()
