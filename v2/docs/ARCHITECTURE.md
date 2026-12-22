# Network LABS 2 : architecture

Ce document dit comment la v2 est construite et pourquoi. Il commence par les
erreurs de la v1, parce que chaque règle de la v2 répond à l'une d'elles.

## Ce que la v1 nous a appris

Mesures faites sur la v1 (décembre 2026) : environ 100 000 lignes de Python,
des pages JavaScript de 150 à 170 Ko, 1 689 tests.

| Erreur de la v1 | Ce qu'elle a coûté | Règle de la v2 |
| --- | --- | --- |
| Deux moteurs (l'ancien simulateur et les micro-VM), plus un modèle qui recalculait le réseau quand le labo était arrêté | Deux vérités à garder identiques ; beaucoup de bugs venaient de leurs écarts | **Un seul moteur.** Le ping, le traceroute, les tables ARP et MAC et le mode simulation viennent tous des mêmes trames. |
| La même règle vérifiée à plusieurs endroits (formulaire, IOS, VRP, fichier JSON) | Des adresses impossibles acceptées d'un côté et refusées de l'autre | **Une seule vérification**, dans le modèle de l'équipement. La CLI, l'interface graphique et le chargement de fichier passent par elle. |
| Messages mélangés (anglais, français, mots inventés) | L'élève ne sait pas ce qui vient de l'appareil et ce qui vient du labo | **L'appareil parle comme le vrai** (mots exacts, sources dans [FIDELITY.md](FIDELITY.md)). **Le labo parle français**, et ses textes sont rangés : `netlabs/ui/text.py` pour les fenêtres, le `text.py` de chaque système pour ce que la CLI dit au nom du labo. |
| Une CLI écrite à la main pour chaque marque | Abréviations, `?` et erreurs différents d'une marque à l'autre | **Un seul moteur de CLI** (abréviations, `?`, Tab, `^`, modes). Chaque marque donne son arbre de commandes, écrit comme l'aide `?` de l'appareil ; FortiOS, fait de tables et de champs, donne son schéma (`vendors/fortios/schema.py`). |
| Fichiers énormes, lignes compactes | Code difficile à lire et à changer | **400 lignes par fichier au plus, 100 caractères par ligne, une instruction par ligne.** `tools/check_style.py` le vérifie en CI. |
| Le vrai labo demandait Linux + KVM | Impossible sous Windows ou macOS | **Python et Tk seulement**, sans dépendance. La CI teste Windows, macOS et Linux. |
| Plus de 40 documents | On ne savait plus lequel était à jour | **Trois documents** : le README, celui-ci et FIDELITY.md. |

## Les couches

```
ui        fenêtre Tk : schéma, palette, câbles, fenêtres d'équipement, simulation
  |
project   le fichier .netlab : un labo et le système de chaque équipement
  |
vendors   ce que l'élève tape : CLI Cisco IOS, CLI FortiOS, invite de commandes Windows,
          terminal bash d'Ubuntu
  |
cli       moteur de CLI commun : arbre de commandes, abréviations, ?, erreurs
  |
lab       un laboratoire : équipements, câbles, horloge, enregistrement
  |
devices   switch, routeur, pare-feu, PC, serveur Linux, nuage Internet : la logique de
          chaque équipement
  |
world     le vrai Internet : de vraies sondes (ping, traceroute) et de vrais datagrammes UDP
  |
engine    horloge à événements, ports, câbles
  |
net       adresses MAC et IPv4, trames et paquets, leurs vrais octets et les captures
```

Une couche n'importe que les couches du dessous. `net`, `engine`, `world` et
`devices` ne connaissent ni Tk ni les marques : on peut les tester sans écran.
Chaque module s'importe seul, quel que soit l'ordre (`tests/test_imports.py`) :
un cycle d'imports ne casse que l'import qui y entre du mauvais côté.

## Le moteur

- Une horloge à événements discrets, en microsecondes entières : le même
  laboratoire donne toujours le même résultat, sauf ce qui passe par le vrai
  Internet.
- Chaque trame traverse les câbles. Chaque équipement applique la vraie logique :
  apprentissage des adresses MAC, VLAN 802.1Q, négociation DTP, ARP, table de
  routage (préfixe le plus long, distance administrative), TTL, ICMP.
- Les trames sont des objets. `net/wire.py` les écrit en vrais octets (longueurs
  et sommes de contrôle calculées) et relit une vraie trame sans perdre un bit :
  ce qu'aucun objet ne décrit reste en octets bruts (`Raw`), qu'un switch
  transmet et qu'un routeur route tels quels. `net/pcap.py` en fait des captures.
- Les comportements réels sortent du moteur au lieu d'être écrits à la main :
  le premier écho perdu d'un ping IOS (`.!!!!`) vient de la résolution ARP, et
  le `U.U.U` vient de la limite d'un ICMP « unreachable » toutes les 500 ms.
- DHCP : le PC (client) et le routeur IOS (serveur) échangent de vrais messages
  (DISCOVER, OFFER, REQUEST, ACK, RELEASE) avec les délais de la RFC 2131 :
  nouveaux essais, bail, T1 et T2. `ipconfig /renew` attend la fin de cet
  échange, que la simulation montre trame par trame.
- TCP : `devices/tcp.py` (les ports en écoute, les connexions, les RST) se branche sur
  la pile IPv4 de chaque équipement ; `tcp_connection.py` est une connexion et
  `tcp_sender.py` ce qu'elle envoie et renvoie. Un service appelle `tcp.listen(port,
  accept)`, un client `tcp.connect(adresse, port, on_open=…, on_data=…, on_close=…)`.
  Ce qui change d'un système à l'autre (SYN, délais, nombre d'essais) est dans
  `tcp_profiles.py`. Les tests perdent chaque segment à son tour, et font parler le
  labo avec le vrai noyau Linux.
- NAT (IOS) : un paquet qui va d'une interface inside vers une outside voit sa
  source traduite après le routage ; un paquet reçu sur une outside voit sa
  destination traduite avant le routage. Une erreur ICMP est traduite avec le
  paquet qu'elle cite : c'est ce qui fait marcher `tracert` derrière un NAT. Le
  routeur répond à l'ARP pour ses adresses globales, comme le vrai.
- VXLAN (routeur CSR1000V, IOS XE) : une service instance (`devices/bridging.py`)
  prend les trames d'un port (sans étiquette, ou d'un VLAN dont elle peut ôter
  l'étiquette) ; son bridge-domain apprend les adresses MAC (300 secondes) et
  inonde ce qu'il ne connaît pas vers ses autres service instances et, une copie
  par VTEP (*ingress replication*), vers les VTEP de son VNI. L'interface nve
  (`devices/vxlan.py`) met la trame dans un datagramme UDP vers le port 4789,
  depuis l'adresse de sa loopback ; le paquet est routé comme les autres. Ce qui
  vient d'un VTEP ne repart jamais vers un VTEP.
- Le pare-feu FortiGate (`devices/fortigate.py`) route comme un routeur, mais
  chaque paquet qu'il fait passer d'une interface à une autre traverse son
  pare-feu (`devices/fw_sessions.py`) : un paquet qui suit une session passe
  (et sa réponse aussi, sans politique) ; sinon la première politique qui
  correspond (`devices/firewall.py` : interfaces, adresses, service) l'accepte
  et ouvre une session, avec la traduction de la source si elle a `nat
  enable` ; sans politique, le paquet est jeté (politique implicite 0). En TCP,
  seul un SYN peut ouvrir une session, dont l'état (`devices/fw_tcp.py`) dit
  combien de temps elle reste. Un
  ping vers le FortiGate lui-même ne reçoit de réponse que si `allowaccess`
  de l'interface où il arrive contient `ping`. `diagnose debug flow` écrit
  ces décisions au moment où le moteur les prend.
- Le serveur Ubuntu (`devices/linux.py`) tient les tables du noyau Linux
  (adresses, routes avec leur `proto` et leur métrique, voisins) et fait ce que
  systemd-networkd fait de ses réglages netplan : l'adresse et la route par
  défaut quand la carte monte et que le câble est branché, un bail DHCP, tout
  enlevé quand le câble part. Son terminal (`vendors/linux/`) est un bash :
  `session.py` (l'invite, `sudo`, chaque shell et son historique, `exit`),
  `shell.py` (les mots d'une ligne), `programs.py` (les commandes connues),
  `ip.py`, `ip_show.py` et `ip_change.py` (iproute2), `ping.py` et
  `tracepath.py` (iputils), `names.py` (systemd-resolved). Une commande qui
  tourne (`ping`) est un *job* que le terminal lit jusqu'à sa fin ; Ctrl+C
  l'arrête.
- Ce bash est comparé au vrai : `tools/capture_linux.py`, lancé en root sur un
  Ubuntu 24.04, monte le même labo (serveur, routeur, hôte lointain, serveur
  DNS) dans des espaces de noms réseau, y tape les commandes de
  `tools/linux_cases.py` et écrit ce que les vrais programmes affichent dans
  `tests/fixtures/linux_ubuntu.json`. `tests/test_linux_fixtures.py` rejoue
  chaque commande dans le labo et compare, à part les temps mesurés et les
  adresses MAC ; un cas que le labo ne peut pas reproduire est rangé dans une
  liste qui dit pourquoi.
- Le nuage Internet (`devices/internet.py`) est le routeur du fournisseur
  d'accès. Ce qu'il reçoit pour une adresse publique part sur le vrai Internet
  depuis cet ordinateur (`world/` : socket ping sous Linux, socket ICMP sous
  macOS, `IcmpSendEcho` sous Windows, sinon la commande `ping`), avec le TTL qui
  reste au paquet ; la réponse (écho, TTL dépassé, injoignable) revient dans le
  labo au temps réel qu'elle a mis. Les sondes partent chacune dans un fil ;
  l'horloge, avant d'avancer, attend en temps réel les réponses qui peuvent
  encore arriver avant son prochain événement (`Scheduler.outside`). Un autre
  datagramme UDP (une question DNS) part d'un socket UDP ordinaire, un par flux
  (`world/datagrams.py`) ; ce qui revient entre dans le labo de la même façon.
- Les noms : `devices/resolver.py` pose une question DNS (`net/dns.py`) depuis
  un port UDP de l'équipement et la repose quand rien ne revient à temps.
  Chaque système l'utilise à sa façon : le client DNS de Windows et `nslookup`
  (`vendors/windows/names.py`, `nslookup.py`), IOS avec sa table `ip host` et
  « Translating… » (`vendors/ios/dns_lookup.py`).
- **Temps réel** : l'horloge suit la montre. **Simulation** : l'élève avance
  événement par événement. C'est le même moteur. En simulation, « Suivant »
  n'attend pas le vrai Internet : il revient voir toutes les 50 ms, sans
  bloquer la fenêtre.
- Chaque décision d'un équipement émet une note (un code et des valeurs).
  L'interface la traduit en français pour expliquer ce qui s'est passé.

## La configuration

- L'état d'un équipement est sa configuration (comme sur un vrai appareil).
- `show running-config` est produit à partir de cet état, et le relire avec la
  CLI redonne le même état. Les tests vérifient cet aller-retour.
- Les modes imbriqués d'IOS XE (`service instance` dans une interface,
  `member vni` dans l'interface nve) gardent le mode qui les entoure : une ligne
  que le sous-mode ne connaît pas est lue par ce mode, puis par la
  configuration globale, comme sur le vrai routeur (`vendors/ios/session.py`).
- FortiOS n'a pas de modes de commandes mais des tables (`config firewall
  policy`) d'entrées (`edit 1`) dont chaque champ a un type et un défaut :
  `vendors/fortios/schema.py` les décrit comme la *CLI Reference*, et `set`,
  `show`, `?` et Tab le lisent. Une entrée changée est une copie : `next` ou
  `end` la vérifie et l'enregistre (FortiOS n'a pas de `write memory`), `abort`
  la jette. `vendors/fortios/cmdb.py` pousse ensuite la configuration dans le
  FortiGate.
- Le fichier du projet garde la `running-config` et la `startup-config` de
  chaque IOS, comme un vrai appareil ; d'un FortiGate, ce que `show` écrit et
  l'empreinte (SHA-256) du mot de passe d'admin, et ces lignes sont tapées de
  nouveau à l'ouverture ; d'un serveur Ubuntu, ses réglages netplan, son
  compte (l'empreinte SHA-256 du mot de passe) et l'historique de bash de
  chaque utilisateur : il redémarre de ces réglages, et ce qu'`ip` avait changé
  dans le noyau est perdu, comme après un redémarrage. Pour un PC en DHCP, il garde ce
  choix et pas l'adresse : à l'ouverture, le PC la redemande (les baux du
  routeur ne sont pas enregistrés). Le formulaire de configuration de
  l'interface graphique écrit des commandes IOS et les passe à la même CLI.

## L'interface

- Une seule fenêtre, au style du Studio de Network LABS Fusion (`ui/theme.py`,
  `ui/header.py`) : un bandeau avec le mode (temps réel ou simulation), puis
  trois cartes, la palette, le schéma, et à droite les consignes, l'équipement
  choisi (`ui/inspector.py` : ses interfaces, leur câble et leurs adresses) et
  le mode simulation. Elle est claire ou sombre, avec les deux jeux de couleurs du
  Studio : le bouton lune/soleil du bandeau (ou Affichage → Thème sombre) change
  tout ce qui est ouvert, et le choix est gardé pour la fois suivante dans un
  petit fichier de réglages (`ui/preferences.py`). Un double-clic ouvre la fenêtre
  d'un équipement : sa console (`ui/terminal.py`, la CLI IOS ou FortiOS,
  l'invite de commandes ou bash) et, sauf pour le FortiGate, un formulaire
  (pour Ubuntu, `ui/linux_form.py` : netplan et le compte). Ce qui change d'une
  console à l'autre (historique, touches, fin de session) est décrit dans
  `ui/consoles.py`. Sur bash, une réponse est le texte du terminal, ses fins de
  ligne comprises, et Haut relit l'historique du shell lui-même (celui de root
  après `sudo -i`). Sur IOS et
  FortiOS, une longue sortie s'arrête à « --More-- » (`ui/pager.py`, avec les
  touches de chacun), la longueur de l'écran venant de la session (`terminal
  length` sur IOS). Les touches Ctrl de chaque CLI sont dans `ui/line_keys.py`.
- Une erreur que personne n'attendait s'affiche dans une fenêtre
  (`ui/crash.py`) : Tk ne l'écrirait que dans une console, que
  `NetworkLABS.pyw` n'a pas. Une erreur qui revient à chaque tick n'est
  montrée qu'une fois.
- Le formulaire IOS ne change pas l'équipement lui-même : il tape des commandes
  IOS dans une console à lui et les montre sous « Commandes IOS équivalentes ».
  IOS les vérifie donc comme des lignes tapées.
- En simulation, « Suivant » fait avancer le labo jusqu'aux trames suivantes
  (`Lab.step_frames`). Chaque trame et chaque note sont expliquées en français
  par `ui/explain.py`.
- Tk dessine ses boutons, onglets et champs carrés : chacun reçoit une image de
  rectangle aux coins ronds (`ui/skins.py`), dessinée aux couleurs du thème et
  étirée à sa taille sans toucher aux coins, comme les coins du Studio.
- Les dessins des équipements, en perspective et en dégradés comme ceux du
  Studio (`ui/art.py`), sont calculés en Python (`ui/icons.py`, PNG lissé) :
  aucun fichier image, et un dessin net sur un écran dense.
- La logique qui n'a pas besoin d'écran est hors des modules Tk (`explain.py`,
  `icons.py`, `art.py`, `pc_settings.py`) et se teste partout. Les tests des fenêtres
  sont sautés sans Tk ; sous Linux sans écran, on les lance avec `xvfb-run`.

## Ce qui n'est pas simulé

Ce qui manque est dit par le labo (« Network LABS : … »), jamais inventé.
La liste est dans [FIDELITY.md](FIDELITY.md).

Une vraie commande que le labo ne simule pas ne doit pas passer pour une faute
de frappe. Sur IOS, ces commandes sont donc dans les arbres
(`vendors/ios/unsimulated.py`) : `?` les montre, et les taper donne la phrase
du labo. Dans un arbre, `...` marque les mots que le vrai appareil accepte
après une commande et que le labo ne lit pas. Sur FortiOS,
`vendors/fortios/paths.py` liste les 582 chemins de `config` de la *CLI
Reference* 7.4.4 : `config firewall vip` dit qu'il n'est pas simulé, et
`config bogus` reste une erreur de FortiOS. Sur Ubuntu,
`vendors/linux/programs.py` liste les commandes d'un Ubuntu Server neuf (son
manifeste d'image) : `ls` dit qu'il n'est pas simulé, `ifconfig` donne le vrai
« Command 'ifconfig' not found, but can be installed with: », et `foo` reste
« foo: command not found ».

## Règles de code

- Python 3.10 ou plus récent, bibliothèque standard seulement (Tk compris).
- Code, noms et commentaires en anglais ; textes de l'interface en français
  dans `netlabs/ui/text.py` ; ce qu'un appareil affiche, et ce que le labo dit
  dans sa CLI, dans le `text.py` de son système (par exemple
  `netlabs/vendors/windows/text.py`).
- Chaque correction de bug arrive avec un test qui échoue sans elle.
- Tests : `python -m unittest discover -s tests` depuis le dossier `v2`.
