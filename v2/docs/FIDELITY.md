# Fidélité : d'où viennent les mots des appareils

Un appareil du labo répond avec les mots du vrai. Chaque texte a été vérifié
dans une source (documentation du constructeur, sortie réelle publiée) ou il est
dans la liste « pas encore vérifié » ci-dessous. Ce que le labo ne simule pas,
c'est le labo qui le dit, en français et en commençant par « Network LABS : » :
l'appareil n'invente jamais.

Quand un texte de cette page est vérifié ou corrigé, il change de liste dans le
même commit que le code.

## Cisco IOS (routeur 2911, switch Catalyst 2960)

### Vérifié

| Ce qui est affiché | Source |
| --- | --- |
| `ping` : en-tête, marques `! . U &`, ligne « Success rate is … » ; `traceroute` : lignes de saut, `!H`, `!N`, `!A` | [Cisco : ping et traceroute](https://www.cisco.com/c/en/us/support/docs/ios-nx-os-software/ios-software-releases-121-mainline/12778-ping-traceroute.html) |
| Premier écho perdu (`.!!!!`) pendant la résolution ARP ; `U.U.U` | [Cisco : limite des ICMP unreachable (500 ms)](https://www3-realm.cisco.com/en/US/docs/ios/12_4t/12_4t2/hticmpun.html), [PacketLife : traceroute timeouts](https://packetlife.net/blog/2008/dec/29/traceroute-timeouts/) |
| Ligne « VRF info: (vrf in name/id, vrf out name/id) » du traceroute | [Cisco : EVN, dépannage](https://cisco.com/en/US/docs/ios-xml/ios/evn/configuration/15-sy/evn-mgt-ts.html) |
| Messages `%LINK-3-UPDOWN`, `%LINK-5-CHANGED`, `%LINEPROTO-5-UPDOWN` (ports physiques) et leur ordre | [Forum Infosec Institute](https://community.infosecinstitute.com/discussion/comment/579551) |
| Erreurs de `ip address` (« Bad mask », « overlaps with ») | [Cisco : commande ip address](https://www.cisco.com/E-Learning/bulk/public/tac/cim/cib/using_cisco_ios_software/cmdrefs/ip_address.htm) |
| Mise en page de la `running-config` (sous-interfaces, `encapsulation dot1Q`) | [Cisco : exemple de configuration](https://www.cisco.com/en/US/tech/tk175/tk274/technologies_configuration_example09186a0080135834.shtml) |
| Entrées `CPU` statiques de `show mac address-table` | [Communauté Cisco : adresses MAC spéciales](https://community.cisco.com/t5/routing/special-mac-address-after-show-mac-address/td-p/3834246), [Cisco ME 3400 : show mac address-table](https://www.manualslib.com/manual/356474/Cisco-Me-3400.html?page=504) |
| Liste des VLAN autorisés (`51,52,61,62,100,400,556-558`) | [Communauté Cisco : Catalyst 2960-L](https://community.cisco.com/t5/switching/catalyst-2960-l-not-showing-trunk-allowed-vlans/m-p/3903683) |
| Console : historique de 10 commandes (`terminal history size`) | [O'Reilly : Cisco IOS in a Nutshell](https://www.oreilly.com/library/view/cisco-ios-in/0596008694/re824.html), [Cisco : commandes de base](https://www.cisco.com/en/US/docs/ios/fundamentals/command/reference/cf_l1.html) |
| Console : avec `logging synchronous`, un message attend la fin de la sortie de la commande, puis l'invite et la ligne tapée sont affichées de nouveau ; sans lui, il coupe la sortie ou la ligne | [O'Reilly : logging synchronous](https://www.oreilly.com/library/view/cisco-ios-in/0596008694/re544.html), [Cisco IE 3000 : journalisation](https://www.manualslib.com/manual/1280197/Cisco-Ie-3000.html?page=514) |
| Séquence d'échappement Ctrl+^ X (Ctrl+Maj+6, puis X) pour arrêter `ping` et `traceroute` | [Cisco : ping (privileged)](https://cisco.com/E-Learning/bulk/public/tac/cim/cib/using_cisco_ios_software/cmdrefs/ping.htm) |
| `interface range` : invite `(config-if-range)#`, plages `fa0/1 - 24` ou `f0/1-24`, listes séparées par des virgules ; chaque commande s'applique à chaque port de la plage | [Communauté Cisco : interface range](https://community.cisco.com/t5/switching/interface-ranfe-f0-1-24-or-interface-range-fa0-1-24/m-p/1228149), [O'Reilly : Network Warrior, Interface Ranges](https://www.oreilly.com/library/view/network-warrior/9780596101510/ch18s02.html) |
| Aide de `show ?` : `version` « System hardware and software status », `interfaces` « Interface status and configuration » | [Cisco : commandes show](https://www.cisco.com/en/US/docs/ios/fundamentals/command/reference/cf_s4.html), [Snabay Networking : commandes show](https://snabaynetworking.com/all-show-commands-in-cisco-switch-and-router/) |
| Aide de `show running-config \| ?` : `begin` « Begin with the line that matches », `count` « Count number of lines which match regexp », `exclude` « Exclude lines that match » | [Communauté Cisco : `show run \| ?`](https://community.cisco.com/t5/routing/what-is-a-quot-section-quot/m-p/4287116) |
| `\| count` : « Number of lines which match regexp = 0 » | [Communauté Cisco : compter des lignes](https://community.cisco.com/t5/switching/count-line-output-on-ios-cli/td-p/2219591), [socpuppet : to count or not count](https://socpuppet.blogspot.com/2014/08/to-count-or-not-count-cisco-style.html) |
| `--More--` : une sortie plus longue que l'écran (24 lignes par défaut) s'arrête ; Espace affiche l'écran suivant, Entrée la ligne suivante, une autre touche arrête la sortie ; `terminal length 0` : plus d'arrêt, pour cette session seulement | [O'Reilly : Cisco IOS in a Nutshell, terminal length](https://oreilly.com/library/view/cisco-ios-in/0596008694/re825.html), [Cisco : Configuration Fundamentals 12.2, l'interface en ligne de commande](https://www3-realm.cisco.com/en/US/docs/ios/12_2/configfun/command/reference/frf001.html), [Université de Tartu : l'invite --More--](https://courses.cs.ut.ee/all/MTAT.08.003/mat/1int/course/module2/2.1.4.6/2.1.4.6.html) |
| Serveur DHCP : aide `?` de `ip dhcp excluded-address` et `ip dhcp pool`, du mode `(dhcp-config)#` (`network`, `dns-server`, `lease`, les commandes non simulées), de `show ip dhcp ?` et de `clear ip dhcp binding` | [Cisco IOS-XE : modèle YANG du DHCP](https://github.com/CiscoDevNet/ydk-gen/blob/HEAD/profiles/bundles/yang/cisco-ios-xe/Cisco-IOS-XE-dhcp.yang), [IOS-XE : RPC du DHCP](https://github.com/CiscoDevNet/cisco-ios-xe-openapi-swagger/blob/HEAD/references/17181-YANG-modules/Cisco-IOS-XE-dhcp-rpc.yang), [genielibs](https://github.com/CiscoTestAutomation/genielibs/blob/HEAD/pkgs/sdk-pkg/src/genie/libs/sdk/apis/iosxe/dhcp/configure.py), [Jeremy's IT Lab](https://github.com/crowdedcrows/networking/blob/HEAD/ccna-jeremy-roadmap/50-dhcp-snooping/50-dhcp-snooping.md), [aide du mode dhcp-config](https://github.com/etoko/Blog/blob/HEAD/Published/enterprise_networks/infrastructure_services/dhcp.html), [`show ip dhcp ?`](https://github.com/alena250892/otus_network_engineer/blob/HEAD/lab_03_dhcp/DHCP/R1), [`dns-server ?`](https://github.com/xitizbasnet/Cisco-Switch-Documentation/blob/HEAD/08.%20Cisco%20Router%20Initial%20Configuration%20Guide.md), [`ip dhcp pool ?`](https://github.com/willku1024/github-page-blog/blob/HEAD/content/53019742.md) |
| `show ip dhcp binding` et `show ip dhcp pool` (colonnes, en-têtes) ; `show ip dhcp conflict` | [Sortie réelle d'IOS 15.4](https://github.com/baatochan/UniversityStuff/blob/HEAD/s06/rozlegle-sieci-komputerowe-lab/Lab11/11.2-r2.txt), [judexzhu : DHCP](https://github.com/judexzhu/CCNA/blob/HEAD/10%20Configuring%20DHCP.md), [Notes ENARSI](https://github.com/mariusavram123/cisco-notes/blob/HEAD/ENARSI/IPV4-IPV6-addressing-routing-review.md) |
| `%DHCPD-4-PING_CONFLICT: DHCP address conflict:  server pinged 192.168.1.11.` | [Journal d'un routeur](https://github.com/P3t3rp4rk3r/My_Dirty_Scripts/blob/HEAD/trainings/Log%20Analysis/cisco.log) |
| Les pools dans la `running-config` : après les lignes `enable`, avant `no ip domain lookup`, un `!` après chaque pool et un de plus après le dernier | [892J](https://github.com/kstm-su/ictsc9_final/blob/HEAD/config/892j.txt), [2911](https://github.com/freebook/Network/blob/HEAD/Cisco/example/2911.txt), [841M](https://github.com/tcpipworkshop/Cisco_IOS/blob/HEAD/841M_INIT), [routeur de frog3](https://github.com/netgroup-polito/frog3/blob/HEAD/docs/Cisco%20UCS/Router-config-backups/router-config-final), [R1 sauvegardé](https://github.com/rarodrigo/backup_configuration/blob/HEAD/backup/R1_running.txt) |
| Listes d'accès standard : aide de `access-list ?` (les sortes de listes et leurs plages), `access-list 1 ?` (`deny`, `permit`, `remark`), `permit ?` (« Address to match », « Any source host », « A single host address »), « Wildcard bits », « Log matches against this entry », « Comment up to 100 characters », `show access-lists ?` (« ACL number », « ACL name ») | [Routeur IOS 15 : `access-list ?`](https://github.com/xitizbasnet/Cisco-Switch-Documentation/blob/HEAD/08.%20Cisco%20Router%20Initial%20Configuration%20Guide.md), [TD lab 5](https://github.com/PiotrRogulski/TD_lab5/blob/HEAD/Routers/R4.txt), [recurseit : ACL](https://github.com/davidsamuelps/recurseit/blob/HEAD/content/post/2016/07/2016-07-23-acls-filtering-insights/index.md), [CCNA 28](https://github.com/aliakbarasa/sw/blob/HEAD/CCNA-28.txt), [ITI](https://github.com/m0khtarwael/ITI_Cybersecurity_SummerTraining_Notes/blob/HEAD/Session_07-Routing-and-Switching/4%20aug%202026.TXT), [Packet Tracer : NAT](https://github.com/PPPerryPan/blog/blob/HEAD/blogs/tech/networking/Cisco/Packet%20Tracer/Lab/11.md), [`log`](https://github.com/masumndc1/zim/blob/HEAD/cisco/ccnp/routing/bgp/chapter14_internal_bgp.html), [Quagga : filter.c](https://github.com/Quagga/quagga/blob/HEAD/lib/filter.c), [`show access-lists ?`](https://github.com/legioner9/NNet/blob/HEAD/packettracer/_arh/common/global/glob.man) |
| `show access-lists` : « Standard IP access list 1 », « 10 permit 192.168.10.0, wildcard bits 0.0.0.255 (4 matches) », « (1 match) », un hôte sans masque, `deny` aligné sur `permit` ; « % Access rule can't be configured at higher sequence num as it is part of the existing rule at sequence num 30 » pour une entrée qu'une entrée plus haute contient déjà ; dans la `running-config`, après les routes : « access-list 1 deny   any », l'hôte sans `host`, la remarque avant l'entrée qui la suit, une deuxième remarque qui remplace la première | [Sortie réelle d'IOS 15.4](https://github.com/baatochan/UniversityStuff/blob/HEAD/s06/rozlegle-sieci-komputerowe-lab/Lab9/R3.txt), [Lab 18](https://github.com/Kiro47/CCNA-Training-Notes/blob/HEAD/Day_3/Labs/Day_3_Lab_18.md), [campus-vlan-radius-lab](https://github.com/keanehatescoding/campus-vlan-radius-lab/blob/HEAD/report/evidence/T17-T18-r1-acl-nat.txt), [ACL standard numérotée](https://github.com/notnotnithin/Networking-Concepts/blob/HEAD/Notes/08-network-security/09-standard-numbered-acl.md), [IOS 15.4](https://github.com/demonxblaze/CCNA3/blob/HEAD/ZAGREB/RT-zg.txt), [IOS 15.9](https://github.com/timbits16/TrialAndErrorConfigs/blob/HEAD/SpringR2) |
| Listes étendues : aide de `access-list 101 ?` (`deny`, `dynamic`, `permit`, `remark`), des protocoles (« An IP protocol number », de `ahp` à `udp`), de la source et de la destination (« Source address », « Source wildcard bits », « Any source host », « A single source host », « Hostname or A.B.C.D », de même pour « Destination »), des options (`dscp`, `fragments`, `log`, `log-input`, `precedence`, `time-range`, `tos`) ; le numéro de chaque protocole | [zim : aide d'IOS 15](https://github.com/masumndc1/zim/blob/HEAD/cisco/ccnp/routing/bgp/chapter14_internal_bgp.html), [VirtualRouter : IOS 12.4](https://github.com/ErikSorensen26/VirtualRouter/blob/HEAD/VirtualRouter/configs/Extra/globalConfig), [cisco_acl_intp : tables d'IOS](https://github.com/stereocat/cisco_acl_intp) |
| Ports d'une liste étendue : `eq`, `gt`, `lt`, `neq`, `range` et leurs aides (« Match only packets on a given port number »…), « Port number », les noms des ports TCP et UDP et leurs aides (« World Wide Web (HTTP, 80) », « Domain Name Service (DNS, 53) »…) ; sur IOS XE, `dvmrp` et `object-group` parmi les protocoles, `msrpc`, `onep-plain`, `onep-tls` et `syslog` parmi les ports TCP, sans `drip` | [cisco_acl_intp : aides d'IOS](https://github.com/stereocat/cisco_acl_intp/blob/HEAD/spec/cisco_acl_intp/acespec_proto_spec.rb), [Notes Netacad 5.4.3](https://github.com/Mcutrer5/Networking/blob/HEAD/Network%20Implementation/Modules/Module%205%20ACLs%20for%20IPv4%20Configuration/5.4%20Configure%20Extended%20IPv4%20ACLs/5.4.3%20Protocols%20and%20Ports.md) |
| `show access-lists` d'une liste étendue : « Extended IP access list 100 », « 10 permit tcp host 192.168.10.3 host 10.2.2.1 eq 22 », « 20 permit tcp any any eq www (203 matches) », `deny` sans espace en plus, `host` devant une adresse seule, `eq 80` montré `eq www` ; dans la `running-config`, « access-list 100 deny   tcp … » (aligné sur `permit`), `eq lpd` pour TCP 515 mais `eq 515` pour UDP | [Sortie réelle d'IOS 15.4](https://github.com/baatochan/UniversityStuff/blob/HEAD/s06/rozlegle-sieci-komputerowe-lab/Lab9/R3.txt), [OTUS : lab 11](https://github.com/AlexeyKislitsyn/AlexeyKislitsyn/blob/HEAD/Basic/lab11/README.MD), [ZipTie : sorties d'un routeur IOS](https://github.com/kruser/ziptie/blob/HEAD/ziptie.adapters.cisco.ios/scripts/tests/DataIOSRouter.pm) |
| `ip access-group` : `?` (« IP access list (standard or extended) », « IP expanded access list (standard or extended) », « Access-list name », « inbound packets », « outbound packets ») ; « % Incomplete command. » sans `in` ni `out` (aussi pour `no ip access-group 1`) ; `no ip access-group out` accepté ; dans la `running-config`, ` ip access-group 1 in` puis ` … out` juste après ` ip address`, avant ` ip nat` ; une liste qui n'existe pas laisse tout passer | [Sorties réelles d'IOS 15.4](https://github.com/baatochan/UniversityStuff/blob/HEAD/s06/rozlegle-sieci-komputerowe-lab/Lab9/R1%26%26R2.txt), [Configuration réelle (DMVPN)](https://github.com/cidrblock/netcopa/blob/HEAD/configurations/cisco_ios-dmvpn.cfg), [Cisco : Security Command Reference (copie)](https://github.com/lucas0/empath/blob/HEAD/scrapper/pages/td_docs_ios-xml_ios_security_d1_sec-d1-cr-book_sec-cr-i1.html) |
| Un paquet refusé par une liste : le routeur le jette et répond « administratively prohibited unreachable » (ICMP 3, code 13), même pour un paquet qui lui est adressé, depuis l'adresse de l'interface ; le routeur IOS qui pingue affiche `U.U.U` (au plus une erreur ICMP toutes les 500 ms) ; `traceroute` marque `!A` ; aucune erreur ICMP pour un paquet de diffusion ou venu de 0.0.0.0 | [Cisco : Ping et Traceroute, doc 12778 (copie)](https://github.com/lucas0/empath/blob/HEAD/scrapper/pages/support_docs_ios-nx-os-software_ios-software-releases-121-mainline_12778-ping-traceroute.html), [RFC 1812 (4.3.2.7)](https://datatracker.ietf.org/doc/html/rfc1812#section-4.3.2.7) |
| NAT : aide de `ip nat ?` (« Inside address translation », « Outside address translation », « Define pool of addresses »), `ip nat inside source ?` (« Specify access list describing local addresses », « Specify static local->global mapping »), `list 1 ?` (« Specify interface for global address », « Name pool of global addresses »), « Overload an address translation », « Access list number for local addresses », « Access list name for local addresses », « Inside local IP address », « Start IP address », « End IP address », « Specify the network mask », « Specify the prefix length » ; sur une interface, `ip nat ?` (« Inside interface for address translation », « Outside interface for address translation ») ; `show ip nat ?` (« Translation statistics », « Translation entries ») | [Cisco IOS-XE : modèle YANG du NAT](https://github.com/janlindblad/bookzone/blob/HEAD/7-service/packages/cisco-iosxe/src/yang/Cisco-IOS-XE-nat.yang), [Packet Tracer : NAT statique](https://github.com/PPPerryPan/blog/blob/HEAD/blogs/tech/networking/Cisco/Packet%20Tracer/Lab/10.md), [Packet Tracer : NAT dynamique](https://github.com/PPPerryPan/blog/blob/HEAD/blogs/tech/networking/Cisco/Packet%20Tracer/Lab/11.md), [Static NAT Lab 44](https://github.com/wuwwa/eotssa.github.io/blob/HEAD/source/_posts/IT/Static%20NAT%20Configurations%20-%2044%20-%201.md), [genielibs : NAT](https://github.com/CiscoTestAutomation/genielibs/blob/HEAD/pkgs/sdk-pkg/src/genie/libs/sdk/apis/iosxe/nat/configure.py) |
| `show ip nat translations` : rien du tout quand la table est vide ; l'en-tête « Pro Inside global      Inside local       Outside local      Outside global » et ses colonnes ; les flux (`icmp`, `udp`) avant les entrées simples `---` ; un pool sans `overload` prête une adresse (une entrée `---`) puis ajoute un flux ; PAT n'ajoute que des flux ; l'identifiant ICMP changé par PAT montré du côté « Outside global » (« icmp 209.165.200.4:1024 192.168.10.6:18   209.165.201.10:18  209.165.201.10:1024 ») ; l'entrée d'une règle statique toujours là, et le flux qu'un ping venu de l'extérieur y ajoute ; ICMP gardé 1 minute, une adresse prêtée 24 heures ; `show ip nat` seul : « % Incomplete command. » | [Sortie réelle d'IOS 15.4](https://github.com/baatochan/UniversityStuff/blob/HEAD/s06/rozlegle-sieci-komputerowe-lab/Lab12/13%20-%20Gateway), [CML : CCNA Prep NAT (IOL-XE)](https://github.com/CiscoDevNet/cml-community/blob/HEAD/lab-topologies/ccna-prep/s2e3/CCNA_Prep_2025_-_S2E3_-_NAT.yaml), [jwrightazure : NAT](https://github.com/jwrightazure/lab/blob/HEAD/NAT-basic/readme.md), [gervold : lab 12](https://github.com/gervold/otus-network-engineer/blob/HEAD/labs/lab12/README.md), [veron-33 : lab 12](https://github.com/veron-33/otus_network_engineer/blob/HEAD/labs/12/README.md), [fherbet : VERIFY.log](https://github.com/fherbet/MyLABs/blob/HEAD/1.My1LAB/LOGS/VERIFY.log), [mchirico : NAT et NTP](https://github.com/mchirico/chirico/blob/HEAD/switch/Notes_soekris30) |
| Messages du NAT : « Dynamic mapping in use, do you want to delete all entries? [no]: » (après une ligne vide), pour la règle de la liste d'accès quel que soit le pool tapé ; « Static entry in use, do you want to delete child entries? [no]: » ; « %Dynamic mapping in use, cannot change » ; « %Pool PUBLIC in use, cannot redefine », « %Pool PUBLIC in use, cannot destroy », « %Pool PUBLIC not found » ; « %Translation not found » ; une règle qui nomme un pool absent acceptée sans rien dire | [Sortie réelle d'IOS 15.4](https://github.com/baatochan/UniversityStuff/blob/HEAD/s06/rozlegle-sieci-komputerowe-lab/Lab12/13%20-%20Gateway), [genielibs : NAT](https://github.com/CiscoTestAutomation/genielibs/blob/HEAD/pkgs/sdk-pkg/src/genie/libs/sdk/apis/iosxe/nat/configure.py), [ahmedargoubi : NAT1](https://github.com/ahmedargoubi/CCNA/blob/HEAD/LABs/Network%20services/NAT1.md), [CarmineN00 : lab 8](https://github.com/CarmineN00/containerlab-net-labs/blob/HEAD/enarsi/rs-lab08-pbr-route-redistribution/README.md), [hikalium : notes IOS](https://github.com/hikalium/note/blob/HEAD/cisco_ios.md) |
| NAT dans la `running-config` : ` ip nat inside` (ou `outside`) puis ` ip virtual-reassembly in` après l'adresse de l'interface, et ` ip virtual-reassembly in` qui reste après `no ip nat inside` ; `ip nat pool NOM début fin netmask M` (ou `prefix-length N`, comme tapé), puis `ip nat inside source list 1 pool NOM overload` ou `… interface GigabitEthernet0/1 overload`, puis `ip nat inside source static`, juste avant les routes ; un routeur répond à l'ARP pour l'adresse globale d'une règle statique (« no-alias » l'en empêche) | [2911](https://github.com/freebook/Network/blob/HEAD/Cisco/example/2911.txt), [c2911](https://github.com/tireland1985/cisco-config-examples/blob/HEAD/c2911-router.conf), [ZFCrow R1](https://github.com/ZFCrow/NetworkDesign/blob/HEAD/Config%20File/R1.txt), [IOS 15.4](https://github.com/demonxblaze/CCNA3/blob/HEAD/ZAGREB/RT-zg.txt), [ISP](https://github.com/MichalRozsival/configuration-agent/blob/HEAD/scenarios/acl/isp.txt), [R18](https://github.com/kononenko-yury/otus-network-practics/blob/HEAD/lab36/R18), [frog3](https://github.com/netgroup-polito/frog3/blob/HEAD/docs/Cisco%20UCS/Router-config-backups/router-config-final), [lab 92](https://github.com/emilgaripov/ccie_labs/blob/HEAD/_answer_configs/labs/lab092/task1/r2.txt), [Cisco IOS-XE : modèle YANG du NAT](https://github.com/janlindblad/bookzone/blob/HEAD/7-service/packages/cisco-iosxe/src/yang/Cisco-IOS-XE-nat.yang) |

| Interfaces loopback : à la création, seul « %LINEPROTO-5-UPDOWN: Line protocol on Interface Loopback0, changed state to up » (IOS 15.2, IOS XE 17.3 et 17.7) ; `shutdown` : « %LINK-5-CHANGED: … administratively down » puis « %LINEPROTO-5-UPDOWN: … down », `no shutdown` : « %LINK-3-UPDOWN: … up » puis « %LINEPROTO-5-UPDOWN: … up » ; aide de `interface loopback ?` (« <0-2147483647>  Loopback interface number ») | [IOS 15.2](https://github.com/ar00k/kaleta_projekt_1/blob/HEAD/kaleta/R3/run.txt), [ipspace : script Tcl](https://blog.ipspace.net/2007/05/use-tcl-script-to-change-interface/), [CSR1000V 17.3.5](https://github.com/alexw216/Cisco-IOS-XE-Zero-Touch-Provisioning-ZTP-Lab/blob/HEAD/console-output/tftp/csr1-console-log.txt), [C9300 17.7.1](https://github.com/jeremycohoe/IOSXE-Zero-Touch-Provisioning/blob/HEAD/logs/pod08-xelab-vlan1.txt) |
| Une loopback : dans la `running-config`, avant les ports ; dans `show ip interface brief`, après les ports ; ses routes `C` et `L` (une loopback /32 n'a que sa route `C`) | [IOS 15.2](https://github.com/ar00k/kaleta_projekt_1/blob/HEAD/kaleta/R3/run.txt), [IOS 15](https://github.com/baatochan/UniversityStuff/blob/HEAD/s06/rozlegle-sieci-komputerowe-lab/Lab5/5.2%20R2.txt), [CSR1000V 17.3.5](https://github.com/alexw216/Cisco-IOS-XE-Zero-Touch-Provisioning-ZTP-Lab/blob/HEAD/console-output/tftp/csr1-console-log.txt) |

### Pas encore vérifié

- Les messages `%LINK` et `%LINEPROTO` des interfaces VLAN (SVI).
- Loopbacks : le moment des messages (le labo écrit `%LINK` tout de suite et
  `%LINEPROTO` une seconde après, comme pour un port) ; `no interface loopback 0`
  n'écrit rien dans le labo ; un paquet routé vers une autre adresse du réseau
  d'une loopback est jeté sans message ICMP ; `interface range loopback …` est
  dit non simulé.
- Serveur DHCP : les aides « Router's name or IP address » (`default-router`), de
  `domain-name WORD` et de `show ip dhcp pool WORD`, celles de `clear ip`
  (« IP »), des adresses de `clear ip dhcp binding` et `conflict`, « Clear all
  conflicts » et « DHCP vrf conflicts » ; `network` avec des bits d'hôte (le
  labo garde le réseau) ; `show ip dhcp pool` d'un pool sans `network` ;
  « Infinite » dans `show ip dhcp binding` pour un bail sans fin ; `no` ou
  `clear` d'un élément qui n'existe pas (le labo ne dit rien).
- Le serveur DHCP vérifie l'adresse par deux pings de 500 ms et attend la fin de
  sa résolution ARP : son OFFER part environ 2 s après le DISCOVER.
- Le second tableau de `show vlan` (colonnes Type, SAID, MTU…) et les sections
  « Remote SPAN VLANs » et « Primary Secondary Type Ports ».
- Le refus d'un `enable secret` égal à l'`enable password` (trois lignes).
- Le refus de deux sous-interfaces sur le même VLAN (`encapsulation dot1Q`).
- « % Please answer 'yes' or 'no'. » (question de `reload`).
- « Configuring from terminal, memory, or network [terminal]? » (`configure` seul).
- « %Error opening nvram:/startup-config (No such file or directory) ».
- Les numéros absolus des lignes vty dans les messages de connexion.
- L'ordre des commandes d'un port de switch dans `show running-config`.
- Les caractères refusés dans `hostname`.
- Un historique pour le mode EXEC et un autre pour les modes de configuration.
- Le labo arrête le `ping` dès Ctrl+Maj+6 (beaucoup d'IOS le font) et ignore le
  X qui suit. Un `ping` arrêté avant la fin de son premier écho affiche
  « Success rate is 0 percent (0/0) ».
- Les textes d'aide des commandes que le labo ne simule pas
  (`netlabs/vendors/ios/unsimulated.py`), sauf les deux vérifiés plus haut, et
  ceux des filtres de sortie (`netlabs/vendors/ios/filters.py`) : « Output
  modifiers », « Include lines that match », « Regular Expression ».
- Parmi ces commandes, celles qu'IOS accepte seules (`<cr>` dans l'aide) et
  celles qui demandent une suite (« % Incomplete command. », par exemple
  `router ospf` ou `show vtp`).
- Les filtres `| include`, `| exclude`, `| begin` et `| count` lisent le motif
  comme une expression régulière de Python : le `_` d'IOS (espace, virgule,
  début ou fin de ligne) n'est pas simulé. « Building configuration... » est
  filtré comme les autres lignes.
- `interface range` : l'aide « interface range command » ; le `^` d'une plage
  fausse, que le labo met sous le port ou le numéro qui n'existe pas ; un
  message que chaque port afficherait (« % Access VLAN does not exist.
  Creating vlan 20 ») montré une seule fois.
- `clock`, `debug` et `undebug` tapés en mode utilisateur (`Router>`) : refusés
  avec le `^` sous le premier mot, comme les autres commandes privilégiées.
- `--More--` : le premier écran fait la longueur moins une ligne (celle de
  « --More-- ») ; les espaces autour de « --More-- » et son effacement quand la
  sortie continue ; une ligne plus large que la fenêtre comptée comme une seule ;
  l'aide `?` qui s'arrête aussi ; les messages de la console qui attendent la
  fin de la sortie. Les textes d'aide « Set number of lines on a screen » et
  « Number of lines on screen (0 for no pausing) », et la plage 0 à 512.
- Listes d'accès : la plage `<1-2699>` de `show access-lists ?` (Packet Tracer
  montre `<1-199>`) ; les aides de `clear access-list counters` ; le refus d'une
  remarque de plus de 100 caractères (le labo le dit à sa place) ; `no
  access-list 1 permit …` qui efface toute la liste 1 (ce que tous les cours
  disent) ; une entrée identique à une entrée plus haute, refusée avec le même
  message qu'une entrée contenue ; les listes dans l'ordre de leur numéro. Un vrai
  routeur prend aussi un nom d'hôte à la place de l'adresse (« Translating
  "deny" ») : le labo ne prend que des adresses.
- Listes étendues : les aides des messages ICMP (`echo` « Echo (ping) »,
  `unreachable` « All unreachables »…, recopiées de Packet Tracer), « ICMP
  message type », « ICMP message code » et « Match established connections » ;
  un type ICMP tapé en chiffres qui reste en chiffres ; un protocole tapé en
  chiffres montré par son nom (`89` devient `ospf`) ; une entrée identique à une
  entrée de la liste, ignorée sans message ; `eq 514` en TCP sur IOS XE (montré
  `cmd`) et les ports UDP d'IOS XE (ceux d'IOS 15).
- `ip access-group` : une liste sortante qui ne filtre pas ce que le routeur
  envoie lui-même (ce que disent les cours) ; `no ip access-group 5 in` alors que
  la liste 7 est posée (le labo l'enlève) ; la liste entrante vue avant le TTL et
  le NAT, la sortante après le NAT ; l'erreur ICMP d'un paquet traduit par le
  NAT, envoyée à l'adresse d'avant la traduction.

- NAT : la plage `<1-2699>` de `list` (Packet Tracer montre `<1-199>`) ; les
  aides « Pool name for global addresses » (modèle YANG), « Inside global IP
  address », « Network mask », « Prefix length », « IP NAT information », « NAT
  interface commands », « Show extra information », celles de `ip
  virtual-reassembly` et de `clear ip nat translation *` (Packet Tracer écrit
  « Clear dynamic translation » et « Deletes all dynamic translations ») ; la
  réponse « no » aux deux questions (le labo garde tout) ; aucune ligne vide
  avant la question d'une règle statique ; UDP gardé 300 secondes (la valeur
  par défaut que Cisco documente).
- NAT : le routeur répond aussi à l'ARP pour les adresses d'un pool qui sont dans
  le sous-réseau d'une interface outside. PAT garde le port (ou l'identifiant
  ICMP) quand il est libre, sinon prend le premier libre de son groupe (0-511,
  512-1023, 1024-65535), comme Cisco le décrit ; IOS XE (CML) et Packet Tracer
  prennent 1024 et les suivants. Un paquet qu'une règle prend sans adresse à lui
  donner (pool épuisé ou absent, interface sans adresse) est jeté. Les lignes du
  labo : masque refusé, pool dont la fin vient avant le début ou sort du réseau,
  `no` d'une règle qui n'existe pas, deux règles statiques pour une même adresse
  (IOS demande alors `extendable`).

## Cisco IOS XE (routeur CSR1000V, 17.3)

Le CSR1000V reprend tout le routeur IOS ci-dessus, avec ce qui change sur
IOS XE, et VXLAN.

### Vérifié

| Ce qui est affiché | Source |
| --- | --- |
| Ports `GigabitEthernet1` à `4` (sans emplacement) ; dans la `running-config`, chaque port finit par ` negotiation auto`, ` no mop enabled`, ` no mop sysid` ; `line con 0` puis ` stopbits 1` ; pas de `no service password-encryption` | [CML : VXLAN unicast (CSR 16.6)](https://github.com/networklessons/labs/blob/HEAD/cml/VXLAN/vxlan-unicast-final.yaml), [CSR1000V](https://github.com/nickrusso42518/racc/blob/HEAD/samples_nohash/csr1_20210629T142431/show_running-config.txt) |
| `show ip interface brief` : la colonne Protocol complétée à 8 caractères (« up      ») | [CSR1000V 17.3.5](https://github.com/alexw216/Cisco-IOS-XE-Zero-Touch-Provisioning-ZTP-Lab/blob/HEAD/console-output/tftp/csr1-console-log.txt) |
| `show ip route` : la légende d'IOS XE (« m - OMP », « n - NAT, Ni - NAT inside, No - NAT outside, Nd - NAT DIA »…) | [CSR1000V 17.3.1a](https://github.com/muhammad-rafi/pyats-aetest/blob/HEAD/pyats_test_project/logs/csr1000v-1-2022-12-05-03:21:32.log), [CSR1000V 17.3.5](https://github.com/alexw216/Cisco-IOS-XE-Zero-Touch-Provisioning-ZTP-Lab/blob/HEAD/console-output/tftp/csr1-console-log.txt) |
| VXLAN dans la `running-config` : `bridge-domain 10 ` (avec une espace), ` member vni 6001`, ` member GigabitEthernet2 service-instance 1`, avant les interfaces ; ` service instance 1 ethernet` et `  encapsulation untagged` à la fin du port ; `interface nve1` : ` no ip address`, ` source-interface Loopback0`, ` member vni 6001`, `  ingress-replication 2.2.2.2`, ` !`, ` no mop enabled`, ` no mop sysid` | [Notes ENCOR : VXLAN (CSR 17.3.8a)](https://github.com/mariusavram123/cisco-notes/blob/HEAD/ENCOR/Overlay-Tunnels-VXLAN.md), [CML : VXLAN unicast](https://github.com/networklessons/labs/blob/HEAD/cml/VXLAN/vxlan-unicast-final.yaml), [netlab : VXLAN sur IOS](https://github.com/ipspace/netlab/blob/HEAD/netsim/ansible/templates/vxlan/ios.j2) |
| `show nve vni` (colonnes, « N/A », « L2DP », « CLI ») ; l'état « BD Down/Re » | [Notes ENCOR : VXLAN (CSR 17.3.8a)](https://github.com/mariusavram123/cisco-notes/blob/HEAD/ENCOR/Overlay-Tunnels-VXLAN.md), [genieparser : show nve](https://github.com/CiscoTestAutomation/genieparser/blob/HEAD/src/genie/libs/parser/iosxe/show_nve.py) |
| `show nve peers` (en-tête, « L2DP », « ---- », « -/- ») et `show nve interface nve1` (quatre lignes, « (primary:1.1.1.1 vrf:0) ») ; « (primary: UNKNOWN vrf: 0) » | [DEVWKS-2601 (CSR 16.8.1a)](https://github.com/RunSi/DEVWKS-2601/blob/HEAD/scripts/first_yaml/iosxe/iosxe.yaml), [genieparser : show nve](https://github.com/CiscoTestAutomation/genieparser/blob/HEAD/src/genie/libs/parser/iosxe/show_nve.py) |
| `show bridge-domain 10` : en-tête, membres, table des adresses (MAC en majuscules, « forward dynamic », âge qui descend depuis 300), pseudo-port « nve1.VNI6001, VxLAN » et sa ligne « src: … dst: … » | [Notes ENCOR : VXLAN (CSR 17.3.8a)](https://github.com/mariusavram123/cisco-notes/blob/HEAD/ENCOR/Overlay-Tunnels-VXLAN.md) |
| Sur le câble : UDP vers le port 4789, port source tiré d'un hachage de la trame (49152 à 65535), en-tête VXLAN de 8 octets avec le VNI | [RFC 7348](https://datatracker.ietf.org/doc/html/rfc7348) |

### Pas encore vérifié

- Les invites `(config-if-srv)#`, `(config-bdomain)#` et `(config-if-nve-vni)#`,
  et `(config-if)#` pour l'interface nve.
- Les textes d'aide des nouvelles commandes (`service instance`,
  `encapsulation`, `rewrite`, `bridge-domain`, `member`, `source-interface`,
  `ingress-replication`, `show nve ?`, `negotiation`, `mop`, `stopbits`) et
  leurs plages (`<1-8000>`, `<1-16000>`, `<4096-16777215>`, `<1-4096>`).
- Les lignes du labo qui refusent : deux VNI dans un bridge-domain, un VNI ou
  une service instance déjà pris, une encapsulation déjà prise sur le port,
  `rewrite` avant `encapsulation dot1q`, une adresse de VTEP impossible.
- La place de ` shutdown` et de ` description` dans le bloc `interface nve1` ;
  le ` !` après ` member vni` seulement quand il a des VTEP ; ` member vni`
  avant ` member GigabitEthernet2 …` ; une service instance sans
  `encapsulation`.
- L'interface nve dans `show ip interface brief` (« unassigned », « unset », et
  « down down » sans source) ; l'état « Down » de `show nve vni` pour une nve
  arrêtée ou sans source ; `show nve interface` d'une nve absente (rien).
- `show bridge-domain` : « State: UP » toujours, une table vide, l'ordre des
  adresses (celui de l'apprentissage).
- La `running-config` d'un CSR neuf : `line vty 0 4` et ` login` (le CML
  montre d'autres lignes vty), et les nombreuses lignes que le labo ne simule
  pas (licence, `platform`, `crypto pki`…) ; `version 17.3`.
- `stopbits ?` ne montre que `1` ; `speed` et `duplex` sont dits non simulés.
- Le premier paquet VXLAN vers un VTEP est perdu pendant la résolution ARP du
  routeur suivant, comme tout paquet routé par IOS.

## Windows 11 (invite de commandes)

Le PC parle français par défaut (un Windows français) ou anglais.

### Vérifié

| Ce qui est affiché | Source |
| --- | --- |
| `tracert` : 30 sauts par défaut, options `-d`, `-h`, `-w` | [Microsoft : tracert](https://learn.microsoft.com/windows-server/administration/windows-commands/tracert) |
| En-tête « Tracing route to 22.110.0.1 over a maximum of 30 hops » sans deux-points quand la destination est une adresse | [Microsoft : KB 162326](https://support.microsoft.com/kb/162326/en-us) |
| « PING: transmit failed. General failure. » (pas de route, carte débranchée) | [Alphr](https://www.alphr.com/ping-transmit-failed-general-failure/), [TechNewsToday](https://www.technewstoday.com/ping-transmit-failed-general-failure) |
| `ipconfig` en anglais : libellés, points, « Media disconnected » ; `arp -a` : colonnes, adresses MAC en minuscules ; messages de `ping` en anglais ; commande inconnue | Sorties réelles de Windows 10 et 11, reprises de la v1 |
| Historique de 50 commandes (taille par défaut de l'historique de la console) | [Microsoft : Hey, Scripting Guy!](https://devblogs.microsoft.com/scripting/?p=65623) |
| `ipconfig` et `ipconfig /all` en français : chaque libellé, recopié de sorties réelles de Windows 10 et 11 ; les lignes DHCP (« Bail obtenu », « Bail expirant », « Serveur DHCP ») et leur place ; « Liste de recherche du suffixe DNS » ; les passerelles et serveurs DNS suivants sur des lignes qui commencent par 39 espaces ; les dates (« mardi 8 octobre 2024 13:33:44 ») | [WheelR00t : TP 3](https://github.com/WheelR00t/Tp3/blob/HEAD/Tp3.md), [Akram-abdl : réseau B1](https://github.com/Akram-abdl/ReseauB1/blob/HEAD/README.md), [Deyykoo : TP 1](https://github.com/Deyykoo/TP-RESEAU-B2/blob/HEAD/TP1/TP1.md), [Mediaschool](https://github.com/Mediaschool-IRIS-BTS-SISR-2025/Vinc_PS1/blob/HEAD/bug.txt), [Simplon : DHCP](https://github.com/simplonco/infra-le-protocole-dhcp/blob/HEAD/README.md), [BTS La Salle Avignon](https://github.com/bts-lasalle-avignon-ressources/guide-reseaux/blob/HEAD/docs/interface-windows.md), [tokenade](https://github.com/pi-infected/tokenade/blob/HEAD/crates/tokenade-core/tests/fixtures/windows/ipconfig_all.txt) |
| `ipconfig /all` en anglais avec un bail : « Lease Obtained », « Lease Expires », « DHCP Server », « DNS Suffix Search List », leur place, les dates (« Monday, December 12, 2022 7:42:31 PM ») ; un bail sans fin qui expire environ 2^32 secondes plus tard | [Microsoft : Azure, plusieurs adresses IP](https://github.com/MicrosoftDocs/azure-docs/blob/HEAD/includes/load-balancer-multi-ip-portal.md), [Yandex Cloud : options DHCP](https://github.com/yandex-cloud/docs/blob/HEAD/en/_tutorials/infrastructure/dhcp-options.md) |
| `ipconfig /renew` et `/release` : l'ordre des vérifications (nom de carte, adresse fixe, câble débranché, adresse déjà libérée), les messages anglais, le titre puis l'erreur seule en cas d'échec, la liste de `ipconfig` en cas de réussite | [Code de Windows Server 2003 : ipconfig.c](https://github.com/selfrender/Windows-Server-2003/blob/HEAD/net/tcpip/commands/ipconfig/ipconfig.c), [ipconfig.mc](https://github.com/selfrender/Windows-Server-2003/blob/HEAD/net/tcpip/commands/ipconfig/ipconfig.mc), [display.c](https://github.com/selfrender/Windows-Server-2003/blob/HEAD/net/tcpip/commands/ipconfig/display.c) |
| Client DHCP : 4, 8 puis 16 s (± 1 s) entre deux DHCPDISCOVER ; renouvellement à la moitié du bail (T1) auprès du serveur, puis à 7/8 (T2) en broadcast ; une nouvelle demande après la moitié du temps restant, au moins 60 s | [RFC 2131, sections 4.1 et 4.4.5](https://www.rfc-editor.org/rfc/rfc2131) |
| `ping` en français : « Envoi d’une requête 'Ping'  … avec 32 octets de données : », « Réponse de … : octets=32 temps=14 ms TTL=128 », les statistiques | [WheelR00t : TP 3](https://github.com/WheelR00t/Tp3/blob/HEAD/Tp3.md) |

### Pas encore vérifié

- Les messages de `ipconfig /renew` et `/release` d'un Windows français (échec,
  adresse fixe, câble débranché, adresse déjà libérée) : le labo dit ce qui se
  passe à leur place. « temps<1ms » de `ping` en français.
- `ipconfig /renew` n'affiche rien avant la fin, comme le code de Windows
  Server 2003 ; Windows 11 n'a pas été observé. Ctrl+C l'arrête (« ^C ») et le
  client DHCP continue.
- La date et l'heure du PC : celles de l'ordinateur quand le labo démarre, puis
  le temps du labo.
- Un Windows français met des espaces insécables (avant des deux-points, dans
  quelques lignes de points) ; le labo met des espaces ordinaires, qui
  s'affichent pareil.
- Ce que le client DHCP de Windows ajoute à la RFC 2131 : quatre DHCPDISCOVER par
  essai, abandon environ 32 s après le dernier, un nouvel essai toutes les
  5 minutes ; le drapeau broadcast à partir du deuxième essai ; au retour du
  câble, la même adresse demandée de nouveau.
- « PING : échec de la transmission. Défaillance générale. »
- « TTL expiré lors du transit. » et « Impossible de joindre le port de destination. »
- L'en-tête français de `tracert` vers une adresse (« … avec un maximum de 30 sauts. »,
  avec un point) et « Itinéraire déterminé. »
- La ligne d'erreur de `tracert` : « 2  192.168.1.1  reports: Destination net
  unreachable. » et sa version française « rapports : ».
- Ce que `ping` et `tracert` affichent quand un routeur répond « administratively
  prohibited » (ICMP 3, code 13, une liste d'accès) n'est pas connu : le labo
  écrit sa propre ligne, qui nomme le routeur.
- « Control-C » puis « ^C » après Ctrl+C pendant un `ping` (même texte en français).
- « Node Type : Hybrid » : Microsoft documente « Broadcast » pour un PC sans
  serveur WINS, mais beaucoup de sorties réelles montrent « Hybrid ».
- L'index d'interface `0x2` de `arp -a` (il change d'un PC à l'autre) et la
  liste des groupes multicast statiques (elle dépend des services démarrés).
- Échap efface la ligne tapée ; Ctrl+C à l'invite affiche « ^C » et une
  nouvelle invite.
- Le formulaire « Configuration IP » propose le masque de la classe de
  l'adresse (255.0.0.0, 255.255.0.0 ou 255.255.255.0) quand le masque est vide,
  comme la boîte « Propriétés de Protocole Internet version 4 » semble le faire.
- Dans ce formulaire, « Obtenir une adresse IP automatiquement » prend aussi la
  passerelle et le serveur DNS du DHCP : la boîte de Windows permet de taper un
  serveur DNS à part (« Utiliser l’adresse de serveur DNS suivante »), pas le
  labo. Les mots des deux choix viennent de guides Windows en français (OVHcloud,
  Quad9).
- Un PC en DHCP n'enregistre que ce choix dans le projet : à l'ouverture, il
  redemande une adresse (DHCPDISCOVER) au lieu de redemander l'ancienne comme un
  Windows qui redémarre.

## Le nuage Internet

Ce qui vient du vrai Internet est réel : la sonde part de cet ordinateur avec
le TTL qui reste au paquet et sa taille de données, et ce qui revient (qui
répond, écho, TTL dépassé ou injoignable et son code, le temps mesuré par le
système) entre dans le labo tel quel. Le reste est un choix du labo, écrit ici :

- Le nuage a l'adresse 203.0.113.1/24 (TEST-NET-3, réservée aux exemples par la
  RFC 5737) tant que l'élève ne la change pas. Il se comporte comme un routeur
  IOS (TTL 255 pour ses propres paquets) sans proxy ARP, et retire 1 au TTL de
  ce qui revient. Quand le système ne donne pas le TTL d'une réponse (la
  commande `ping` pour une erreur), le labo part de 255.
- Il ne transporte que ce dont la réponse peut revenir : une source dans son
  réseau (une adresse privée doit être traduite par le NAT du routeur, comme
  chez un vrai fournisseur) et une destination publique. Seuls les échos ICMP
  et les sondes UDP de traceroute (ports 33434 à 33534) sortent ; le reste est
  jeté, avec une note du labo en simulation.
- Là où cet ordinateur n'envoie que des échos (Windows, macOS, Linux sans
  socket ping), une sonde UDP de traceroute part comme un écho avec le même
  TTL : les routeurs du chemin y répondent de même, et l'écho de la
  destination revient comme le « port injoignable » qui termine un traceroute.
- Une réponse attendue plus de 4 s est perdue (le délai de `ping` sous
  Windows) ; au plus 32 sondes sont en route en même temps.
- Avec la commande `ping` du système, le temps d'une erreur est celui que la
  commande a pris, faute de mieux.

## Ce qui n'est pas simulé

Le labo le dit quand l'élève le demande :

- IPv6 (les lignes IPv6 de `ipconfig` sont absentes), DNS et la résolution de
  noms (`ping PC2`, `ping google.com`).
- Par le nuage Internet : TCP (le web), DNS et tout UDP autre que les sondes de
  traceroute.
- L'adresse 169.254.x.x (APIPA) qu'un Windows se donne quand aucun serveur DHCP
  ne répond : `ipconfig` affiche une ligne du labo à la place.
- Le relais DHCP (`ip helper-address`) et les commandes d'un pool DHCP autres que
  `network`, `default-router`, `dns-server`, `domain-name` et `lease`.
- Spanning tree : une trame qui revient sur un switch y est arrêtée par le labo.
- VXLAN : seul le mode unicast statique (*ingress replication*) entre interfaces
  nve est simulé ; le multicast (`mcast-group`), BGP EVPN
  (`host-reachability protocol bgp`), `rewrite` autre que `pop 1 symmetric`,
  `encapsulation dot1q` de plusieurs VLAN, les interfaces BDI et
  `show nve peers detail` ne le sont pas.
- Telnet, SSH, TCP, routage dynamique (OSPF, EIGRP, RIP).
- NAT : seule la traduction des sources inside est simulée (`ip nat inside source
  list … pool|interface … [overload]` et `static` d'une adresse), pour ICMP et
  UDP ; `ip nat outside source`, `static tcp|udp` (des ports), `destination`,
  `show ip nat statistics`, `show ip nat translations verbose` et NVI (`ip nat
  enable`) ne le sont pas.
- Listes d'accès : seules les listes numérotées, standard (1 à 99, 1300 à 1999)
  et étendues (100 à 199, 2000 à 2699), existent, posées sur les interfaces du
  routeur par `ip access-group` ; les listes nommées (`ip access-list`), `log`,
  `dynamic`, `time-range`, `dscp`, `tos`, `precedence`, `fragments`, les bits
  TCP (`syn`, `ack`…), les messages ICMP absents de l'aide du labo et `no
  access-list 1 remark …` ne sont pas simulés. Le labo ne transporte pas de TCP :
  une entrée `tcp` (et `established`) ne trouve donc jamais de paquet. Le switch
  ne simule aucune liste d'accès.
- Sur IOS : CDP, LLDP, VTP, EtherChannel, port-security, HSRP, IPv6, `debug`,
  `interface range vlan …`, les commandes `show` de ces fonctions et les filtres de
  sortie autres que `include`, `exclude`, `begin` et `count` (`| section`,
  `| redirect`…).
  Ces commandes sont dans l'aide `?` avec le texte d'IOS ; tapées, le labo
  répond par exemple « Network LABS : « show version » existe sur un vrai
  routeur, mais ce labo ne la simule pas. » au lieu d'un faux « % Invalid
  input ». Là où le vrai appareil propose plus de choix que le labo n'en
  connaît, `?` le dit aussi.
- Sur le PC : `netstat`, `route`, `nslookup`, `netsh`, `pathping` et les
  commandes de fichiers (`dir`, `cd`…). Telnet, lui, n'est pas installé sur un
  Windows 10 ou 11 neuf : le vrai message « n'est pas reconnu » est affiché.
- Sur un `tracert` sans route, le texte exact de Windows n'est pas connu : le
  labo écrit sa propre ligne.
