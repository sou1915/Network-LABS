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
| OSPF, aide `?` : `router ?` et `router ospf ?` (« Process ID »), le mode `(config-router)#` (`network`, `area`, `router-id`, `passive-interface`, `auto-cost`, `default-information originate`, `log-adjacency-changes`, les commandes non simulées), `network ?` (« Network number », « OSPF wild card bits », « Set the OSPF area ID », « OSPF area ID as a decimal value »…), `area 1 ?`, `ip ospf ?` sur une interface, `show ip ospf ?` ; `interface-id ?` (« SNMP MIB ifIndex ») | [Cisco IOS-XE : modèle YANG d’OSPF](https://github.com/CiscoDevNet/BRKDEV-1368/blob/HEAD/demo/yang-models/Cisco-IOS-XE-ospf.yang), [pradeepgadde : OSPF](https://github.com/pradeepgadde/blog/blob/HEAD/_posts/2024-08-21-cisco-ospf-example.md), [ccna60d : OSPF](https://github.com/gnu4cn/ccna60d/blob/HEAD/src/d12-OSPF-Basics.md) |
| OSPF, messages : « %OSPF: Router process 1 is not running, please configure a router-id », « % OSPF: Reload or use "clear ip ospf process" command, for this to take effect » (le nouveau router-id attend `clear ip ospf process`), « Reset ALL OSPF processes? [no]: », « % OSPF: Reference bandwidth is changed. » et sa seconde ligne, « % OSPF will not operate on this interface until IP is configured on it. », « % OSPF: 0.0.0.0 is not a valid router-id » ; `ip ospf 1 area 0` qui crée `router ospf 1` | [ccna60d : OSPF](https://github.com/gnu4cn/ccna60d/blob/HEAD/src/d12-OSPF-Basics.md), [ccna60d : métriques](https://github.com/gnu4cn/ccna60d/blob/HEAD/src/d25/metrics_and_route_selection.md), [OpenNetOps : IOS 15.2(4)S6 réel](https://github.com/Doarte45/OpenNetOps/blob/HEAD/backend/tests/fixtures/ios-ospf-real.json), [CML : CCNA Prep OSPF](https://github.com/CiscoDevNet/cml-community/blob/HEAD/lab-topologies/ccna-prep/s1e5/CCNA_Prep_2024_S1E5_Conquering_OSPF.yaml) |
| `show ip ospf` (IOS 15) : toutes ses lignes, minuteurs SPF 5000, 10000 et 10000 ms, « Minimum LSA interval 5 secs », « Minimum LSA arrival 1000 msecs », sommes de contrôle, une area sans calcul (« never ago », « executed 0 times ») | [OpenNetOps : IOS 15.2(4)S6 réel](https://github.com/Doarte45/OpenNetOps/blob/HEAD/backend/tests/fixtures/ios-ospf-real.json), [R2 (IOS XE)](https://github.com/dylcruz/cbtn-advanced-net-automation/blob/HEAD/intent-based-scripting/golden-config/ospf_iosxe_R2_console.txt) |
| `show ip ospf interface` et `brief` : les lignes d'une interface broadcast, point-to-point ou loopback (« Loopback interface is treated as a stub Host »), « Attached via Network Statement » ou « Interface Enable », « No Hellos (Passive interface) », « oob-resync timeout » (le plus grand de 40 et du Dead), une interface éteinte, l'état WAITING, l'espace après « line protocol is up » et « Adjacent neighbor count is 1 » | [TD lab 3 : R1](https://github.com/PiotrRogulski/TD_lab3/blob/HEAD/R1.txt), [Muninn : interface IOS](https://github.com/ChartinoLabs/Muninn/blob/HEAD/tests/parsers/ios/show_ip_ospf_interface/003_bfd_enabled/input.txt), [pynet : interface passive](https://github.com/ktbyers/pynet/blob/HEAD/learnpy_ecourse/class7/OSPF_DATA/ospf_data.txt), [Lab 7 : dead 20](https://github.com/jakubLabendowicz/Study/blob/HEAD/Term%205/Sieci%20rozproszone/Laboratoria/Laboratorium%207/Lab7_log.txt), [AR-PracticaFinal : WAITING](https://github.com/Indi733/AR-PracticaFinal/blob/HEAD/memoria/salidas/orgB/extra/c3_rb3_interfaz_waiting.txt), [ccna60d : OSPF](https://github.com/gnu4cn/ccna60d/blob/HEAD/src/d12-OSPF-Basics.md) |
| `show ip ospf neighbor` et `detail` : colonnes, « FULL/DR », « FULL/  - » en point-to-point, « Options is 0x12 in Hello (E-bit, L-bit) », « 0x52 in DBD », « LLS Options is 0x1 (LR) », « 6 state changes », « Neighbor is up for » | [TD lab 3 : R1](https://github.com/PiotrRogulski/TD_lab3/blob/HEAD/R1.txt), [TD lab 3 : R2](https://github.com/PiotrRogulski/TD_lab3/blob/HEAD/R2.txt), [OpenNetOps : IOS 15.2(4)S6 réel](https://github.com/Doarte45/OpenNetOps/blob/HEAD/backend/tests/fixtures/ios-ospf-real.json) |
| `show ip ospf database` et le détail de chaque sorte de LSA (router, network, summary, summary ASB, externe) ; les sommes de contrôle (Fletcher) et les tailles, identiques à celles d'un vrai routeur ; une route par défaut `default-information originate` : LSA externe 0.0.0.0/0, E2, métrique 1, tag égal au numéro du processus | [topolograph : base réelle](https://github.com/Vadims06/topolograph/blob/HEAD/demo_LSDB.txt), [hosseinoliabak : route par défaut](https://github.com/hosseinoliabak/cisco/blob/HEAD/Routing/04_05_default_route.md), [hosseinoliabak : redistribution](https://github.com/hosseinoliabak/cisco/blob/HEAD/Routing/04_03_redistribution.md), [sahand1400 : types de LSA](https://github.com/sahand1400/Network-Labs/blob/HEAD/01-OSPF-Labs/Lab-06-OSPF-LSA-Types/README.md), [ariadne-notes : LSA de type 4](https://github.com/ariadne-notes/pushpopswap/blob/HEAD/src/ospf/ospfv2-type-4-lsa-asbr-summary.md), [RFC 2328](https://datatracker.ietf.org/doc/html/rfc2328), [RFC 905, annexe B](https://datatracker.ietf.org/doc/html/rfc905) |
| `show ip ospf border-routers` : en-tête, « i » et « I », « ABR », « ASBR », « ABR/ASBR » | [PakinChaiprom : multi-area](https://github.com/PakinChaiprom/cisco-routing-labs/blob/HEAD/ospf/outputs/06_multi_area.txt), [janardhan-dhakne : Router3](https://github.com/janardhan-dhakne/multi-area-ospf-enterprise-lab/blob/HEAD/Verification/Router3%20Verification.txt) |
| `show ip protocols` pour OSPF : « Routing for Networks », « Routing on Interfaces Configured Explicitly (Area 1) », « Passive Interface(s) », « Routing Information Sources », « Distance: (default is 110) » | [OpenNetOps : IOS 15.2(4)S6 réel](https://github.com/Doarte45/OpenNetOps/blob/HEAD/backend/tests/fixtures/ios-ospf-real.json), [CSR-2 (IOS XE)](https://github.com/rogerperkin/network-programmability/blob/HEAD/SCRIPTS/pyATS/ospf2/ospf_ios_CSR-2_console.txt) |
| `show ip route` : « O », « O IA », « O E1 », « O*E2  0.0.0.0/0 [110/1] via … », une entrée sans son masque sous « … is subnetted, 1 subnets » | [hosseinoliabak : route par défaut](https://github.com/hosseinoliabak/cisco/blob/HEAD/Routing/04_05_default_route.md), [FHNW : exercice 11](https://github.com/mnemocron/FHNW/blob/HEAD/dnet1/U11_Loesungen_Uebung11_.txt) |
| Journaux : « %OSPF-5-ADJCHG: Process 1, Nbr 2.2.2.2 on GigabitEthernet0/0 from LOADING to FULL, Loading Done », « from FULL to DOWN, Neighbor Down: Dead timer expired » (ou « Interface down or detached »), les autres états avec `log-adjacency-changes detail` ; « %OSPF-4-NORTRID », « %OSPF-4-DUP_RTRID_NBR », « %OSPF-4-ERRRCV … mismatch area ID » ; un Hello aux minuteurs différents ignoré sans message | [wnoguchi : OSPF](https://github.com/wnoguchi/docs.pg1x.io/blob/HEAD/src/tech/network/cisco/certification/ccnp/rs/v2.0/route/ospf.rst), [Lab 7 : dead 20](https://github.com/jakubLabendowicz/Study/blob/HEAD/Term%205/Sieci%20rozproszone/Laboratoria/Laboratorium%207/Lab7_log.txt), [TD lab 3 : R1](https://github.com/PiotrRogulski/TD_lab3/blob/HEAD/R1.txt), [ipspace : NORTRID](https://github.com/ipspace/blog/blob/HEAD/content/posts/2019/01/not-so-fast-ansible-cisco-ios-cant-keep.md), [ENARSI : dépannage OSPF](https://github.com/mariusavram123/cisco-notes/blob/HEAD/ENARSI/OSPFv2-Troubleshooting-ENARSI.md) |
| OSPF dans la `running-config` : sur IOS 15, ` ip ospf network`, `dead-interval`, `hello-interval`, `priority`, `cost`, `mtu-ignore` puis ` ip ospf 1 area 0`, après l'adresse et le NAT ; le bloc `router ospf 1` après les interfaces : `router-id`, `log-adjacency-changes detail`, `auto-cost`, `passive-interface`, `network` (adresse ramenée au réseau, masque changé en wildcard), `default-information originate` ; une area écrite comme elle a été tapée la première fois (0 ou 0.0.0.0) | [IOS 15.6](https://github.com/nickrusso42518/ospf_digrst2337/blob/HEAD/configs/R6.txt), [IOS 15.3](https://github.com/amrelhusseiny/drawio_network_plot/blob/HEAD/examples/cisco_gather_cdp_and_plot/device_configurations/Router_1), [OpenNetOps : IOS 15.2(4)S6 réel](https://github.com/Doarte45/OpenNetOps/blob/HEAD/backend/tests/fixtures/ios-ospf-real.json) |

| `ping` et `traceroute` vers un nom : une ligne vide, « Translating "SRV"...domain server (203.0.113.30) [OK] », une ligne vide, puis l'en-tête avec l'adresse ; un nom de `ip host` sans ligne « Translating » ; un nom introuvable : « % Unrecognized host or address, or protocol not running. » ; « Tracing the route to Ext (192.168.1.5) » | [Orealyz : NAT (GNS3)](https://github.com/Orealyz/network-b2/blob/HEAD/tp4/2_nat.md), [gopmur : GNS3](https://github.com/gopmur/network-gns3-project/blob/HEAD/README.md), [satwikambashta : Lab 7](https://github.com/satwikambashta/CNLab/blob/HEAD/Lab7/R1), [raptium : capture](https://github.com/raptium/coursework/blob/HEAD/IEG3821/N1/capture.txt), [ipspace : IOSv 15.6, ip host](https://github.com/ipspace/blog/blob/HEAD/content/posts/2025/09/ip-hosts-configuration.md), [ipspace : traceroute par nom](https://github.com/ipspace/blog/blob/HEAD/content/posts/2008/01/setup-dns-server-in-your-lab.html) |
| Un mot qui n'est pas une commande : IOS le prend pour un hôte (telnet) et le cherche : « Translating "int"...domain server (255.255.255.255) » puis « % Unknown command or computer name, or unable to find computer address » ; trouvé : « Trying R8.ie.cuhk.edu.hk (177.51.7.8)... », le domaine par défaut ajouté à un nom sans point ; l'échappement pendant la recherche : « % Name lookup aborted » | [josh3d2y : journal de session](https://github.com/josh3d2y/CiscoLabSetup/blob/HEAD/sessionlog.txt), [raptium : capture](https://github.com/raptium/coursework/blob/HEAD/IEG3821/N1/capture.txt), [Ricardo2048MB : PPP](https://github.com/Ricardo2048MB/redes3/blob/HEAD/Practica%20-%20PPP%20-%2015032024.txt) |
| `show hosts` (IOSv 15.6) : « Default domain is lab.local » (ou « is not set »), « Name/address lookup uses static mappings » (`no ip domain lookup`) ou « uses domain service » et « Name servers are 255.255.255.255 » (aucun serveur) ou la liste séparée par des virgules, les codes, les colonnes, « None  (perm, OK)  0   IP », les adresses suivantes sous la première, « (temp, OK) » pour un nom appris | [ipspace : IOSv 15.6](https://github.com/ipspace/blog/blob/HEAD/content/posts/2025/09/ip-hosts-configuration.md), [ipspace : not set](https://github.com/ipspace/blog/blob/HEAD/content/posts/2007/11/configure-dns-servers-through-ipcp.md), [Muninn : analyseur de show hosts](https://github.com/ChartinoLabs/Muninn/blob/HEAD/src/muninn/parsers/ios/show_hosts.py), [andelf : notes](https://github.com/andelf/notes/blob/HEAD/Cisco.leo) |
| Aides : `ip host` « Add an entry to the ip hostname table », après le nom « <0-65535> Default telnet port number », « A.B.C.D Host IP address », « additional Append addresses », « mx Configure a MX record », « ns Configure an NS record » ; `ip name-server ?` « A.B.C.D Domain server IP address (maximum of 6) » | [Jonas-Wolfxin : IOS CLI](https://github.com/Jonas-Wolfxin/Jonas-Wolfxin.github.io/blob/HEAD/docs/40.%E7%BD%91%E7%BB%9C%E8%BF%90%E7%BB%B4/05.CCNA/10.CCNA%E7%9F%A5%E8%AF%86%E7%AC%94%E8%AE%B0/08.Cisco%20IOS%20CLI.md), [ccna60d : serveur DNS](https://github.com/gnu4cn/ccna60d/blob/HEAD/src/d03/conf_dual_stack_dns_server.md) |
| Les noms dans la `running-config` : `no ip domain lookup`, `ip domain name …` (IOS 15 l'écrit ainsi, même tapé `ip domain-name`), les `ip host NOM ADRESSE…`, puis une ligne `ip name-server` par serveur, avant `ip cef` | [emfcamp : 7200, IOS 15.1](https://github.com/emfcamp/emfnoc/blob/HEAD/archives/2014/deviceconfigs/docklands.emf.camp), [sorah : 2921, IOS 15.0](https://github.com/sorah/rubykaigi2017-nw/blob/HEAD/netconf/rt.txt), [HootaNet : IOS 15.5](https://github.com/HootaNet/FHRP-STP-Sync/blob/HEAD/Devices-Config-Files/DNS-Server-config-file.txt), [NGMunia : IOS 15.7](https://github.com/NGMunia/Dual-ISP-failover-with-Policy-NAT/blob/HEAD/Backup_Configs/GATEWAY-ROUTER), [suhaibasaeed : IOS 15.5](https://github.com/suhaibasaeed/Ansible-for-Network-Automation/blob/HEAD/week9%20-%20NAPALM-Ansible/BUP/ios/cisco1.txt) |

### Pas encore vérifié

- Les messages `%LINK` et `%LINEPROTO` des interfaces VLAN (SVI).
- Les noms : chaque serveur est essayé 3 fois, 3 s chaque fois (`ip domain
  timeout` 3 et `ip domain retry` 2, de mémoire), soit 9 s quand personne ne
  répond ; une réponse « nom inconnu » (NXDOMAIN) arrête la recherche. Avec
  plusieurs serveurs, IOS les essaie l'un après l'autre et les écrit à la suite
  (« (8.8.8.8) (8.8.4.4) [OK] ») : déduit d'un journal où « (255.255.255.255) »
  revient sur la ligne suivante. La ligne vide avant « Translating » n'a été vue
  que pour un `ping` dont le nom est trouvé ; le labo la met aussi quand il ne
  l'est pas, et pour `traceroute`. Le nom de « Tracing the route to » est celui
  qui a été demandé (avec le domaine par défaut).
- `ip host` : au plus 8 adresses par ligne ; un nom vaut pour toutes les casses ;
  la `running-config` et `show hosts` gardent l'ordre de saisie. Les aides des
  valeurs `ip host ?` et `ip domain name ?` ne sont pas connues (vides dans le
  labo). `no ip name-server` sans adresse les retire toutes ; `no ip host NOM`
  suffit ; un septième serveur est refusé par une ligne du labo.
- Un nom appris par DNS est gardé le temps (TTL) de la réponse, puis disparaît de
  `show hosts` (au lieu d'y rester « EX ») ; son âge est compté en heures. Avec un
  TTL de 0, il ne sert qu'à la commande en cours (RFC 1035).
- Un nom qui ne tient pas dans une question DNS (lettres accentuées ou arabes, plus
  de 63 caractères entre deux points, deux points de suite) : le labo le dit, sur
  chaque système ; ce que les vrais affichent n'est pas connu.
- `show hosts` sur IOS XE (sa table est différente) : le labo le dit.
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
- OSPF : l'ordre des lignes de `show ip ospf border-routers` (le labo les trie par
  router ID) et son « SPF 4 » (le labo compte ses calculs) ; l'ordre des « Routing
  Information Sources » de même âge (par adresse) ; « (Inactive) » après
  « BACKBONE(0) » quand l'area 0 n'a aucun voisin FULL ; l'ordre des lignes « It is
  an area border router » et « autonomous system boundary router » quand le routeur
  est les deux ; « Start time » et « Time elapsed » après 24 heures.
- OSPF : `show ip ospf 2` d'un processus qui n'existe pas (rien) ; la ligne
  « %OSPF: Router process 1 is not running… » sur chaque commande `show ip ospf` ;
  `show ip protocols` d'un processus sans router-id (une ligne du labo) ; les
  en-têtes de `show ip ospf neighbor` et de `show ip ospf interface brief` absents
  quand il n'y a rien à lister ; un tableau de voisins par processus.
- OSPF : les lignes « Index 1/1, flood queue length 0 », « Next 0x0(0)/0x0(0) » et
  « Last flood scan … » de `show ip ospf interface`, « Index 1/1, retransmission
  queue length 0… » de `show ip ospf neighbor detail` et « Routing Bit Set on this
  LSA » du détail de la base ne sont pas affichées : leurs valeurs sont internes au
  routeur. L'ordre de « Delete flag… » et de « Adv Router is not-reachable » dans le
  détail d'un LSA.
- OSPF : « Interface ID » d'IOS XE pour une interface créée après Loopback0 (le labo
  suit l'ordre de création) ; sur IOS XE, la place de ` ip ospf mtu-ignore` et de
  ` ip ospf cost` (après ` ip ospf 1 area 0`).
- OSPF dans la `running-config` : ` ip ospf network broadcast` écrit quand il est
  tapé ; ` ip ospf priority` caché sur une interface point-to-point ; les blocs
  `router ospf` dans l'ordre de leur numéro et les lignes `network` dans l'ordre de
  leur adresse.
- OSPF : les aides « Brief summary of OSPF interface information » (`show ip ospf
  interface brief`), « detail of all neighbors » et celles de `clear ip ospf ?` ; la
  question « Reset OSPF process 1? [no]: » ; une même `network` dans une autre area
  (le labo refuse par sa ligne).
- OSPF : le moment exact des paquets, des LSA et des calculs SPF ; le labo suit les
  minuteurs par défaut (40 s d'attente sur un réseau broadcast, SPF après 5 s puis
  10 s sur IOS 15, après 50 ms puis 200 ms sur IOS XE).
- `traceroute` vers une adresse du routeur lui-même : le labo répond au premier
  saut (« 1 192.168.1.1 1 msec 1 msec 1 msec ») ; `ping` vers elle répond aussi.
- Un paquet au TTL épuisé reçoit « time exceeded » avant que le routeur cherche
  sa route (Linux cherche d'abord la route) ; sans route, le routeur répond
  « net unreachable » (code 0).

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
| `show ip ospf` d'IOS XE : « Supports Database Exchange Summary List Optimization (RFC 5243) », SPF 50, 200 et 5000 ms, les trois lignes « LSA throttle », « Minimum LSA arrival 100 msecs », « EXCHANGE/LOADING adjacency limit » ; `show ip ospf interface` : « Interface ID 7 » et l'adresse sur deux lignes, les trois lignes « Loop-Free FastReroute » et « TI-LFA » ; `show ip protocols` qui commence par « Routing Protocol is "application" » | [CSR-2 (IOS XE)](https://github.com/rogerperkin/network-programmability/blob/HEAD/SCRIPTS/pyATS/ospf2/ospf_ios_CSR-2_console.txt), [csr1000v-1 (IOS XE)](https://github.com/network-evolution/Python_for_Network_Engineers/blob/HEAD/18_PyATS/mock/output_folder/ospf_iosxe_csr1000v-1_console.txt), [R2 (IOS XE)](https://github.com/dylcruz/cbtn-advanced-net-automation/blob/HEAD/intent-based-scripting/golden-config/ospf_iosxe_R2_console.txt) |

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

| `ping` vers un nom en français : « Envoi d’une requête 'ping' sur www.thinkerview.com [188.114.96.7] avec 32 octets de données : » (« ping » en minuscules, « sur »), les statistiques pour l'adresse ; `tracert` : « Détermination de l’itinéraire vers www.ynov.com [172.67.74.226] » puis « avec un maximum de 30 sauts : » | [AxelPore : TP 1](https://github.com/AxelPore/R-seauB2/blob/HEAD/TP1B1.MD), [Nan0uche : TP 1](https://github.com/Nan0uche/b2-network/blob/HEAD/TP-1/tp1.md) |
| En anglais : « Pinging %1 [%2] with %3 bytes of data: », « Ping request could not find host %1. Please check the name and try again. », « Tracing route to %1 [%2] » puis « over a maximum of %3 hops: », « Unable to resolve target system name %1. » ; `ping` et `tracert` montrent le nom canonique (au bout des CNAME) | [Windows XP : ping, localmsg.mc](https://github.com/tongzx/nt5src/blob/HEAD/Source/XPSP1/NT/net/tcpip/commands/ping/localmsg.mc), [ping.c](https://github.com/tongzx/nt5src/blob/HEAD/Source/XPSP1/NT/net/tcpip/commands/ping/ping.c), [tracert, localmsg.mc](https://github.com/tongzx/nt5src/blob/HEAD/Source/XPSP1/NT/net/tcpip/commands/tracert/localmsg.mc), [tracert.c](https://github.com/tongzx/nt5src/blob/HEAD/Source/XPSP1/NT/net/tcpip/commands/tracert/tracert.c) |
| Le client DNS avec un serveur : la même question à 0, 1, 2, 4 et 8 s, abandon à 10 s | [Microsoft : DNS client resolution timeouts](https://github.com/MicrosoftDocs/SupportArticles-docs/blob/HEAD/support/windows-server/networking/dns-client-resolution-timeouts.md) |
| `nslookup` en français : « Serveur :   dns.google », « Address:  8.8.8.8 », une ligne vide, « Réponse ne faisant pas autorité : », « Nom :    … », « Addresses:  » puis les suivantes sous la première (IPv6 d'abord), « Address:  » pour une seule, « Aliases:  » pour un CNAME ; sans cette ligne pour une adresse (PTR) ; « Serveur :   UnKnown » ; « *** UnKnown ne parvient pas à trouver … : Non-existent domain » ; « DNS request timed out. » et « timeout was 2 seconds. » (en anglais), « *** Le délai de la requête sur UnKnown est dépassé. », « … : No response from server » | [AxelPore : TP 1](https://github.com/AxelPore/R-seauB2/blob/HEAD/TP1B1.MD), [LouLFBV : TP 1](https://github.com/LouLFBV/tp-reseaux/blob/HEAD/TP1/tp1.md), [Deyykoo : TP 1](https://github.com/Deyykoo/TP-RESEAU-B2/blob/HEAD/TP1/TP1.md), [MrTryNity : TP 1](https://github.com/MrTryNity/cours_de_reseau_n-1/blob/HEAD/TP1/README.md), [LucasVellinPatche : TP 1](https://github.com/LucasVellinPatche/Reseau/blob/HEAD/TpB1/TP1.md), [Solarfresh33 : TP 1](https://github.com/Solarfresh33/TP-Reseaux2324/blob/HEAD/TP1/README.md), [BTS La Salle Avignon](https://github.com/bts-lasalle-avignon-ressources/guide-reseaux/blob/HEAD/docs/interface-windows.md) |
| `nslookup` en anglais : « Server:  dns.google », « Non-authoritative answer: », « Name:    … », « *** UnKnown can't find …: Non-existent domain », « *** Request to UnKnown timed-out » ; un serveur muet : une attente pour son nom, puis 4 pour un nom (A et AAAA, deux fois chacune), 1 pour une adresse | [KhomZ : lab 1](https://github.com/KhomZ/BE-Computer-Overall-Notes/blob/HEAD/BE%20Computer/Semester/Sem-VII/Computer%20Networks%20%28CMP%20335%29/Laboratory-Tasks/Lab-Works/cn-lab1.txt), [freemansoft](https://github.com/freemansoft/vnet-p2s-vpn-bastion-azure/blob/HEAD/README.md), [Abdullah-Mian : lab 2](https://github.com/Abdullah-Mian/6th-Semester/blob/HEAD/DCCN%20%28LAB%29/LAB-2%20DCCN.txt) |

### Pas encore vérifié

- Les noms : la phrase française de `ping` et de `tracert` pour un nom
  introuvable (« La requête Ping n'a pas pu trouver l'hôte » n'est citée qu'en
  partie) : le labo dit ce qui se passe. Avec plusieurs serveurs DNS, Windows
  interroge aussi les suivants ; le labo n'interroge que le premier. Seul le type
  A est demandé pour `ping` et `tracert` (le PC n'a pas d'adresse IPv6). Un nom
  sans point prend le suffixe DNS du DHCP ; sans suffixe, `localhost` et le nom
  du PC, Windows répondrait par LLMNR, NetBIOS ou IPv6 : le labo le dit. Le cache
  garde une réponse le temps de son TTL ; `ipconfig /displaydns` et `/flushdns`
  ne sont pas simulés. Ctrl+C pendant la recherche affiche « ^C ».
- `nslookup` : le nom de type A puis AAAA, deux essais chacun ; une adresse, un
  essai ; un nom sans point, deux essais de type A puis « No response from
  server » (vu une fois) ; 2 s par essai. Un autre code d'erreur que « nom
  inconnu », une réponse sans adresse, aucun serveur DNS, un serveur donné par
  son nom, le mode interactif et les options : le labo le dit. Sous les
  adresses, Windows écrit une tabulation et deux espaces (vu dans des sorties
  redirigées vers un fichier) ; le labo met les 10 espaces que la console
  affiche.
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

## FortiOS 7.4.4 (pare-feu FortiGate-VM)

Les sources sont la documentation de Fortinet pour FortiOS 7.4.4
(*Administration Guide* et *CLI Reference*) ; quelques pages plus anciennes
sont citées quand la 7.4.4 ne montre pas la sortie.

### Vérifié

| Ce qui est affiché | Source |
| --- | --- |
| Premier login : `admin` sans mot de passe, puis « You are forced to change your password, please input a new password. », `New Password:`, `Confirm Password:`, « Welcome ! » | [Fortinet : Password change prompt on first login (6.2.1)](https://docs.fortinet.com/document/fortigate/6.2.0/new-features/440354/password-change-prompt-on-first-login-6-2-1), [Fortinet : Default administrator password](https://docs.fortinet.com/document/fortigate/7.4.4/administration-guide/99980/default-administrator-password) |
| Invites `FGT # `, `FGT (interface) # `, `FGT (port1) # ` ; `config`, `edit`, `set`, `unset`, `append`, `select`, `unselect`, `clear`, `next`, `end`, `abort`, `delete`, `purge`, `show`, `get` et leurs descriptions dans `?` ; `edit` d'une entrée nouvelle : « new entry 'LAN' added » ; abréviations (`g sy stat`) | [Fortinet : Using the CLI](https://docs.fortinet.com/document/fortigate/7.4.4/administration-guide/498634/using-the-cli), [Fortinet : Subcommands](https://docs.fortinet.com/document/fortigate/7.4.4/administration-guide/627485/subcommands), [Fortinet : Command syntax](https://docs.fortinet.com/document/fortigate/7.4.4/administration-guide/508024/command-syntax), [Fortinet 6.0 : Sub-commands](https://docs.fortinet.com/document/fortigate/6.0.0/handbook/753045/sub-commands) |
| Erreurs « Command parse error before 'test' », « value parse error before '300.1.1.1/24' », « Command fail. Return code -61 », codes -56 et -651 | [Fortinet : CLI error codes](https://docs.fortinet.com/document/fortigate/7.4.4/administration-guide/403690/cli-error-codes), [Fortinet : Default administrator password](https://docs.fortinet.com/document/fortigate/7.4.4/administration-guide/99980/default-administrator-password) |
| `show` : blocs `config … end`, `edit "port1"` puis `next`, quatre espaces par niveau, noms entre guillemets, seules les valeurs changées (`show full-configuration` : toutes) ; `| grep` et ses options | [Fortinet : Example CLI configuration](https://docs.fortinet.com/document/fortigate/7.4.4/administration-guide/848299/example-cli-configuration), [Fortinet : Interface settings](https://docs.fortinet.com/document/fortigate/7.4.4/administration-guide/574723/interface-settings), [Fortinet : CLI basics](https://docs.fortinet.com/document/fortigate/7.4.4/administration-guide/896276/cli-basics) |
| Champs et valeurs par défaut : `system interface` (`mode static`, `status up`, `role undefined`, `mtu 1500`, liste d'`allowaccess`), `router static` (`distance 10`, `priority 1`), `firewall policy` (`action deny`, `nat disable`, `logtraffic utm`), `firewall address`, `firewall service custom`, `system dns` (`timeout 5`, `retry 2`), `system global` (`admintimeout 5`) | [CLI Reference 7.4.4 : config system interface](https://docs.fortinet.com/document/fortigate/7.4.4/cli-reference/317104469/config-system-interface), [CLI Reference 7.4.4 : config router static](https://docs.fortinet.com/document/fortigate/7.4.4/cli-reference/200835411/config-router-static), [CLI Reference 7.4.4 : config firewall policy](https://docs.fortinet.com/document/fortigate/7.4.4/cli-reference/333889629/config-firewall-policy), [CLI Reference 7.4.4 : config firewall address](https://docs.fortinet.com/document/fortigate/7.4.4/cli-reference/306021697/config-firewall-address), [CLI Reference 7.4.4 : config firewall service custom](https://docs.fortinet.com/document/fortigate/7.4.4/cli-reference/198499981/config-firewall-service-custom), [CLI Reference 7.4.4 : config system dns](https://docs.fortinet.com/document/fortigate/7.4.4/cli-reference/190194324/config-system-dns), [CLI Reference 7.4.4 : config system global](https://docs.fortinet.com/document/fortigate/7.4.4/cli-reference/339914554/config-system-global) |
| Politiques : la première qui correspond, de haut en bas ; sans politique, le paquet est jeté (politique implicite 0) ; les réponses d'une session passent sans politique ; `set nat enable` prend l'adresse de l'interface de sortie | [Fortinet : Policies](https://docs.fortinet.com/document/fortigate/7.4.4/administration-guide/118003/policies), [Fortinet : Implicit rule](https://docs.fortinet.com/document/fortigate/7.4.4/administration-guide/216765/implicit-rule), [Fortinet : Source NAT](https://docs.fortinet.com/document/fortigate/7.4.4/administration-guide/188051/source-nat), [Fortinet : Dynamic SNAT](https://docs.fortinet.com/document/fortigate/7.4.4/administration-guide/29961/dynamic-snat) |
| Les chemins de `config` d'un vrai FortiGate (`config firewall vip`, `config router ospf`…) : le labo dit qu'ils ne sont pas simulés au lieu d'une erreur | [FortiOS 7.4.4 CLI Reference (sommaire)](https://docs.fortinet.com/document/fortigate/7.4.4/cli-reference/84566/fortios-cli-reference) |
| `get router info routing-table all` : la légende, « Routing table for VRF=0 », `S*      0.0.0.0/0 [10/0] via 203.0.113.1, port1`, `C       192.168.1.0/24 is directly connected, port2` | [Fortinet : Routing concepts](https://docs.fortinet.com/document/fortigate/7.4.4/administration-guide/139692/routing-concepts), [Fortinet : Verifying routing table contents in NAT mode](https://docs.fortinet.com/document/fortigate/7.4.4/administration-guide/221343/verifying-routing-table-contents-in-nat-mode) |
| `get system arp` : en-tête `Address           Age(min)   Hardware Addr      Interface` et ses lignes | [Fortinet : ARP table](https://docs.fortinet.com/document/fortigate/7.4.4/administration-guide/473534/arp-table) |
| `execute ping` : 5 échos de 56 octets, « PING x (x): 56 data bytes », `64 bytes from x: icmp_seq=0 ttl=255 time=0.3 ms`, statistiques ; `execute ping-options` ; `execute traceroute` : « traceroute to x (x), 32 hops max, 84 byte packets » | [Fortinet : Running ping and traceroute](https://docs.fortinet.com/document/fortigate/7.4.4/administration-guide/982816/running-ping-and-traceroute), [CLI Reference 6.0 : ping](https://docs.fortinet.com/document/fortigate/6.0.0/cli-reference/59946/ping) |
| `get system status` : ses lignes (Version, Serial-Number, Hostname, Operation Mode: NAT, Current virtual domain…) ; FortiOS 7.4.4 est le build 2662, et « Branch point » le montre | [CLI Reference 6.0 : system status](https://docs.fortinet.com/document/fortigate/6.0.0/cli-reference/869664/system-status), [FortiOS 7.4.4 Release Notes](https://docs.fortinet.com/document/fortigate/7.4.4/fortios-release-notes/760203/introduction-and-supported-models) |
| `diagnose sniffer packet <interface> '<filtre>' <verbose> <nombre> <a\|l>` ; en-tête `interfaces=[port1]` et `filters=[…]` ; temps relatif en secondes à six décimales | [Fortinet : Performing a sniffer trace or packet capture](https://docs.fortinet.com/document/fortigate/7.4.4/administration-guide/680228/performing-a-sniffer-trace-or-packet-capture) |
| `diagnose debug flow filter addr`, `trace start 10`, `diagnose debug enable` ; les messages `id=20085 trace_id=1 msg="…"` : « vd-root:0 received a packet(proto=1, 10.10.10.12:1->192.168.2.5:2048) from port1. type=8, code=0, id=1, seq=128. », « allocate a new session-… », « find a route: gw-… via port6 », « Check policy between port2 -> port1 », « find SNAT: IP-…, port-… », « Allowed by Policy-3: SNAT », « SNAT a->b:p », « Find an existing session, id-…, reply direction », « DNAT a:p->b:p », « Denied by forward policy check (policy 0) » | [Fortinet : Debugging the packet flow](https://docs.fortinet.com/document/fortigate/7.4.4/administration-guide/54688/debugging-the-packet-flow), [Fortinet : Local-in policy](https://docs.fortinet.com/document/fortigate/7.4.4/administration-guide/363127/local-in-policy), [Fortinet : Verifying the correct firewall policy is being used](https://docs.fortinet.com/document/fortigate/7.4.4/administration-guide/525166/verifying-the-correct-firewall-policy-is-being-used) |
| `diagnose sys session list` : « session info: proto=… », « orgin->sink: … », « hook=post dir=org act=snat … », `policy_id=` ; `diagnose sys session clear` | [Fortinet : Using a session table](https://docs.fortinet.com/document/fortigate/7.4.4/administration-guide/562859/using-a-session-table), [Fortinet : CGNAT, diagnose](https://docs.fortinet.com/document/fortigate/7.2.5/fortinet-carrier-grade-nat-field-reference-architecture-guide/762859/general-diagnose-commands) |
| Console : `?` et Tab, Ctrl+A/E, Ctrl+B/F (un mot), Ctrl+P/N, Ctrl+D, Ctrl+C (abandonne ; hors de `config`, ferme la connexion) ; à `--More--` : Entrée = une ligne, Q = arrêter, autre touche = une page | [Fortinet : CLI basics](https://docs.fortinet.com/document/fortigate/7.4.4/administration-guide/896276/cli-basics) |

### Pas encore vérifié

- 8 ports `port1` à `port8`, le nom d'hôte `FortiGate-VM64-KVM`, l'OUI QEMU des
  adresses MAC, le numéro de série `FGVMEV…` (tiré du nom) ; dans `get system
  status`, la date `240514 (GA.F)`, « Current HA mode: standalone », l'heure.
- Les services prédéfinis du labo (`ALL`, `ALL_TCP`, `ALL_UDP`, `ALL_ICMP`, `PING`,
  `DNS`, `HTTP`, `HTTPS`, `SSH`, `TRACEROUTE`) : un vrai FortiGate en a bien plus.
- « Attribute 'srcaddr' MUST be set. » avec le code -56 ; « entry not found in
  datasource » avec le code -3 ; le code -651 pour une valeur refusée ;
  « Login incorrect » ; le message quand on supprime un objet utilisé (le labo
  écrit sa propre ligne).
- `edit 0` qui prend le numéro libre suivant à `next`.
- La mise en page de `?` (le labo ne montre pas la description des tables) ;
  le `?` écrit à l'écran ; l'historique de 100 commandes.
- Les lignes du sniffer pour ICMP, UDP et ARP, et celles d'un FIN ou d'un RST en
  TCP (forme de tcpdump), « 6 packets
  received by filter » et « 0 packets dropped by kernel » à la fin.
- Le sous-ensemble des lignes de `diagnose sys session list` et « total session
  N » ; les durées de vie des sessions (ICMP 60 s, UDP 180 s, TCP établi 3600 s) ;
  les nombres de `proto_state` en TCP (1 établie, 2 SYN vu, 3 SYN-ACK vu, 4 un FIN,
  5 deux FIN, 6 RST) : lus dans le résumé d'un moteur de recherche, pas sur la page.
- Les ports que garde le SNAT : le labo garde celui du client quand il est libre,
  un vrai FortiGate en choisit souvent un autre.
- Debug flow : les champs `func=` et `line=` ne sont pas écrits ; « Allowed by
  Policy-1: » sans NAT ; un paquet au TTL épuisé jeté avant la politique ; 100
  paquets suivis quand `trace start` n'a pas de nombre.
- Un ping vers l'adresse d'une autre interface du FortiGate (arrivé par port2
  pour l'adresse de port1) : le labo ne répond pas.
- `execute traceroute` vers une adresse du FortiGate lui-même : le labo répond au
  premier saut (« 1  192.168.1.99  0.200 ms 0.200 ms 0.200 ms »).
- `execute traceroute` envoie des sondes UDP ; le ping du FortiGate attend 2 s
  une réponse ; le FortiGate garde les paquets pendant sa résolution ARP (trois
  essais, une seconde d'écart) et ne fait pas de proxy ARP.

## Ubuntu Server 24.04 (terminal bash)

La source principale est une capture : `tools/capture_linux.py`, lancé en root
sur un Ubuntu 24.04, monte le labo des tests (le serveur, un routeur, un hôte
lointain, un serveur DNS) dans des espaces de noms réseau et y tape 128
commandes ; les vrais programmes ont écrit ce que contient
`tests/fixtures/linux_ubuntu.json` (bash 5.2.21, iproute2 6.1.0, iputils
20240117, sudo 1.9.15p5, systemd et systemd-resolved 255.4, netplan 1.1.2,
command-not-found 23.04.0, en paquets de l'archive Ubuntu 24.04).
`tests/test_linux_fixtures.py` en rejoue 121 dans le labo et compare ligne pour
ligne, à part les temps mesurés et les adresses MAC. Les 7 autres sont rangées
dans deux listes, avec la raison : 4 où le routeur de la capture (un Linux)
répond autrement que le routeur IOS du labo, 3 que le labo ne simule pas (plus
d'une adresse par carte, les suggestions complètes de command-not-found).

### Vérifié

| Ce qui est affiché | Source |
| --- | --- |
| L'invite `ubuntu@SRV1:~$ `, `root@SRV1:~# ` après `sudo -i` (le `PS1` de `/etc/skel/.bashrc`) ; au login, « To run a command as administrator (user "root"), use "sudo <command>". » et « See "man sudo_root" for details. », jusqu'au premier `sudo` réussi | [capture](../tests/fixtures/linux_ubuntu.json), `/etc/skel/.bashrc` et `/etc/bash.bashrc` d'Ubuntu 24.04 |
| `sudo` : « [sudo] password for ubuntu: » (mot de passe caché), « Sorry, try again. », « sudo: 3 incorrect password attempts », Ctrl+C à la question : « sudo: a password is required » ; le mot de passe gardé 15 minutes par terminal, `sudo -k` ; « sudo: nosuchcmd: command not found » (et de même pour une commande de bash, comme `cd`, qui n'est pas un programme) | [capture](../tests/fixtures/linux_ubuntu.json), [sudoers(5), timestamp_timeout](https://manpages.ubuntu.com/manpages/noble/en/man5/sudoers.5.html) |
| `ip address`, `ip link`, `ip route`, `ip neigh` : leurs lignes (`proto kernel scope link src`, `proto static`, `proto dhcp src … metric 100`, `dynamic`, `valid_lft`, `REACHABLE`, `FAILED`), `ip route get`, `ip -br`, `ip -4` ; les abréviations dans l'ordre d'iproute2 (`ip a`, `ip link s`, `ip route g`) ; « Command "b" is unknown, try "ip address help". », « Option "-x" is unknown, try "ip -help". », « RTNETLINK answers: Operation not permitted » pour un utilisateur, les erreurs de `ip route add` et `ip address del` | [capture](../tests/fixtures/linux_ubuntu.json) ; l'ordre des options d'`ip` : 47 mots essayés sur le vrai binaire d'iproute2 6.1 |
| Ce que fait le noyau : la route du préfixe d'une adresse, les routes enlevées par `ip link set down` et par la suppression d'une adresse ; ce que fait systemd-networkd des réglages netplan (adresse, route par défaut, bail DHCP, câble débranché puis rebranché) | [capture](../tests/fixtures/linux_ubuntu.json) |
| `ping` : « PING x (x) 56(84) bytes of data. », « 64 bytes from x: icmp_seq=1 ttl=64 time=… ms », « From x icmp_seq=N Destination Host Unreachable », les statistiques (`+N errors`, `pipe N`), « ping: connect: Network is unreachable », un nom (« ping: foo: Name or service not known », « Temporary failure in name resolution ») ; la fin après le dernier écho ; Ctrl+C ; les options `-c -i -n -q -s -t -W` | [capture](../tests/fixtures/linux_ubuntu.json), [ping(8) d'Ubuntu 24.04](https://manpages.ubuntu.com/manpages/noble/en/man8/ping.8.html) |
| `tracepath` : « 1?: [LOCALHOST]  pmtu 1500 », le premier saut montré deux fois, `reached`, `!H`, `asymm N`, « Resume: pmtu P hops N back M », `send failed` sans route, `-n`, `-m` ; `no reply` et `!N` sont vus dans la capture mais pas rejoués (son routeur n'est pas un IOS) | [capture](../tests/fixtures/linux_ubuntu.json), [tracepath(8) d'Ubuntu 24.04](https://manpages.ubuntu.com/manpages/noble/en/man8/tracepath.8.html) |
| Les noms : systemd-resolved (le nom de chaque adresse qui répond, `???` quand il n'en a pas ; le nom de la machine pour ses propres adresses) | [capture](../tests/fixtures/linux_ubuntu.json) |
| Une commande inconnue : « foo: command not found » ; une commande d'un paquet absent : « Command 'ifconfig' not found, but can be installed with: » et le paquet ; une faute de frappe : command-not-found cherche les commandes à une lettre près (« did you mean: ») | [capture](../tests/fixtures/linux_ubuntu.json) |
| bash : les commandes de bash lui-même et les alias de `.bashrc` ; `history` (1000 lignes, `ignoredups:ignorespace` pour root et `ignoreboth` pour un utilisateur, écrit dans `~/.bash_history` à la fin du shell, 2000 lignes au plus) ; `hostname`, `hostname -I`, `whoami` | [capture](../tests/fixtures/linux_ubuntu.json) pour `hostname` et `whoami` ; le reste lu sur le système de la capture : `compgen -b` de bash 5.2, le `.bashrc` de root (base-files) et `/etc/skel/.bashrc` d'Ubuntu 24.04 |
| Les touches de readline : Ctrl+A/E, Ctrl+B/F, Ctrl+P/N, Ctrl+D (sur une ligne vide : fin de la session), Ctrl+K, Ctrl+U, Ctrl+W, Ctrl+L ; Ctrl+C : `^C` et une nouvelle invite | [bash(1), Readline Command Names](https://manpages.ubuntu.com/manpages/noble/en/man1/bash.1.html) |
| Les commandes d'un Ubuntu Server neuf (`ls`, `ssh`, `curl`, `tcpdump`…) : le labo dit qu'il ne les simule pas ; `traceroute`, `ifconfig`, `netstat`, `route`, `arp` ne sont pas installées | [Manifeste de l'image cloud Ubuntu 24.04](https://cloud-images.ubuntu.com/releases/noble/release/), [capture](../tests/fixtures/linux_ubuntu.json) |

### Pas encore vérifié

- La capture a tourné dans un conteneur : les programmes sont ceux d'Ubuntu
  24.04, mais le noyau (6.18) n'est pas celui d'Ubuntu 24.04 (6.8), et snapd
  n'y était pas. Un vrai serveur ajoute des paquets snap aux suggestions de
  command-not-found, et sa base connaît bien plus de commandes que le labo :
  il les propose, le labo le dit par sa ligne.
- La carte : une carte virtio de KVM nommée `enp1s0`, une adresse MAC à l'OUI
  de QEMU (52:54:00), la file `fq_codel` ; ni ligne IPv6 ni `altname`.
- `ip neigh` : l'ordre des voisins (par adresse) ; un voisin reste REACHABLE
  30 s (le noyau tire entre 15 et 45 s) ; les états DELAY et PROBE ne sont pas
  simulés.
- La limite du nombre de messages ICMP que le noyau envoie n'est pas simulée.
- Les temps de `ping` et de `tracepath` sont ceux du labo ; les délais de
  systemd-resolved quand le serveur DNS ne répond pas ne sont pas vérifiés.
- Après un mauvais mot de passe, `sudo` attend environ 2 s (PAM) : le labo
  répond tout de suite.
- Le client DHCP du serveur suit les délais de celui du PC Windows du labo,
  pas ceux de systemd-networkd.
- Tab (la complétion) ne fait rien.
- `exit` d'un shell de login écrit `logout` (bash le fait en mode interactif ;
  la capture, sans terminal, ne le montre pas).
- Un voisin passe de REACHABLE à STALE (le nom de l'état vient du noyau ; la
  capture ne le montre pas).
- Après le dernier `exit` (ou Ctrl+D), le terminal se ferme : un vrai serveur
  montrerait de nouveau `login:` ; le bouton de la fenêtre rouvre une session.
- Les champs de l'onglet « Réglages » sont ceux du labo, pas un vrai fichier
  netplan ; un projet rouvert démarre de ces réglages et perd ce qu'`ip` a changé.
- Le mot de passe est gardé sous son empreinte SHA-256 dans le projet (un vrai
  `/etc/shadow` utilise yescrypt) ; l'élève ne le voit pas.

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
  chez un vrai fournisseur) et une destination publique. Les échos ICMP, les
  sondes UDP de traceroute (ports 33434 à 33534) et les autres datagrammes UDP
  (une question DNS à 8.8.8.8…) sortent ; le reste (TCP) est jeté, avec une
  note du labo en simulation.
- Un datagramme UDP part d'un vrai socket de cet ordinateur, un par flux
  (adresses et ports du labo, destination), fermé après 30 s sans trafic, comme
  le NAT d'une box ; au plus 64 flux à la fois. Ce qui revient entre dans le
  labo avec le temps mesuré et, sous Linux, le TTL reçu (sinon 255) moins 1 ; un
  « port injoignable » revient comme le message ICMP du même nom. Les tests
  l'envoient à un serveur DNS de la machine (`tests/test_internet_dns.py`) et,
  chaque nuit, au vrai 8.8.8.8 (`tests/test_real_dns.py`).
- Là où cet ordinateur n'envoie que des échos (Windows, macOS, Linux sans
  socket ping), une sonde UDP de traceroute part comme un écho avec le même
  TTL : les routeurs du chemin y répondent de même, et l'écho de la
  destination revient comme le « port injoignable » qui termine un traceroute.
- Une réponse attendue plus de 4 s est perdue (le délai de `ping` sous
  Windows) ; au plus 32 sondes sont en route en même temps.
- Avec la commande `ping` du système, le temps d'une erreur est celui que la
  commande a pris, faute de mieux.

## Les octets des trames

Chaque trame s'écrit en octets (`netlabs/net/wire.py`) : pour une capture
`.pcap`, et demain pour de vraies machines virtuelles. Une trame venue de
l'extérieur se lit sans perdre un bit : ce que le labo ne lit pas reste en
octets bruts, transportés tels quels.

### Vérifié

| Ce qui est écrit | Source |
| --- | --- |
| TCP : ports, numéros, drapeaux, fenêtre, options (MSS, échelle de fenêtre, SACK permis, horodatage) et somme de contrôle avec le pseudo-en-tête ; un segment dont la somme est fausse reste en octets bruts | [RFC 9293, section 3](https://www.rfc-editor.org/rfc/rfc9293), [RFC 7323](https://www.rfc-editor.org/rfc/rfc7323), [RFC 2018](https://www.rfc-editor.org/rfc/rfc2018) ; le vrai noyau Linux échange 50 Ko dans chaque sens avec le labo (`tests/test_wire_tcp_linux.py`) |
| Ethernet II et l'étiquette 802.1Q, ARP, IPv4, ICMP, UDP, OSPFv2, DHCP et VXLAN : chaque champ à sa place, les longueurs, les sommes de contrôle (RFC 1071 ; Fletcher pour les LSA), une trame complétée par des zéros jusqu'à 60 octets | [RFC 894](https://www.rfc-editor.org/rfc/rfc894), [RFC 826](https://www.rfc-editor.org/rfc/rfc826), [RFC 791](https://www.rfc-editor.org/rfc/rfc791), [RFC 792](https://www.rfc-editor.org/rfc/rfc792), [RFC 768](https://www.rfc-editor.org/rfc/rfc768), [RFC 2328, annexe A](https://www.rfc-editor.org/rfc/rfc2328), [RFC 2131](https://www.rfc-editor.org/rfc/rfc2131), [RFC 7348](https://www.rfc-editor.org/rfc/rfc7348) ; le vrai noyau Linux répond à l'ARP, à l'écho et à l'UDP du labo (`tests/test_wire_linux.py`) ; des captures de machines Alpine et FRRouting relues bit pour bit (`tests/captures/real.pcap`) |
| Un Hello OSPF d'IOS : précédence 6 (0xC0), TTL 1, options 0x12, bloc LLS (somme 0xFFF6, options 0x1 LR) ; refait à partir de ses champs, il a les mêmes sommes de contrôle qu'un vrai (IP 0xC9C4, OSPF 0xB78F) | [Capture d'un vrai routeur IOS (Wireshark)](https://github.com/PeterLW/ECE461-Internetworking/blob/HEAD/lab3/exec_6/exec6_pc3_wireshark), [RFC 5613](https://www.rfc-editor.org/rfc/rfc5613) |
| Les données d'un écho de `ping` sous Windows : « abcdefghijklmnopqrstuvwabcdefghi », répété ; la réponse renvoie les données reçues | [lole-s : Wireshark et ping](https://github.com/lole-s/testing_2026/blob/HEAD/Eje_2_Redes_de_Datos/2-6_Instalacion_y_uso_inicial_Wireshark.md), [metaping](https://github.com/usiqwerty/metaping/blob/HEAD/metaping/ping.py), [RFC 792](https://www.rfc-editor.org/rfc/rfc792) |
| Les données d'un écho de `ping` IOS : le motif 0xABCD, et pas de bit DF | [ccna60d : ping étendu, « Data pattern [0xABCD]: », « Set DF bit in IP header? [no]: »](https://github.com/gnu4cn/ccna60d/blob/HEAD/src/d13/ping_traceroute.md) |
| DNS : en-tête, questions, enregistrements, noms compressés par des pointeurs ; un message que le labo réécrirait autrement garde ses propres octets | [RFC 1035, section 4](https://www.rfc-editor.org/rfc/rfc1035) ; de vraies réponses de 8.8.8.8 et les questions d'Alpine de `tests/captures/real.pcap` relues bit pour bit |
| VXLAN sans somme de contrôle UDP | [RFC 7348, section 5](https://www.rfc-editor.org/rfc/rfc7348) |

### Pas encore vérifié

- Les octets que le labo ne connaît pas sont des zéros : les données d'une sonde
  UDP de `traceroute` IOS, d'un écho de `tracert` (64 octets), du `ping` que fait
  le serveur DHCP d'IOS avant de prêter une adresse.
- Le bit DF n'est mis que sur le TCP de Windows, de Linux et du FortiGate (OSPF,
  DHCP, erreurs ICMP et TCP d'IOS partent sans lui).
- L'ordre des options DHCP des messages du labo : 53, 61, 50, 54, 51, 1, 3, 6, 15
  puis 12 ; leur longueur complétée à 300 octets (RFC 1542).

## TCP

Chaque équipement a son TCP (`netlabs/devices/tcp*.py`) : poignée de main, données
remises dans l'ordre, segments perdus renvoyés, fermeture des deux côtés, RST. Ce qui
change d'un système à l'autre est dans `netlabs/devices/tcp_profiles.py`. Aucune
commande n'ouvre encore de connexion : Telnet sera la première.

### Vérifié

| Ce qui est simulé | Source |
| --- | --- |
| Les états, les numéros de séquence (et leur retour à zéro), les acquittements, les réponses RST, TIME-WAIT | [RFC 9293](https://www.rfc-editor.org/rfc/rfc9293) ; face au vrai noyau Linux : serveur, client, port fermé, coupure (`tests/test_wire_tcp_linux.py`) |
| Le délai avant de renvoyer (calculé sur le temps des réponses, doublé à chaque essai), trois acquittements identiques qui font renvoyer tout de suite, dix segments au départ | [RFC 6298](https://www.rfc-editor.org/rfc/rfc6298), [RFC 5681](https://www.rfc-editor.org/rfc/rfc5681), [RFC 6928](https://www.rfc-editor.org/rfc/rfc6928) |
| Linux : le SYN (fenêtre 64240, MSS 1460, SACK permis, horodatage, échelle 7, bit DF), le SYN-ACK (fenêtre 65160), le RST d'un port fermé ; sans réponse, un SYN après 1, 2, 3, 4, 5, 7, 11, 19, 35 et 67 s, et l'abandon après 131 s d'attente (134 s mesurées) ; une erreur ICMP « injoignable » met fin à la demande aussitôt ; ports 32768 à 60999 | Mesuré sur un vrai noyau 6.18 entre deux espaces de noms réseau (`tcp_rmem` par défaut) ; Ubuntu 24.04 a un noyau 6.8, avec les mêmes réglages `net.ipv4.tcp_*` |
| FortiGate : un segment qui n'est ni d'une session ni un SYN est jeté (`tcp-session-without-syn` désactivé), « no session matched » dans debug flow | [Fortinet : TCP sessions without SYN](https://docs.fortinet.com/document/fortigate/8.0.1/administration-guide/490564/tcp-sessions-without-syn) |
| FortiGate : une session garde 10 s un SYN sans réponse, 120 s après un FIN, 1 s après les deux, 5 s après un RST | [CLI Reference 7.0 : config system global](https://docs.fortinet.com/document/fortigate/7.0.0/cli-reference/1620/config-system-global) (`tcp-halfopen-timer`, `tcp-halfclose-timer`, `tcp-timewait-timer`, `tcp-rst-timer`) |
| Les lignes TCP du sniffer : « 192.168.0.2.3625 -> 192.168.0.1.80: syn 2057246590 », « syn 3291168205 ack 2057246591 », « ack 3291168206 », « psh 2057246591 ack 3291168206 » | [Fortinet : diagnose sniffer (FortiManager 6.4)](https://docs.fortinet.com/document/fortimanager/6.4.8/cli-reference/742130) |

### Pas encore vérifié

Pour les valeurs suivies d'un lien, la page n'a pas pu être ouverte : elles viennent
du résumé qu'un moteur de recherche en donne.

- IOS : SYN avec une fenêtre de 4128 et l'option MSS seule, 536 vers une adresse
  derrière un autre routeur et 1460 sur son réseau
  ([Cisco](https://www.cisco.com/c/en/us/support/docs/ip/transmission-control-protocol-tcp/222338-troubleshoot-tcp-slowness-issues-due-to.html),
  [forum Cisco](https://community.cisco.com/t5/routing/why-do-cisco-ios-devices-set-the-mss-to-536-for-remote-networks/m-p/5132175)) ;
  abandon après 30 s (`ip tcp synwait-time`,
  [Cisco](https://www.cisco.com/en/US/docs/ios-xml/ios/ipapp/configuration/15-0m/Configuring_TCP.html)).
  Les SYN renvoyés après 2, 4 et 8 s, les ports 11000 et plus : sans source.
- NAT d'IOS : une traduction TCP reste 24 h, 60 s après un FIN ou un RST
  ([O'Reilly, *Cisco IOS in a Nutshell*](https://www.oreilly.com/library/view/cisco-ios-in/0596008694/re382.html)),
  60 s après un SYN seul.
- Windows : SYN avec une fenêtre de 64240, MSS 1460, échelle 8, SACK permis
  ([Microsoft](https://techcommunity.microsoft.com/t5/core-infrastructure-and-security/introduction-to-network-trace-analysis-03-tcp-performance/ba-p/3737115)) ;
  deux SYN de plus, après 3 et 9 s, abandon à 21 s
  ([Catchpoint](https://docs.catchpoint.com/docs/tcp-connection-retransmissions) ;
  des Windows récents attendraient 1 s et essaieraient quatre fois) ; deux SYN de
  plus après un RST, 2 s en tout
  ([Daniel Stenberg](https://daniel.haxx.se/blog/2024/08/14/slow-tcp-connect-on-windows/)),
  répartis ici en 0,5 et 1,5 s sans source. Une erreur ICMP n'arrête pas la demande.
- Windows répond RST sur un port fermé, comme quand son pare-feu est désactivé ; avec
  le pare-feu, un vrai Windows ne répond rien. De même, il répond ici au ping.
- FortiGate : son propre SYN et ses délais sont ceux d'un Linux ; un port que
  `allowaccess` n'ouvre pas est jeté sans réponse.
- La fenêtre offerte ne change pas pendant la connexion (les vrais systèmes
  l'agrandissent) ; chaque segment de données est acquitté tout de suite, sans
  attendre (*delayed ACK*) ni regrouper les petits envois (Nagle) ; les blocs SACK ne
  sont ni envoyés ni lus ; TIME-WAIT dure 60 s (120 s sous Windows) ; le nombre
  d'essais avant d'abandonner des données (15, et 5 sous Windows).
- Un routeur ou un switch IOS ne répond pas sur le port 23 : le vrai y offre Telnet,
  le labo dit qu'il ne le simule pas encore. De même pour HTTP, HTTPS, SSH et Telnet
  du FortiGate quand `allowaccess` les permet.

## Ce qui n'est pas simulé

Le labo le dit quand l'élève le demande :

- IPv6 (les lignes IPv6 de `ipconfig` sont absentes ; `nslookup` montre les
  adresses IPv6 que le serveur donne, mais le PC ne les utilise pas).
- Un serveur DNS dans le labo (`ip dns server` d'IOS, un PC serveur) ; LLMNR et
  NetBIOS (`ping PC2` sans suffixe DNS) ; le nom de chaque saut (PTR) dans
  `tracert` et `traceroute` : ils affichent les adresses.
- Par le nuage Internet : TCP (le web).
- Telnet, SSH, HTTP : les équipements ont un TCP, mais pas encore de service ni de
  commande qui s'en serve.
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
- Le routage dynamique autre qu'OSPF (EIGRP, RIP, BGP).
- Dans une trame venue de l'extérieur, IPv6, IS-IS, LLDP et les autres
  protocoles que le labo ne lit pas : un switch les transmet et un routeur
  route les paquets IPv4 tels quels, mais le NAT n'en traduit que l'adresse. Un
  fragment IP passe sans être
  réassemblé ; un paquet OSPF authentifié est ignoré.
- OSPF : seul OSPFv2 est simulé, sur les réseaux broadcast et point-to-point, avec
  des areas normales. Les areas stub et NSSA, les liens virtuels, l'authentification,
  le résumé de routes (`area … range`, `summary-address`), `redistribute`,
  `distribute-list`, `max-metric`, `ip ospf network non-broadcast` et
  `point-to-multipoint`, les autres minuteurs (`timers`, `retransmit-interval`,
  `transmit-delay`), OSPFv3 et les commandes `show ip ospf` autres que `border-routers`,
  `database`, `interface` et `neighbor` ne le sont pas : le labo le dit.
- NAT : seule la traduction des sources inside est simulée (`ip nat inside source
  list … pool|interface … [overload]` et `static` d'une adresse), pour ICMP,
  UDP et TCP ; `ip nat outside source`, `static tcp|udp` (des ports), `destination`,
  `show ip nat statistics`, `show ip nat translations verbose` et NVI (`ip nat
  enable`) ne le sont pas.
- Listes d'accès : seules les listes numérotées, standard (1 à 99, 1300 à 1999)
  et étendues (100 à 199, 2000 à 2699), existent, posées sur les interfaces du
  routeur par `ip access-group` ; les listes nommées (`ip access-list`), `log`,
  `dynamic`, `time-range`, `dscp`, `tos`, `precedence`, `fragments`, les bits
  TCP (`syn`, `ack`…), les messages ICMP absents de l'aide du labo et `no
  access-list 1 remark …` ne sont pas simulés. Le switch ne simule aucune liste
  d'accès.
- Sur IOS : CDP, LLDP, VTP, EtherChannel, port-security, HSRP, IPv6, `debug`,
  `interface range vlan …`, les commandes `show` de ces fonctions et les filtres de
  sortie autres que `include`, `exclude`, `begin` et `count` (`| section`,
  `| redirect`…).
  Ces commandes sont dans l'aide `?` avec le texte d'IOS ; tapées, le labo
  répond par exemple « Network LABS : « show version » existe sur un vrai
  routeur, mais ce labo ne la simule pas. » au lieu d'un faux « % Invalid
  input ». Là où le vrai appareil propose plus de choix que le labo n'en
  connaît, `?` le dit aussi.
- Sur le FortiGate : seuls `config system interface|global|dns`, `config router
  static`, `config firewall address|addrgrp|service custom|service group|policy`,
  `get system status|arp`, `get router info routing-table all`, `execute
  ping|ping-options|traceroute`, `diagnose sniffer packet`, `diagnose debug flow`
  et `diagnose sys session list|clear` sont simulés. Les VIP (DNAT), les pools
  d'adresses, les profils de sécurité (antivirus, IPS, filtrage web), les
  VDOM, le VPN, SD-WAN, HA, le DHCP, le routage dynamique, `move`, `clone`,
  `rename`, les horaires autres que `always`, et l'administration par HTTPS ou SSH
  (`allowaccess` ouvre leurs ports, sans service derrière) ne le sont pas : le labo
  le dit.
- Sur le PC : `netstat`, `route`, `netsh`, `pathping` et les
  commandes de fichiers (`dir`, `cd`…). Telnet, lui, n'est pas installé sur un
  Windows 10 ou 11 neuf : le vrai message « n'est pas reconnu » est affiché.
- Sur un `tracert` sans route, le texte exact de Windows n'est pas connu : le
  labo écrit sa propre ligne.
- Sur le serveur Ubuntu : la syntaxe du shell (tubes, redirections, variables,
  motifs, `;`, chemins comme `/usr/bin/ip`), les commandes autres que `ip`
  (address, link, route, neigh), `ping`, `tracepath`, `hostname`, `whoami`,
  `sudo`, `history`, `clear`, `exit` et `logout` ; plus d'une adresse IPv4 par
  carte ; IPv6 ; LLMNR (un nom sans domaine) et le nom de la machine
  elle-même (`ping SRV1`) ; les options de `ping` autres que
  `-c -i -n -q -s -t -W`, de `tracepath` autres que `-n -m`, de `sudo` autres
  que `-i` et `-k`. Le labo le dit par sa ligne ; une commande qu'Ubuntu
  n'a pas reste « command not found ».
