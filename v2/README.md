# Network LABS 2

Un simulateur de réseau pour apprendre : on pose des routeurs, des switches, un
pare-feu, des PC et des serveurs, on les relie, on les configure comme les vrais
(CLI Cisco IOS et IOS XE, CLI FortiOS, invite de commandes Windows, terminal bash
d'Ubuntu Server) et on regarde les trames passer, une par une.

- **Fidèle** : les appareils répondent avec les mots des vrais. Ce que le labo
  ne simule pas (EIGRP, `show version`…), c'est lui qui le dit, en français :
  « Network LABS : … ». Les sources sont dans [docs/FIDELITY.md](docs/FIDELITY.md).
- **Relié au vrai Internet** : le nuage « Internet » de la palette fait sortir
  les `ping`, les `traceroute` et les questions DNS du labo sur le vrai
  Internet, depuis votre ordinateur : `ping google.com` marche.
- **Partout** : Windows, macOS et Linux. Python 3.10 ou plus récent, rien
  d'autre à installer.
- **Simple** : une palette, des câbles, un double-clic pour configurer.

## Lancer

```bash
cd v2
python -m netlabs
```

Sous Windows, un double-clic sur `NetworkLABS.pyw` suffit. Sous Ubuntu ou
Debian, Tk s'installe avec `sudo apt install python3-tk`.

## L'atelier

1. Choisir un équipement dans la palette, puis cliquer sur le schéma.
2. Outil **Câble** : cliquer sur un équipement, choisir son port, puis faire de
   même pour l'autre bout.
3. Double-clic sur un équipement : sa console (CLI Cisco IOS, CLI FortiOS,
   invite de commandes Windows ou bash d'Ubuntu) et, sauf pour le pare-feu, un formulaire. Le
   formulaire IOS tape les commandes à votre place et les montre.
4. **Simulation** (en haut à droite) : l'horloge du labo s'arrête. Lancez un
   `ping`, puis « Suivant » : chaque trame est dessinée sur son câble et
   expliquée en français. « Enregistrer (.pcap) » écrit les trames de la liste
   dans une capture que Wireshark ouvre.

Clic droit sur un équipement ou un câble : renommer, supprimer, débrancher.
Les projets s'enregistrent dans des fichiers `.netlab`.

## Le vrai Internet

Le nuage **Internet** de la palette est le routeur de votre fournisseur
d'accès (203.0.113.1/24). Reliez-le à un routeur du labo, donnez à ce routeur
une adresse dans ce réseau, une route par défaut vers le nuage et du NAT pour
vos réseaux privés : la fenêtre du nuage (double-clic) donne ces commandes.
Ensuite, `ping 8.8.8.8` ou `tracert 8.8.8.8` depuis un PC du labo part
vraiment sur Internet : on voit les vrais routeurs du chemin et les vrais temps.

Les noms marchent aussi. Donnez au PC un serveur DNS (8.8.8.8, à la main ou
par le DHCP du routeur) : `nslookup google.com`, `ping google.com` et
`tracert google.com` envoient une vraie question DNS, qui sort de votre
ordinateur dans un vrai datagramme UDP. Sur un routeur, `ip name-server 8.8.8.8`
puis `ping google.com` affiche « Translating "google.com"...domain server
(8.8.8.8) [OK] » ; `ip host`, `ip domain name` et `show hosts` sont là aussi.

La fenêtre du nuage dit si votre ordinateur peut envoyer ces sondes. Windows et
macOS le permettent sans droits d'administrateur ; sous Linux, il faut les
« ping sockets », ouverts sur la plupart des distributions (sinon :
`sudo sysctl -w net.ipv4.ping_group_range="0 2147483647"`).

## De vrais octets

Chaque trame du labo s'écrit en vrais octets, tels qu'une carte réseau les met
sur le câble : longueurs et sommes de contrôle calculées, complétée par des
zéros jusqu'à 60 octets. Dans l'autre sens, le labo lit les octets d'une vraie
trame sans en perdre un seul : ce qu'il ne lit pas (IPv6, IS-IS…), il le
transporte tel quel. C'est la base pour brancher de vraies machines virtuelles
au labo.

Les tests le vérifient sur des captures de vraies machines (Alpine, FRRouting)
et, sous Linux en root, face au vrai noyau par une interface TAP : le noyau ne
répond à l'ARP, à l'écho et à l'UDP du labo que si chaque champ est juste, et une
connexion TCP s'ouvre, échange ses données et se ferme entre lui et un équipement du
labo.

## Le pare-feu FortiGate

Le **FortiGate-VM** de la palette parle FortiOS 7.4.4. Au premier login
(`admin`, mot de passe vide), il demande un nouveau mot de passe, comme le vrai.
Rien ne passe d'une interface à l'autre sans une politique qui l'accepte :

```
config system interface
    edit port2
        set ip 192.168.1.99 255.255.255.0
        set allowaccess ping
    next
end
config firewall policy
    edit 1
        set srcintf port2
        set dstintf port1
        set srcaddr all
        set dstaddr all
        set action accept
        set schedule always
        set service ALL
        set nat enable
    next
end
```

`get router info routing-table all`, `execute ping`, `diagnose sys session
list`, `diagnose sniffer packet` et `diagnose debug flow` montrent ce qu'il
fait ; en mode simulation, chaque décision du pare-feu est expliquée. Le lab
`labs/10-fortigate.netlab` en est un exemple.

## Le serveur Ubuntu

Le **serveur Ubuntu** de la palette est un Ubuntu Server 24.04. Son onglet
« Terminal » s'ouvre connecté (utilisateur `ubuntu`, mot de passe `ubuntu`) sur
un bash : `ip a`, `ip r`, `ip neigh`, `ping`, `tracepath`, `hostname -I`,
`sudo`, `history`, Ctrl+C, Ctrl+D, Ctrl+L et les touches de readline. Ses
textes ont été comparés à ceux des vrais programmes d'Ubuntu 24.04
(`tests/fixtures/linux_ubuntu.json`). Changer les tables du noyau demande
root, comme sur le vrai :

```
ubuntu@SRV1:~$ ip route add 10.9.0.0/16 via 192.168.1.1
RTNETLINK answers: Operation not permitted
ubuntu@SRV1:~$ sudo ip route add 10.9.0.0/16 via 192.168.1.1
[sudo] password for ubuntu:
```

L'onglet « Réglages » tient le fichier netplan du serveur (DHCP, ou une
adresse, une passerelle et un serveur DNS) et le compte. Un projet rouvert
démarre de ces réglages : ce qu'`ip` a changé est perdu, comme après un
redémarrage. Le lab `labs/11-linux.netlab` en est un exemple.

## VXLAN

Le routeur **Cisco CSR1000V** de la palette parle IOS XE 17.3. En plus de ce
que fait le 2911, il étend un réseau de niveau 2 au-dessus d'un réseau routé,
par VXLAN (unicast, *ingress replication*), comme sur un vrai CSR :

```
interface GigabitEthernet2
 no shutdown
 service instance 1 ethernet
  encapsulation untagged
bridge-domain 10
 member vni 6001
 member GigabitEthernet2 service-instance 1
interface nve1
 no shutdown
 source-interface Loopback0
 member vni 6001
  ingress-replication 2.2.2.2
```

`show nve vni`, `show nve peers`, `show nve interface nve1` et
`show bridge-domain` montrent l'état ; en mode simulation, on voit chaque trame
entrer dans son paquet VXLAN (UDP 4789) et en sortir de l'autre côté. Les
interfaces `Loopback` existent aussi sur le 2911.

## Listes d'accès

Sur les routeurs, les listes d'accès standard (1 à 99, 1300 à 1999) et étendues
(100 à 199, 2000 à 2699) filtrent vraiment le trafic, une fois posées sur une
interface par `ip access-group` :

```
access-list 110 deny icmp host 192.168.1.11 192.168.2.0 0.0.0.255 echo
access-list 110 permit ip any any
interface GigabitEthernet0/0
 ip access-group 110 in
```

Un paquet refusé est jeté, et le routeur prévient l'expéditeur (ICMP
« administratively prohibited ») : un ping depuis un routeur IOS affiche
`U.U.U`, un traceroute `!A`. `show access-lists` compte les paquets de chaque
entrée ; en mode simulation, on voit quelle liste a refusé quel paquet.

## OSPF

Les routeurs parlent OSPFv2 (RFC 2328) entre eux : Hello, élection du DR et du
BDR, échange des bases, LSA de routeur, de réseau, de résumé et externes,
plusieurs areas, calcul SPF, routes `O`, `O IA` et `O*E2` :

```
router ospf 1
 router-id 1.1.1.1
 passive-interface GigabitEthernet0/1
 network 10.0.12.0 0.0.0.3 area 0
 network 192.168.1.0 0.0.0.255 area 0
 default-information originate always
interface GigabitEthernet0/0
 ip ospf hello-interval 5
 ip ospf dead-interval 20
```

`show ip ospf`, `show ip ospf neighbor`, `show ip ospf interface`,
`show ip ospf database`, `show ip ospf border-routers` et `show ip protocols`
montrent l'état, avec les mots d'IOS 15 sur le 2911 et ceux d'IOS XE sur le
CSR1000V ; les voisins qui montent ou tombent sont dans le journal
(`%OSPF-5-ADJCHG`). Comme sur un vrai réseau, il faut attendre : 40 secondes
avant l'élection du DR, quelques secondes de plus pour le calcul des routes. En
mode simulation, chaque paquet OSPF est expliqué, et le labo dit pourquoi deux
routeurs ne deviennent pas voisins (minuteurs différents, mauvaise area,
router-id en double…).

## Les labs d'exemple

Le dossier `labs/` contient des projets prêts à ouvrir (fichiers `.netlab`) :

| Fichier | Ce qu'on y apprend |
| --- | --- |
| `01-deux-pc.netlab` | Deux PC dans le même réseau : `ping`, `ipconfig`, `arp -a` |
| `02-deux-reseaux.netlab` | Un routeur entre deux réseaux : passerelle, `tracert`, `show ip route` |
| `03-vlans-et-routeur.netlab` | Deux VLAN routés par un seul port du routeur (router-on-a-stick) |
| `04-exercice-routeur.netlab` | Exercice : configurer le routeur pour que les deux PC se joignent |
| `05-dhcp.netlab` | Le routeur donne les adresses par DHCP : `ipconfig /all`, `/release`, `/renew`, `show ip dhcp binding` |
| `06-internet.netlab` | Le labo relié au vrai Internet par du NAT : `ping 8.8.8.8`, `tracert 8.8.8.8`, `show ip nat translations` |
| `07-vxlan.netlab` | Un même réseau sur deux sites, par VXLAN entre deux CSR1000V : `show nve peers`, `show bridge-domain` |
| `08-acl.netlab` | Une liste d'accès étendue sur R1 : PC1 passe, PC3 est refusé ; `show access-lists` |
| `09-ospf.netlab` | Trois routeurs reliés par OSPF, en deux areas : `show ip ospf neighbor`, `show ip route ospf`, `show ip ospf database` |
| `10-fortigate.netlab` | Un FortiGate protège un LAN : politique, NAT, `get router info routing-table all`, `diagnose sys session list` |
| `11-linux.netlab` | Un serveur Ubuntu derrière un routeur : `ip a`, `ip r`, `ping`, `tracepath`, `sudo` |

Ils sont produits par `python tools/make_samples.py`, comme un élève les ferait :
équipements, câbles, puis commandes tapées dans les consoles.

## Tester

```bash
cd v2
python -m unittest discover -s tests
python tools/check_style.py
```

Les tests des fenêtres demandent Tk et un écran (ils sont sautés sinon). Sous
Linux sans écran : `xvfb-run -a python -m unittest discover -s tests`. Les
tests face au vrai noyau Linux (`tests/test_wire_linux.py`) demandent root :
`sudo python -m unittest discover -s tests -p test_wire_linux.py`.

## Comment c'est construit

Voir [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) : les erreurs de la v1 et les
règles de la v2.
