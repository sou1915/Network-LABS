# Network LABS Fusion

Fusion compare les décisions des ACL de V1 dans le simulateur V2 et dans le noyau Linux. Dans Campus, chaque équipement a sa propre VM. Studio peut garder les cinq VM en ligne entre deux mesures.

## WAN et pare-feu en direct

Sur Ubuntu x86_64, relancez `setup` pour reconstruire les images Linux, même si vous utilisez déjà le Campus en direct.

```bash
bash fusion.sh setup
bash fusion.sh studio --firewall
```

Pour le WAN sans pare-feu, utilisez `bash fusion.sh studio --wan`.

| Scénario | VM conservées entre deux tests | Mémoire allouée |
| --- | --- | --- |
| Campus | R1, SW1, PC1, PC2 et PC3 | 992 Mio |
| WAN intersites | R1 et R2 | 704 Mio |
| Pare-feu WAN | R1, FW1 et R2 | 1 056 Mio |

Sur le WAN, les PC et les commutateurs restent simulés dans V2. Les échanges HTTP et DNS se font entre deux espaces réseau Linux, un dans chaque routeur. FW1 filtre en pont transparent. La mémoire indiquée exclut QEMU et le système hôte.

1. Dans **Topologie**, choisissez OSPF ou Statique et cliquez sur **Démarrer**. Pour une mesure unique, utilisez **Tester sous Linux**.
2. Ouvrez **Routes et règles** sur le pare-feu ou **Routes** sur le WAN. **Actualiser** relit les identifiants de démarrage, les routes du noyau, les voisins OSPF et, sur FW1, la chaîne nftables active. Les compteurs peuvent donc différer de ceux d’une étape passée.
3. Depuis **R1 → CLI**, entrez `show ip route` puis `show ip ospf neighbor`. En mode direct, ces commandes de consultation affichent les données de Linux et de FRRouting. Les autres commandes utilisent le brouillon pédagogique.
4. Dans **Services**, observez les étapes de blocage HTTP et DNS, puis le rétablissement. Dans **Règles**, testez une politique ordonnée. Chaque cycle termine par une autorisation des deux services. Dans **Topologie**, utilisez **Inverser le sens** pour retester avec le client et le serveur permutés. Les ports physiques de FW1 restent reliés aux mêmes routeurs. Chaque rapport a sa propre capture.
5. Cliquez sur **Arrêter** pour libérer les VM. Changer de laboratoire ou de protocole, ouvrir un exemple ou quitter Studio arrête aussi la session. Un changement du plan d’adressage des routeurs ou des identifiants OSPF demande de redémarrer la session. Les autres protocoles WAN restent accessibles en mesure unique.

![Deux routes OSPF et entrée eth1 après inversion](evidence/live-wan/reverse.png)

[Lecture initiale de FW1](evidence/live-wan/first.png) · [Rapport du deuxième test](evidence/live-wan/report.json) · [PCAP du deuxième test](evidence/live-wan/router.pcap)

Pour examiner le deuxième cycle sans lancer de VM, générez une page autonome et ouvrez-la dans le navigateur.

```bash
PYTHONPATH=.:v2 python3 -m fusion.replay --live-wan Pare-feu.html
```

## WAN · OSPF dans V2

En OSPF, la simulation V2 n’utilise plus les routes statiques du WAN. R1 et R2 reçoivent sur leur CLI IOS la configuration que FRRouting reçoit dans les VM : même identifiant, même zone, transit en point-to-point avec Hello 1 s et Dead 4 s, LAN passif. Le lien affiche **V2 · OSPF**.

- Le rapport contient `info.v2` : la route apprise par chaque routeur, son voisin, le temps de convergence simulé et les sorties `show ip ospf neighbor`, `show ip ospf interface brief` et `show ip route ospf`.
- Sous Linux, `info.v2.agrees` indique si V2 et FRRouting ont appris le même préfixe par le même next hop. Une différence rend la mesure non conforme.
- Hors mode direct, dans **R1 → CLI** ou **R2 → CLI**, `show ip ospf …`, `show ip route …` et `show ip protocols` sont lues dans les routeurs V2 de la dernière mesure, avec les textes d’IOS. Le temps de V2 avance avec l’horloge, comme sur un routeur resté allumé. La configuration reste dans le brouillon V1.
- V2 garde les minuteurs SPF d’IOS 15 (5 s puis 10 s) : la route arrive après 15 s simulées. FRRouting démarre son calcul SPF après 50 ms (`timers throttle spf 50 100 500`).

## Campus · Cinq VM Linux

![Résultat du ping de PC1 et compteur des requêtes reçues par PC2](evidence/endpoints/hosts.png)

Le scénario **Campus** dans Studio et la commande **compare --campus** lancent cinq VM QEMU, avec un vCPU par machine. R1 et SW1 ont chacun 352 Mio de RAM et les trois PC ont chacun 96 Mio. Les 992 Mio représentent la mémoire attribuée aux invités. Prévoyez en plus la mémoire de QEMU, du système hôte et du navigateur.

Sur Ubuntu x86_64, relancez **setup** même si vous avez déjà installé la version précédente. Cette commande construit aussi la petite image des postes, `pc.gz`, avec BusyBox et les pilotes virtio du même noyau Alpine.

```bash
bash fusion.sh setup
bash fusion.sh studio --campus
```

### Garder le Campus en ligne

1. Dans **Topologie**, cliquez sur **Démarrer** dans la barre **Campus en direct**. Après le premier test, la barre indique la durée de la session et le nombre de VM. Un rechargement de la page reprend la mesure ou la session en cours.
2. Ouvrez **Ping**. Choisissez deux PC puis cliquez sur **Envoyer**. Vous pouvez aussi ouvrir **PC1 → CLI** et saisir `ping PC2` ou `ping 192.168.20.10`. Seuls les deux autres PC du Campus sont joignables par cette commande. Le test utilise les adresses actives dans les VM. Les commandes de configuration et `ipconfig` portent sur le brouillon.
3. Modifiez le brouillon comme dans l’exemple ci-dessous. Dans **Plan VLAN · SW1**, choisissez **Appliquer à chaud et tester**. Le mode direct met à jour les IPv4 fixes des PC et les VLAN d’accès, le trunk et les sous-interfaces de R1. **Retester** refait la comparaison sur les mêmes VM. Chaque comparaison termine par le rétablissement du flux. Les compteurs Linux se cumulent et le rapport indique leur évolution durant chaque test.
4. Cliquez sur **Arrêter** pour libérer la mémoire et conserver le résultat à l’écran. Changer de labo ou quitter Studio avec Ctrl+C arrête aussi les VM. Fermer seulement l’onglet laisse le serveur local et les VM en cours d’exécution. La session est partagée entre les onglets et ne survit pas à la fermeture du serveur.

![PC2 reçoit quatre réponses de PC1 après le changement d’IPv4](evidence/live/after.png)

Comparez [les identifiants avant le changement](evidence/live/before.png) aux cinq préfixes dans la capture ci-dessus. Dans le [rapport JSON du deuxième test](evidence/live/report.json), `info.live` conserve l’état au moment de la mesure et les cinq identifiants complets relus dans Linux. Le [PCAP du trunk](evidence/live/router.pcap) couvre cette mesure. Les pings manuels suivants ne modifient ni ce fichier ni le rapport.

### Changer l’adresse de PC1

Dans **Topologie**, ouvrez la CLI de PC1 et entrez les deux lignes ci-dessous. La CLI et le bureau Windows sont des interfaces pédagogiques qui modifient le brouillon. Les changements d’IPv4 fixe sont pris en compte dans le sous-réseau /24 de chaque poste avec sa passerelle d’origine.

```text
netsh interface ip set address "Ethernet" static 192.168.10.42 255.255.255.0 192.168.10.1
ipconfig
```

Ouvrez **Plan VLAN · SW1**, vérifiez le changement puis sélectionnez **Appliquer et tester sous Linux** ou **Appliquer à chaud et tester** si le Campus est en ligne. Après la mesure, cliquez sur **5 VM**. L’onglet **Bloquer** montre quatre requêtes émises par PC1 et aucune reçue par PC2. Le compteur de PC2 reste inchangé. **Flux témoin** confirme que PC3 reçoit quatre requêtes avec la même règle active.

- **Lecture Linux** affiche le relevé du poste, dont son identifiant de démarrage, l’adresse de sa carte et sa route par défaut.
- La mesure utilise le programme ping de la VM source. La différence entre deux lectures du compteur noyau InEchos dans la VM cible mesure les requêtes reçues. Les trames Ethernet brutes transitent par des paires de sockets privées. Hors mode direct, les VM s’arrêtent en fin de mesure.
- Hors mode direct, la CLI de PC1 utilise le modèle V1 pour toutes les commandes. La mesure sur les cinq VM se lance depuis Studio ou par `bash fusion.sh compare --campus`.

[Topologie avec le nouveau PC1](evidence/endpoints/topology.png) · [Rapport JSON](evidence/endpoints/report.json) · [PCAP du trunk](evidence/endpoints/router.pcap)

Pour générer une relecture HTML autonome avec les mesures et les trames enregistrées, exécutez la commande suivante.

```bash
PYTHONPATH=.:v2 python3 -m fusion.replay --endpoints Campus.html
PYTHONPATH=.:v2 python3 -m fusion.replay --live Campus-apres-modification.html
```

## Campus · VLAN et table MAC de SW1

![Table VLAN et adresses MAC lues dans SW1](evidence/switch-linux/linux.png)

SW1 commute les trames dans un pont Linux avec filtrage VLAN. R1 route les paquets et applique les ACL. Les captures de cette section proviennent de la version précédente, avec deux VM et trois postes simulés.

1. Dans **Topologie**, cliquez sur **SW1 → CLI**. Entrez les commandes suivantes pour transférer le premier poste dans le VLAN 120.

   ```text
   enable
   configure terminal
   vlan 120
   name SALES
   exit
   interface fa0/1
   switchport access vlan 120
   end
   show vlan brief
   ```

2. Pour faire la même opération depuis **SW1 → GUI**, utilisez **VLANs → Configure VLANs** pour créer le VLAN, puis **Port Membership** pour affecter le port et **Submit** pour enregistrer. Les deux interfaces partagent le même brouillon.
3. Dans **Plan VLAN · SW1**, vérifiez les trois ports, le trunk et les sous-interfaces de R1. Choisissez **Appliquer à V2** ou **Appliquer et tester sous Linux**. Le test utilise trois VLAN distincts de 2 à 1001 avec un nom par VLAN. Les adresses des passerelles restent fixes. Une modification concurrente impose de rouvrir le plan.
4. Après la mesure, ouvrez à nouveau **Plan VLAN · SW1**. Dans le terminal de SW1, exécutez `enable` puis `show mac address-table`. Dans la GUI, actualisez **Dashboard**. La CLI et le tableau de bord montrent la table dynamique du dernier test tant que le brouillon est identique.

Les ports d’accès Fa0/1 à Fa0/3 correspondent à eth0 à eth2. Gi0/1 correspond à eth3 et transporte uniquement les trois VLAN tagués. La table lue avec `bridge -j vlan show` est vérifiée avant les pings. Le rapport contient cette table dans `info.switch.vlans` et les entrées dynamiques dans `info.switch.learned`. La capture enregistre le trunk côté R1 une seule fois. Pour reproduire le test sans navigateur, utilisez `bash fusion.sh compare --campus --output /tmp/fusion-campus`.

Autre essai avec le VLAN 210 depuis Device Manager · [Table MAC dans la GUI](evidence/switch-linux/gui.png) · [Même table en CLI](evidence/switch-linux/cli.png)

[Topologie](evidence/switch-linux/topology.png) · [Rapport de la mesure avec le VLAN 120](evidence/switch-linux/report.json) · [PCAP du trunk](evidence/switch-linux/router.pcap)

## Topologie · Accès direct aux équipements

```bash
bash fusion.sh studio --wan
```

![Choix CLI et GUI sur R2](evidence/node-access/topology.png)

Dans **Topologie**, cliquez ou appuyez sur un équipement pour ouvrir son menu. Le clic droit et les touches Entrée ou Espace sur un appareil sélectionné ouvrent aussi le menu. Les boutons restent disponibles dans le panneau **Équipement**. Échap ferme le menu et le glisser-déposer déplace le nœud.

- **CLI** ouvre le terminal de ce nœud au-dessus de la carte. Utilisez les flèches haut et bas pour retrouver les commandes saisies. Par exemple, sur R2, tapez `enable` puis `show ip interface brief`. Sur PC1, lancez `ipconfig`.
- **GUI** ouvre la page de gestion du même nœud dans un nouvel onglet lorsqu’elle est disponible. Les profils pédagogiques sont Cisco IOS pour les routeurs, Catalyst 2960 pour les switchs, FortiGate pour FW1 et Windows 11 pour les postes.
- Dans le WAN, le raccourci **Console WAN** donne accès au plan OSPF ou aux résultats du routage sélectionné. Dans Campus, **Atelier VLAN de SW1** ouvre le plan des ports. Les relectures HTML autonomes ne proposent que les consoles intégrées à la capture.

Le terminal et la page web partagent un brouillon V1 par scénario, initialisé avec les câbles, les adresses, les VLANs et les routes de référence. Les changements restent en mémoire jusqu’à l’arrêt de Studio. Actualisez une page déjà ouverte pour lire les modifications. Le catalogue **Équipements** conserve ses propres brouillons. Les commandes et pings du brouillon utilisent le modèle V1. FW1 y est un pare-feu à deux ports sans adresse initiale, tandis que le test Linux utilise un pont transparent.

[Modification en CLI sur R2](evidence/node-access/cli.png) · [Même adresse dans la GUI](evidence/node-access/gui.png)

## Topologie · Du brouillon IPv4 aux routeurs Linux

Depuis **Deux réseaux**, **WAN intersites** ou **Pare-feu WAN**, ouvrez la CLI ou la GUI d’un routeur. Par exemple, dans le WAN, modifiez le port LAN de R2.

```text
enable
configure terminal
interface g0/0
ip address 192.168.20.254 255.255.255.0
end
```

1. Dans la CLI ou le panneau **Équipement**, ouvrez **Plan IPv4**. Vérifiez le changement de passerelle proposé pour PC2. Studio conserve une passerelle saisie manuellement et signale une incohérence éventuelle.
2. Choisissez **Appliquer à V2** pour simuler ou **Appliquer et tester sous Linux** pour lancer les VM avec ce plan. Lancez au préalable `bash fusion.sh setup` une fois pour les tests Linux. Si le brouillon change entre la revue et la validation, rouvrez le plan.
3. Après la mesure, ouvrez **Plan IPv4** pour consulter les adresses lues par `ip -4 addr`. Dans la CLI de PC2, vérifiez la passerelle avec `ipconfig`. Le rapport JSON contient le plan appliqué dans `info.ipv4` et les lectures des routeurs dans `info.linux_addresses`.

![Adresses des routeurs relues dans les deux VM](evidence/ipv4/linux.png)

[Avant application](evidence/ipv4/preview.png) · [Rapport eBGP](evidence/ipv4/report.json) · [Capture PCAP](evidence/ipv4/router.pcap)

Chaque mesure utilise le dernier plan validé du scénario dans cette session. Pour déplacer un LAN, modifiez également l’adresse et la passerelle du poste avant validation. Les routes de référence sont recalculées. Le transit WAN reste sur `10.0.0.0/30`. FW1 utilise des LAN /24 et réserve l’adresse .100 sur chacun. Les captures incluses conservent leur configuration d’origine.

Le transfert porte sur les IPv4 fixes des interfaces LAN et des postes, leurs masques et passerelles. Les autres commandes du brouillon restent dans V1. Dans ces trois scénarios, les PC et les switchs sont simulés. Les VM Linux des routeurs et du pare-feu démarrent pour la durée de la mesure. Campus et Trunk conservent leurs propres parcours.

## WAN · eBGP, IS-IS, RIPv2 et EIGRP

![Tables de routage et compteurs de messages eBGP](evidence/bgp/routes.png)

Sur Ubuntu x86_64, ouvrez le terminal dans le répertoire extrait. Reconstruisez l’image une fois pour ajouter les nouveaux démons FRRouting. Pour consulter les captures et les brouillons V1, la commande `studio` suffit.

```bash
bash fusion.sh setup
bash fusion.sh studio --wan --routing bgp
```

Dans **Topologie**, sélectionnez le protocole puis **Tester sous Linux** ou **Ouvrir la capture incluse**. Dans **Routage**, cliquez sur un type de message pour retrouver les trames correspondantes. Une trame TCP peut transporter plusieurs messages BGP. Le champ `prefix` dans `info.routing_packets` marque les annonces du LAN attendu. Les captures incluses vont de PC1 vers PC2.

| Option `--routing` | Configuration des deux VM | Annonce vérifiée dans le PCAP |
| --- | --- | --- |
| `bgp` | eBGP, AS 65001 et 65002, filtres sur les deux préfixes | [UPDATE avec NLRI IPv4](evidence/bgp/router.pcap) |
| `isis` | IS-IS niveau 2, point à point | [LSP, TLV 135](evidence/isis/router.pcap) |
| `rip` | RIPv2, LAN passif | [Response avec une métrique de 1 à 15](evidence/rip/router.pcap) |
| `eigrp` | EIGRP, AS 100 | [Update, route IPv4 interne](evidence/eigrp/router.pcap) |

Le moteur vérifie les deux annonces, les routes Linux avec le saut suivant et le protocole attendus, ainsi que le voisinage quand le protocole en établit un. Le test ICMP attend quatre réponses en autorisation, zéro en blocage et quatre après retrait de la règle. La simulation V2 utilise les routes statiques comme référence. La panne du lien et la reconvergence restent propres à OSPF. Ces quatre nouveaux modes concernent le WAN direct à deux routeurs. Le décodeur est limité aux formats IPv4 de ce labo et aux messages complets dans une seule trame.

**Terminal** propose des commandes de lecture Cisco IOS, Huawei VRP et Junos adaptées au rapport. Tapez `?` pour la liste du profil. Les résultats sont extraits de la mesure sélectionnée. Les profils Huawei et Juniper proposent uniquement la table de routage en mode EIGRP.

```bash
bash fusion.sh compare --wan --routing isis --output /tmp/lab-isis
bash fusion.sh compare --wan --routing rip --source PC2 --target PC1
PYTHONPATH=.:v2 python3 -m fusion.replay --routing bgp /tmp/lab-bgp.html
```

## Équipements V1 · du brouillon au test OSPF

Le bouton **Équipements** de Studio ouvre le catalogue des 38 routeurs, switchs et pare-feu V1. Chaque modèle a son propre brouillon en mémoire. **Ouvrir l’interface** lance sa page pédagogique locale. Les menus et fonctions varient selon le modèle. Les images système des constructeurs ne sont pas fournies. Les commandes et formulaires passent par les validateurs V1. Sur les 20 modèles qui proposent un texte de configuration, utilisez **Actualiser** après une modification dans un autre onglet, puis **Exporter** avant d’arrêter Studio.

Dans **WAN intersites**, choisissez **Cisco ISR 4331** et appliquez ce bloc au brouillon.

```text
router ospf 1
 router-id 3.3.3.3
 network 10.0.0.0 0.0.0.3 area 0
end
```

Cliquez sur **Vers R1** puis **Tester sous Linux**. La copie porte uniquement sur l’identifiant OSPF et l’aire 0. Les adresses, routes statiques et politiques du brouillon restent dans V1. La copie est proposée si OSPF est actif sur le port de transit et que ce port est ouvert et non passif. Le test confronte les Hello des deux VM au plan copié et vérifie le retrait puis le retour des routes.

[Copie depuis V1](evidence/equipment/draft.png) · [Résultat dans les VM](evidence/equipment/transfer.png) · [Inspection des annonces BGP](evidence/bgp/updates.png)

## Campus · Console du switch SW1

![Résultat du test de PC1 sur le VLAN 120](evidence/switch/console.png)

Ouvrez **SW1** dans le scénario Campus. Les trois postes, le switch V2 et le routeur partagent un plan de VLAN avec **Atelier CLI**. Tapez `?` pour voir les commandes du mode courant. Cliquez sur une suggestion pour la préparer, puis appuyez sur Entrée pour l’exécuter. Les flèches haut et bas rappellent les lignes précédentes.

```bash
bash fusion.sh studio --campus
```

Pour reproduire le [test enregistré](evidence/switch/report.json), partez du Campus initial et entrez ces lignes sous Cisco IOS.

```text
show vlan brief
configure terminal
vlan 120
name SALES
exit
interface fa0/1
switchport mode access
switchport access vlan 120
end
show vlan brief
show interfaces trunk
```

La définition reste en attente jusqu’à l’affectation du port. **Annuler la saisie** abandonne la définition en attente et conserve les affectations terminées. **Restaurer** recharge les trois ports du dernier test. Une seule définition peut être en attente. Chaque poste a son propre VLAN. Le trunk et les sous-interfaces de R1 suivent automatiquement les affectations du labo.

| Profil | Consulter les VLAN | Consulter le trunk | Appliquer une affectation |
|---|---|---|---|
| Cisco IOS | `show vlan brief` | `show interfaces trunk` | `switchport access vlan 120` |
| Huawei VRP | `display vlan` | `display port vlan` | `port default vlan 120` |
| Juniper Junos | `show vlans` | `show ethernet-switching interfaces` | `commit` ou `rollback 0` pour annuler |

Les profils couvrent les commandes du scénario. Les sorties de consultation résument le plan courant. **Simuler** vérifie les flux dans V2. **Tester sous Linux** démarre R1, SW1 et les trois postes dans QEMU après installation via `bash fusion.sh setup`. Les anciennes captures de cet atelier ont été réalisées avec SW1 simulé. Cliquez sur un numéro de VLAN dans la capture pour filtrer les trames 802.1Q correspondantes. La [capture du test](evidence/switch/router.pcap) contient 58 trames. Le premier poste garde son adresse 192.168.10.10 après son passage de 10 à 120.

Générez une page autonome avec la capture de cette session et lancez les tests de la console avec les commandes suivantes.

```bash
PYTHONPATH=.:v2 python3 -m fusion.replay --switch SW1.html
node fusion/test_switch.mjs
```

La page autonome permet de modifier le plan et de l’exporter en JSON. Pour mesurer les changements, utilisez **Importer** dans **Atelier CLI** sur le serveur local.

## WAN · Consoles OSPF de R1 et R2

![R1 configuré en syntaxe IOS et R2 en syntaxe VRP](evidence/terminal/linux.png)

Dans le dossier du projet sous Ubuntu x86_64, reconstruisez l’image, même si vous avez installé une version précédente. Puis ouvrez **WAN intersites → Terminal**.

```bash
bash fusion.sh setup
bash fusion.sh studio --wan
```

Chaque routeur a sa propre console. Cliquez sur une commande pour la préparer, modifiez ses arguments puis appuyez sur Entrée. Les flèches haut et bas rappellent les lignes précédentes. Tapez `?` pour consulter les commandes du mode courant. Le panneau latéral traduit le bloc sélectionné. Les profils représentent un sous-ensemble pédagogique de la CLI de chaque constructeur.

### Expérience avec deux syntaxes

Sur R1, choisissez Cisco IOS et saisissez une commande par ligne.

```text
configure terminal
router ospf 1
router-id 3.3.3.3
network 10.0.0.0 0.0.0.3 area 12
end
```

Le test reste indisponible tant que les zones diffèrent. Sur R2, choisissez Huawei VRP.

```text
system-view
ospf 1 router-id 4.4.4.4
area 12
network 10.0.0.0 0.0.0.3
return
```

**Tester sous Linux** démarre deux VM. Le service local accepte uniquement les identifiants IPv4 et la zone, jamais les commandes saisies. L’image applique ces paramètres dans FRRouting. Le transit reste en point à point sur eth1 et le LAN passif sur eth0 appartient à la même zone. Les deux identifiants doivent être distincts et la zone commune comprise entre 0 et 255. Les identifiants OSPF peuvent différer des adresses des prochains sauts.

Après le test, utilisez `show ip ospf neighbor` sur R1 et `display ip routing-table` sur R2. Les sorties présentent les données Linux de la dernière mesure compatible avec le plan. Hors mode direct, les VM s’arrêtent après la comparaison. Le changement de profil réinitialise le contexte de saisie du routeur et conserve les valeurs validées. Sous Junos, utilisez `configure`, `set routing-options router-id 5.5.5.5`, puis `commit` pour transférer la modification au brouillon Studio, ou `rollback 0` pour l’abandonner. Utilisez `exit` pour revenir aux commandes de consultation.

### Exemple hors ligne

Le [plan fourni](fusion/example-ospf.json) utilise la zone 7 et les identifiants 1.1.1.1 et 2.2.2.2. La [capture](evidence/terminal/router.pcap) et le [rapport](evidence/terminal/report.json) incluent le retrait et le retour des routes. La page autonome permet de préparer puis d’exporter un plan JSON pour Studio. Les tests Linux exigent la version locale.

```bash
bash fusion.sh compare --wan --ospf-plan fusion/example-ospf.json --output /tmp/fusion-ospf
PYTHONPATH=.:v2 python3 -m fusion.replay --terminal OSPF.html
```

Les tests de la grammaire s’exécutent avec `node fusion/test_terminal.mjs`. Les tests Python de `fusion.test_terminal` relisent les trames brutes et vérifient les identifiants, les zones et les adresses sources des Hello.

## Atelier CLI · Campus

![Traduction Cisco IOS vers Juniper Junos](evidence/vendors/atelier.png)

Ouvrez **Campus → Atelier CLI**. Le traducteur travaille sur trois ports d’accès de SW1. Chaque profil représente un extrait de syntaxe. Aucun firmware constructeur ne démarre. Pendant la comparaison, R1, SW1 et les trois postes utilisent chacun une VM Linux.

```bash
bash fusion.sh studio --campus
```

1. Sélectionnez PC1 et choisissez la syntaxe source. Par exemple, en Cisco IOS, remplacez tout le bloc par les deux lignes suivantes. Une déclaration courte affecte automatiquement le VLAN au port sélectionné dans cet atelier.

   ```text
   vlan 140
    name MARKETING
   ```

2. Choisissez Huawei VRP ou Juniper Junos pour voir le bloc complet correspondant. La double flèche échange les profils. Le changement de port conserve la dernière saisie valide. **Restaurer** recharge les trois ports du dernier test. Un bloc invalide suspend la traduction.
3. **Simuler** vérifie le plan dans V2. Pour utiliser **Tester sous Linux**, lancez d’abord `bash fusion.sh setup` sur Ubuntu x86_64. Le labo synchronise les sous-interfaces 802.1Q de R1 et garde les adresses IP initiales. Consultez [une mesure Linux](evidence/vendors/linux.png). Une modification masque les compteurs de la mesure précédente dans l’atelier.
4. Ouvrez **Trunk SW1 ↔ R1** pour [comparer les configurations du trunk](evidence/vendors/trunk.png). **CLI + trunk** exporte les trois accès et la liaison montante dans la syntaxe cible. Le projet généré limite le trunk de SW1 aux trois VLAN du plan. Le port montant correspond à GigabitEthernet0/1 en IOS, GigabitEthernet0/0/4 en VRP et ge-0/0/3 sous Junos. L’éditeur attend un port à la fois. **Plan JSON** et **Importer** transfèrent les trois ports ensemble. **Projet V2** génère une copie autonome au format `.netlab`. Le modèle Campus reste intact.

| Fonction | Cisco IOS | Huawei VRP | Juniper Junos (ELS) |
|---|---|---|---|
| Premier port | FastEthernet0/1 | GigabitEthernet0/0/1 | ge-0/0/0 |
| Nom du VLAN | name | name | set vlans ... vlan-id |
| Affectation | switchport access vlan | port default vlan | vlan members |

Chaque port utilise un VLAN distinct de 2 à 1001. Son nom commence par une lettre ASCII et contient jusqu’à 31 lettres, chiffres, tirets ou traits de soulignement. Une description VRP est une annotation distincte du nom. Les fonctions hors de ce sous-ensemble sont refusées. Les blocs générés décrivent SW1 dans ce labo et ne garantissent pas la compatibilité avec un modèle ou une version de firmware.

Pour rejouer le [plan fourni](fusion/example-access.json) sur les VLAN 110, 220 et 330 ou produire une page HTML autonome, utilisez les commandes suivantes depuis le dépôt.

```bash
bash fusion.sh check --campus --access fusion/example-access.json
bash fusion.sh compare --campus --access fusion/example-access.json --output /tmp/fusion-vendors
PYTHONPATH=.:v2 python3 -m fusion.replay --vendors Atelier.html
```

La page HTML traduit, importe et exporte hors ligne. Elle contient les [résultats enregistrés](evidence/vendors/report.json) et [58 trames](evidence/vendors/router.pcap). Les nouvelles mesures exigent Studio. Les tests de traduction se lancent avec `node fusion/test_vendors.mjs` (Node 20 ou plus). Le navigateur n’a pas besoin de Node.

## Règles ordonnées de FW1

![Décisions et compteurs de la capture incluse](evidence/rules/editor.png)

Depuis le dossier extrait sous Ubuntu 24.04 x86_64, reconstruisez l’image pour utiliser le nouveau protocole de FW1, même si vous avez déjà lancé la version précédente.

```bash
bash fusion.sh setup
bash fusion.sh studio --firewall
```

1. Dans **Règles**, ouvrez **Ouvrir l’exemple mesuré**. Ce scénario OSPF utilise les fichiers [JSON](evidence/rules/report.json) et [PCAP](evidence/rules/router.pcap). La première règle autorise DNS. La deuxième bloque les deux services, mais seul HTTP lui parvient. La troisième règle est masquée et son compteur reste à zéro.
2. Montez la règle HTTP de la troisième à la deuxième position. La prévision change aussitôt. Les compteurs disparaissent dès que le brouillon diffère de la politique mesurée. **Restaurer la mesure** reprend les règles enregistrées. **Sauver JSON** conserve le brouillon pour une prochaine session.
3. Cliquez sur **Tester sous Linux**. Studio vérifie les deux services avant, pendant et après la politique. [Dans cet essai](evidence/rules/reordered.png), les deux serveurs répondent. **Voir les paquets** ouvre les trames du service pendant la politique. **Comparer les étapes** ouvre le dernier test dans **Services**.
4. Désactivez ou supprimez des règles pour essayer la décision par défaut. Elle s’applique uniquement aux deux flux de test entre le client et le serveur du labo. Les règles ICMP et le trafic OSPF restent indépendants.

[Exemple de politique](fusion/example-policy.json) pour **Importer** ou pour la ligne de commande. Le document contient une décision `default` et une liste `rules` de 0 à 12 objets. Chaque objet contient `enabled` (booléen), `service` (`http`, `dns` ou `both`) et `action` (`accept` ou `drop`, comme `default`). FW1 installe les règles actives dans l’ordre en une seule transaction nftables. Dans le rapport, `info.services.stages[1].chain` contient une entrée par service et par règle active concernée. L’index 0 désigne le traitement par défaut. Un compteur non nul sur une entrée masquée fait échouer la mesure.

```bash
bash fusion.sh compare --firewall --policy fusion/example-policy.json --output /tmp/fusion-rules
PYTHONPATH=.:v2 python3 -m fusion.replay --rules FW1-rules.html
```

Le fichier HTML autonome inclut la mesure de référence du dépôt. Il permet d’éditer et d’exporter une prévision hors ligne. Pour obtenir de nouveaux compteurs, importez le JSON dans Studio et relancez le test.

## Services · HTTP et DNS sur FW1

![Filtrage indépendant des deux services](evidence/firewall/services.png)

Pour lancer une mesure sur Ubuntu 24.04 x86_64, exécutez les commandes suivantes depuis la racine du dépôt. Reconstruisez l’image avec `setup` même si vous possédez la version précédente de FW1.

```bash
bash fusion.sh setup
bash fusion.sh studio --firewall
```

1. Ouvrez **Services** dans Studio. Choisissez **Cycle complet** ou un seul blocage. Cliquez sur **Tester sous Linux**. Le comparateur exécute les tests ICMP puis les essais applicatifs. **Ouvrir la capture incluse** permet de consulter un enregistrement sans construire les VM.
2. Sélectionnez une ligne des scénarios mesurés. Le cycle complet mesure la référence, le blocage HTTP, le blocage DNS, le blocage simultané puis le rétablissement. Le choix d’un seul blocage conserve la référence et le rétablissement.
3. Les règles figurent dans la table `bridge fusion` du pare-feu. Chaque étape remplace les deux règles dans une transaction nftables. Le rapport vérifie la chaîne installée, les compteurs et les deux routes WAN. Les règles ICMP conservent leur moteur existant.
4. **Inspecter le trafic** affiche les observations du service à cette étape. Dans le sens client vers serveur, cliquez sur **Trame associée** pour comparer les deux côtés du pont. Les retransmissions TCP comptent comme des paquets supplémentaires. Une réponse valide doit avoir le contenu attendu et la trame sortante doit être identique à la trame entrante. Un blocage exige un délai expiré, un compteur de rejet cohérent, aucune sortie ni réponse.

Le client et le serveur utilisent deux espaces de noms réseau Linux, chacun relié par une paire veth à son routeur. Le serveur écoute sur l’adresse .100 du LAN distant. Le client utilise l’adresse .100 du LAN source. Les deux réseaux du scénario sont en /24. Un appel HTTP par adresse IP sur TCP 8080 demande une page à darkhttpd. Une requête DNS indépendante sur UDP 53 demande à dnsmasq l’adresse de `portal.test`. Cette séparation permet de tester HTTP quand DNS est bloqué. Ces services restent dans les VM des routeurs. Les PC et switches V2 servent au test ICMP. Les VM sont arrêtées à la fin de chaque mesure.

```bash
bash fusion.sh compare --firewall --profile dns --output /tmp/fusion-dns
```

Le paramètre `--profile` accepte `all` (par défaut), `http`, `dns` ou `both`. Le JSON expose les résultats sous `info.services.stages`. La commande `check` exécute uniquement la simulation ICMP. La lecture HTML hors ligne affiche les mesures enregistrées. Les boutons d’exécution et le choix du profil sont disponibles dans Studio.

## Pare-feu WAN · Trois VM Linux

Le scénario **Pare-feu WAN** ajoute FW1 sur le transit entre R1 et R2. Le modèle V2 utilise un pont simulé avec l'ACL de V1. Lors de la comparaison, FW1 démarre dans une troisième VM Linux avec deux cartes virtio sur le pont `br0`. Les trois VM disposent chacune de 1 vCPU et de 352 Mio, soit 1 056 Mio alloués aux invités. Les PC et les switches restent simulés.

![Requêtes bloquées par FW1](evidence/firewall/deny.png)

Sur Ubuntu 24.04 x86_64, ouvrez le terminal dans le dossier extrait. Pour rejouer la mesure fournie sans QEMU, lancez `bash fusion.sh studio --firewall` puis cliquez sur **Ouvrir la capture incluse**. Pour une mesure Linux neuve, reconstruisez l'image, y compris si vous aviez installé la version WAN précédente.

```bash
bash fusion.sh setup
bash fusion.sh studio --firewall
```

1. Cliquez sur **Tester sous Linux**. Les routes sont apprises via OSPF ou installées en mode statique. Les règles ICMP temporaires sont appliquées sur FW1 par `br_netfilter` et `iptables-legacy`. Le pont n'a aucune adresse IPv4 et ne fait pas de routage.
2. Cliquez sur **Autoriser** et sélectionnez **FW1**. Le compteur d'entrée ouvre les quatre requêtes. Cliquez sur le numéro de sortie pour voir la même trame après le pont. Les octets et le TTL doivent être identiques. Un passage autorisé produit deux observations dans le PCAP. Cela vaut aussi pour les messages OSPF.
3. Avec **Bloquer**, les quatre requêtes doivent sortir du premier routeur et atteindre FW1. Le compteur de la règle doit valoir quatre et aucune requête ne doit ressortir. Les deux routes sont vérifiées à ce stade. En mode OSPF, les deux voisins doivent être Full avant la coupure WAN volontaire.
4. **Rétablir** vérifie les quatre réponses après la remise en service. Le bouton d'inversion permute les sites. Chaque nouvelle mesure affecte eth0 du pare-feu au côté source.

[Comparaison des trames](evidence/firewall/pair.png) · [Rapport JSON](evidence/firewall/report.json) · [Capture PCAP](evidence/firewall/router.pcap)

Pour produire un fichier HTML autonome à partir de cette capture, choisissez un nom de sortie libre. La lecture hors ligne permet d'inspecter et d'exporter les résultats enregistrés. Les nouvelles mesures nécessitent Studio.

```bash
PYTHONPATH=.:v2 python3 -m fusion.replay --firewall FW1.html
bash fusion.sh check --firewall
bash fusion.sh compare --firewall --output /tmp/fusion-fw
bash fusion.sh compare --firewall --routing static --source PC2 --target PC1 --output /tmp/fusion-fw-inverse
```

## Studio · Interface web locale

Sous Ubuntu 24.04 avec Python 3.12, ouvrez un terminal à la racine du dépôt et lancez le Studio.

```bash
bash fusion.sh studio
```

Le navigateur s'ouvre sur une adresse locale imprimée dans le terminal. Laissez le terminal ouvert pendant les mesures. Ctrl+C arrête le serveur. Le lanceur sans argument ouvre aussi Studio. Aucun service externe, téléchargement de police ou paquet JavaScript n'est requis.

![Topologie WAN dans Studio](evidence/studio/wan.png)

- **Simulation V2** lance les quatre scénarios immédiatement. Le menu du titre permet de changer de labo. Les routeurs WAN du simulateur utilisent des routes statiques. Le sélecteur Linux détermine le protocole du prochain test QEMU.
- **Ouvrir la capture incluse** charge la mesure WAN enregistrée dans `evidence/wan`, sans démarrer les VM. Pour la retrouver, choisissez WAN, PC1 vers PC2 et Linux · OSPF dans la simulation initiale.
- **Tester sous Linux** démarre une nouvelle mesure après `bash fusion.sh setup`. Les VM s'arrêtent à la fin, sauf en mode direct. Les résultats restent consultables. Exportez le JSON et le PCAP avant de relancer une mesure, d'inverser le flux ou de changer de labo.
- **Topologie** permet de sélectionner et déplacer les équipements dans la vue sans modifier le fichier. Sélectionnez une ligne de test, puis **Rejouer**, ou utilisez les flèches pour suivre un ping. La lecture utilise les sauts enregistrés à vitesse pédagogique. **Détails** sur le routeur d'entrée compare la décision V1 et les compteurs Linux.
- **Paquets** permet de filtrer le flux sélectionné, les messages OSPF, ARP, ICMP ou les émissions pendant la coupure. La recherche accepte une adresse IP, une MAC ou un type de message. Les numéros PCAP ne sont disponibles que pour les trames capturées. **Routage** montre les tables et les délais de convergence.
- **Campus** propose un flux témoin sur la ligne Bloquer. Le simulateur et le moteur Linux sont aussi accessibles depuis l'atelier Tk avec `bash fusion.sh gui --campus`. Utilisez cet atelier pour les consoles et la modification du câblage. Pour comparer un fichier compatible dans Studio, lancez `bash fusion.sh studio chemin/du/labo.netlab`.

[Mode clair](evidence/studio/day.png) · [Comparaison ACL](evidence/studio/rule.png) · [Inspecteur](evidence/studio/inspect.png)

## WAN · Deux sites et deux routeurs Linux

Dans **WAN**, PC1 et PC2 se trouvent de part et d'autre de R1 et R2. Chaque routeur démarre dans sa propre VM QEMU avec 1 vCPU et 352 Mio de RAM, soit 704 Mio alloués aux deux invités. Les PC et les switches sont simulés. Le transit privé utilise le réseau `10.0.0.0/30`.

Sur Ubuntu 24.04 x86_64, relancez **setup** même si vous aviez déjà installé Fusion. La nouvelle image inclut FRRouting et le protocole de démarrage FUSION3.

```bash
bash fusion.sh setup
bash fusion.sh gui --wan
```

1. La référence V2 utilise une route statique sur chaque routeur, vers le LAN opposé via le voisin. **Routage** sélectionne le protocole des VM pour la prochaine comparaison.
2. Cliquez sur **Comparer avec Linux**. En mode OSPF, FRRouting annonce les LAN en mode passif et établit un voisinage point à point en aire 0. Fusion exige un voisin en état `Full` et une route `proto ospf` via le bon voisin sur chaque routeur. Aucune route statique de secours n'est installée.
3. L'ACL sur le routeur de départ autorise puis bloque le ping. Ensuite, le relais cesse de transmettre les trames entre R1 et R2. Fusion vérifie la disparition des deux routes distantes et des voisinages Full, puis rétablit la liaison. Les deux routes doivent revenir avant le dernier test de ping autorisé. Le mode statique installe les routes directement et laisse la liaison active.
4. **Voir le routage** affiche les routes, les temps mesurés par sondage et les messages OSPF. Les durées dépendent de la machine. **Voir les trames** permet de suivre le TTL de 128 à 127 puis 126, à l'aller comme au retour.

![Routes OSPF après la coupure WAN](evidence/wan/routes.png)

[Inspection du transit](evidence/wan/trace.png) · [Rapport JSON](evidence/wan/report.json) · [Capture Wireshark](evidence/wan/router.pcap)

La capture enregistre aussi les émissions pendant la coupure. Dans le rapport, `info.outage.dropped_range` délimite cette période avec des indices à partir de zéro, borne supérieure exclue. Les numéros de trame de l'inspecteur et de `info.ospf_packets` commencent à 1.

## Campus · Trunk 802.1Q

![Campus avec un flux bloqué et un flux témoin](evidence/campus/compare.png)

Dans **Campus**, PC1 est dans le VLAN 10, PC2 dans le VLAN 20 et PC3 dans le VLAN 30. Un seul câble relie SW1 à R1. Le chemin affiche SW1 deux fois car le paquet revient sur le même switch après routage.

1. Cliquez sur **Comparer avec Linux**. Le routeur reçoit une seule carte virtio et trois sous-interfaces Linux. Les identifiants proviennent de `encapsulation dot1Q` sur R1.
2. Sélectionnez **Linux · Bloquer**. PC1 doit obtenir zéro réponse de PC2. Avant de rétablir la communication, le même routeur et la même règle restent en service pour tester PC3. Les quatre demandes vers PC3 doivent aboutir. Couper le câble de PC3 fait échouer cette vérification.
3. **Inspecter le flux témoin** et **Voir le flux bloqué** permettent de comparer chaque requête. Cliquez sur une ligne ou utilisez les flèches du clavier. Les numéros de trame commencent à 1 comme dans Wireshark. Les octets ne sont affichés que pour une mesure Linux.
4. Dans la [capture Campus](evidence/campus/router.pcap), les trames 25 et 28 montrent le même paquet avant et après routage. Le VLAN passe de 10 à 30 et le TTL de 128 à 127. Les numéros peuvent changer lors d'une nouvelle exécution. Le [rapport](evidence/campus/report.json) associe chaque passage à sa trame dans `trace` et `control.trace`.

![Inspection du passage vers le VLAN 30](evidence/campus/inspect.png)

## Essayer sur Ubuntu 24.04 x86_64

Depuis la racine du dépôt, avec Python 3.12 ou plus récent, le test local fonctionne sans écran, sans téléchargement et sans VM.

```bash
bash fusion.sh check --wan --output /tmp/fusion-wan-local
bash fusion.sh check --campus --output /tmp/fusion-local
```

Pour la comparaison avec Linux, lancer les commandes suivantes en tant qu'utilisateur ordinaire. Le script demande sudo uniquement pour les paquets Ubuntu manquants. Il vérifie les empreintes des outils de démarrage et les signatures des paquets Alpine. L'image est construite dans `~/.local/share/network-labs-fusion` ou dans le dossier de données XDG. Une connexion est nécessaire pour construire l'image. Si vous utilisiez la première version de Fusion, relancez `setup` pour mettre à jour le protocole de démarrage de la VM.

```bash
bash fusion.sh setup
bash fusion.sh gui --campus
```

1. Les premières mesures sont calculées localement. Elles utilisent les ACL de V1 sur le routeur du simulateur V2.
2. **Comparer avec Linux** démarre une VM éphémère, installe les mêmes règles dans Linux et répète la série de tests. La VM s'arrête après les mesures. **Inverser le sens** refait le test local dans l'autre direction.
3. Cliquer sur une ligne montre le trajet, les compteurs et la décision. **Exporter le rapport** écrit le JSON et, après un test Linux, la capture Ethernet du ou des liens du routeur.
4. **Atelier** donne accès aux consoles et à la topologie V2. Modifier le projet puis cliquer sur **Fusion / Comparer** pour tester une nouvelle copie. Les commandes de l'atelier restent simulées. Changer une configuration n'agit jamais sur une VM déjà lancée.

Le mode graphique local seul demande `python3-tk`. L'atelier V1 complet conserve son installation indépendante, décrite dans [README.md](README.md). Le [simulateur V2](v2/README.md) conserve les sept exemples. Le lanceur Fusion utilise les deux arbres sources du dépôt.

## Automatiser

```bash
bash fusion.sh compare --wan --output /tmp/fusion-wan
bash fusion.sh compare --wan --routing static --source PC2 --target PC1 --output /tmp/fusion-wan-static
bash fusion.sh compare --campus --output /tmp/fusion-campus
bash fusion.sh compare --trunk --output /tmp/fusion-trunk
bash fusion.sh compare --output /tmp/fusion-linux
bash fusion.sh compare v2/labs/02-deux-reseaux.netlab --source PC2 --target PC1 --output /tmp/fusion-inverse
PYTHONPATH=.:v2 FUSION_NATIVE=1 python3 -m unittest fusion.test_fusion fusion.test_wan fusion.test_web fusion.test_firewall fusion.test_services -v
(cd v2 && python3 -m unittest discover -s tests -q)
python3 -m unittest tests.test_acl tests.test_guest_firewall -q
```

Les commandes CLI renvoient un code non nul en cas d'écart, de topologie incompatible ou d'échec de démarrage. Le JSON est sur stdout, l'avancement sur stderr. Utiliser des dossiers distincts pour chaque export. Un rapport local ne produit pas de PCAP. Le workflow manuel `Fusion` lance les tests et reconstruit l'image sur Ubuntu.

## Ce qui est mesuré

- `fusion/runner.py` recharge les adresses, MAC, ports, liens et configurations IOS du fichier en mémoire. Dans Studio et avec la commande `compare --campus`, SW1 et chaque PC utilisent une VM dédiée. Les autres scénarios gardent leurs postes et switchs simulés. La première série de quatre requêtes remplit les caches ARP. Son résultat reste dans `cold_replies`. La série suivante donne la référence.
- `fusion/policy.py` réutilise le modèle ACL et la vérification du pare-feu de V1. Pour chaque phase, le programme autorise, bloque puis autorise à nouveau le flux ICMP choisi. Une panne de liaison échoue dès la référence. Pour conclure à un blocage, quatre requêtes doivent atteindre la règle, aucune ne doit atteindre la cible et aucune réponse ne doit revenir.
- `fusion/guest.py` relie les ports du routeur à une ou deux interfaces virtio sur des paires de sockets privées. Aucune interface hôte, aucun pont externe et aucun accès Internet dans la VM. Le processus utilise 1 vCPU et une allocation de 352 Mio de RAM. KVM est sélectionné si disponible, sinon QEMU utilise TCG.
- `fusion/wire.py` convertit les objets V2 en Ethernet II, ARP et ICMPv4 echo. Il vérifie les sommes de contrôle au retour. Le programme lit la chaîne FORWARD réellement installée et les compteurs Linux. [Exemple de rapport mesuré](evidence/report.json) et [capture Wireshark](evidence/router.pcap). Les intervalles `frame_range` commencent à zéro et excluent la borne supérieure.

- `fusion/trace.py` vérifie la séquence des passages ICMP, les adresses IP, la MAC du routeur, les tags et la diminution du TTL. Une requête refusée doit atteindre le point de filtrage et s'y arrêter. Pour chaque requête autorisée, le programme vérifie les deux sens du trajet.

## Périmètre

Dans l'exemple WAN sans FW1, chaque routeur a deux ports physiques actifs sans tag, un pour le LAN et un pour la liaison directe entre les routeurs. Seul un chemin de transit est pris en charge. Le test de coupure mesure le réapprentissage des routes. Il ne mesure pas le basculement sur un autre chemin.

Les autres exemples acceptent un routeur sur des réseaux IPv4 directement connectés, des switches et au moins deux PC à IP fixe. Choisissez deux interfaces physiques sans tag ou un trunk avec 2 à 16 sous-interfaces actives et adressées, chacune avec un VLAN tagué distinct. Le port parent du trunk ne porte pas d'adresse IP. Les VLAN natifs et les doubles tags sont exclus. Si une troisième sous-interface possède un PC avec la passerelle et le masque correspondants, son premier PC sert de témoin. L'interface utilise les deux premiers PC. La CLI permet d'en choisir d'autres. Les règles du test sont temporaires et générées pour ce flux. Les fonctions de V1 hors de ce chemin conservent leur moteur d'origine.

Les topologies à plusieurs chemins et les pare-feu en mode routé restent à développer. Le scénario FW1 couvre ICMP et les deux services HTTP et DNS isolés. VXLAN reste dans le simulateur V2 et dans la feuille de route du mode hybride. Le transport des PC V2 ne gère pas encore les connexions TCP ou UDP arbitraires, DHCP, NAT, VXLAN ni les VM externes.

## Origine

Fusion a été développée à partir de Network-LABS `68c678f` (PR 27), sous licence GPL-3.0-or-later. Le constructeur d'image et la méthode QEMU sont adaptés de l'expérience Node Features à `d10ecc6`. Les correctifs Fusion couvrent aussi la sauvegarde immédiate des consignes, l'invalidation des MAC après retrait d'un membre VXLAN et les exemples de la roue Python V2. Voir [les mentions de tiers](THIRD_PARTY_NOTICES.md). Les images système sont construites localement.
