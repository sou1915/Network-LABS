# Atelier pare-feu et routage

Six VM Linux x86_64 communiquent sur cinq câbles Ethernet privés. Chaque VM possède son noyau Alpine, un vCPU et sa propre mémoire. FW1 et R2 reçoivent 384 Mio chacun, les deux clients, le switch et le serveur 352 Mio chacun. QEMU utilise KVM si disponible et TCG sur un hôte sans KVM. L’atelier démarre séparément du studio Firecracker.

| Équipement | Fonction dans cet atelier |
|---|---|
| PC10 et PC20 | Deux clients TLS, respectivement en VLAN 10 et 20 |
| SW1 | Bridge Linux avec ports d’accès et trunk 802.1Q vers FW1 |
| FW1 | Sous-interfaces VLAN, filtrage IPv4 stateful, DNS local, export BGP et passerelle IKEv2 |
| R2 | Pair eBGP dans l’AS 65002 et seconde passerelle IKEv2 |
| SRV1 | Serveur HTTPS sur 172.16.0.10 dans la DMZ |

## Lancer sur Ubuntu x86_64

Depuis le dossier du projet, exécuter les deux commandes suivantes. Le premier lancement télécharge QEMU si besoin et les paquets signés d’Alpine 3.22. Prévoir environ 3 Gio de RAM disponible. Les VM utilisent des paires de sockets privées. La machine hôte garde ses interfaces et ses routes.

```bash
bash node-features.sh setup
bash node-features.sh web
```

Ouvrir **http://127.0.0.1:8793** après l’affichage de l’adresse. La carte et le catalogue permettent de sélectionner chacun des six équipements. L’inspecteur présente sa mémoire et ses voisins. Le tableau **Tests de trafic** ouvre la sortie du client, du switch, du pare-feu ou du routeur dans la console. Les résultats portent l’heure du dernier test.

Sélectionner **FW1**, modifier un réglage puis cliquer sur **Appliquer et tester**. Les modifications en attente restent visibles pendant un test ou une mise à jour depuis le CLI. **Annuler** rétablit les réglages actifs. **Enregistrer** écrit les réglages vérifiés. Utiliser Ctrl+C pour arrêter les VM puis relancer la commande web pour les restaurer. Les clés de tunnel et le certificat TLS du serveur sont éphémères.

Le CLI pilote le même atelier en cours d’exécution. Dans un deuxième terminal du dossier du projet, par exemple :

```bash
bash node-features.sh show
bash node-features.sh apply --acl allow --export both
bash node-features.sh apply --dns allow --vpn down
bash node-features.sh verify
bash node-features.sh save
```

## Inspecter les captures

Ouvrir **Captures** dans la barre d’outils. **Trunk 802.1Q** montre les trames entre SW1 et FW1 pendant les deux connexions HTTPS. Sélectionner **VLAN 20**, puis une trame pour lire son tag, ses ports et ses indicateurs TCP. Une règle de blocage laisse voir le SYN du client sans SYN/ACK correspondant. La règle d’autorisation laisse voir les deux sens.

**WAN IPsec** montre le lien FW1–R2 pendant les deux pings. Appliquer un changement de tunnel puis ouvrir cette vue pour comparer les compteurs ESP et ICMP avec la mesure précédente. Le sélecteur de test donne accès aux deux dernières vérifications réussies de la session. **Télécharger le PCAP** exporte toutes les trames de la fenêtre choisie, avec les horodatages et octets Ethernet d’origine. Le filtre de l’écran agit uniquement sur le tableau.

## Ce que vérifie le test

```bash
bash node-features.sh test
```

Le test démarre un atelier temporaire. Il vérifie la politique initiale, modifie les quatre réglages, enregistre, arrête les six processus et restaure la configuration dans six nouveaux noyaux. Il compare les identifiants de boot puis vérifie de nouveau le retour à la politique initiale.

| Réglage | Mesure |
|---|---|
| Accès HTTPS | Les deux clients se connectent au même serveur. PC10 reçoit HTTP 200. Pour PC20, on vérifie soit HTTP 200, soit le délai de connexion expiré. Le compteur de la règle correspondante doit augmenter pendant chaque sonde. Le certificat éphémère est accepté par le client de test. |
| Export BGP | Une prefix-list et une route-map de sortie sur FW1 règlent les annonces à R2. Le test lit l’état Established et les préfixes appris de ce voisin dans la table FRRouting de R2. Cette mesure concerne le plan de contrôle BGP. |
| DNS | PC10 interroge dnsmasq pour deux domaines .test. Le portail reste résolu. Le domaine games renvoie une adresse ou NXDOMAIN. La portée du filtrage est la résolution DNS locale. |
| IPsec | Deux pings entre les adresses protégées doivent aboutir. Le test compte les trames sur le lien WAN et lit la CHILD_SA strongSwan sur R2. Avec le tunnel, quatre paquets ESP transportent les deux requêtes et leurs deux réponses. Une fois désactivé, les quatre paquets ICMP en clair sont visibles. |

Les preuves de la dernière exécution locale se trouvent dans `$XDG_STATE_HOME/network-labs-node-features/evidence` (par défaut `~/.local/state/network-labs-node-features/evidence`). Le JSON contient les quatre états vérifiés. Les fichiers `{initial,changed,restored,returned}-{trunk,wan}-probe.pcap` couvrent chaque sonde. Les fichiers `initial-wan.pcap` et `restored-wan.pcap` couvrent le lien WAN sur toute la durée de chaque démarrage. Dans Wireshark, utiliser `vlan.id == 20 && tcp.port == 443` sur le trunk ou `esp || icmp` sur le WAN. Une exécution de référence est incluse dans [evidence](evidence/).

L’atelier utilise les fonctions standard de Linux, FRRouting et strongSwan. Les signatures IPS, la réputation cloud et les fonctions matérielles propres aux constructeurs demandent une validation sur un équipement ou une image constructeur autorisée. Le branchement d’une telle image au présent scénario reste à réaliser.
