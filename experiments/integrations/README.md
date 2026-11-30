# Atelier des intégrations réseau

Dans la copie expérimentale, ouvrir **⚙ → Atelier expérimental…** depuis la topologie. Le menu lance un serveur web local dans le processus du bureau. Pour sélectionner un switch, on peut aussi lancer l’atelier depuis le terminal, à la racine du dépôt. Un seul serveur d’atelier peut écouter sur ce poste à la fois.

## Préparer le poste

Linux, Python 3.12+, sysrepo 3.7, libyang 3, les commandes `sysrepoctl`, `sysrepocfg`, `ip`, `bridge`, `wg` et Docker Compose pour le bureau RDP. Sur Debian 13, les outils sysrepo utilisés pour cette expérience sont disponibles dans trixie-backports. Le compte de l’atelier doit pouvoir utiliser l’installation sysrepo du poste (groupe sysrepo pour les paquets Debian). Chaque dossier d’état a son propre dépôt YANG et sa propre mémoire partagée.

```sh
export NL_INTEGRATION_STATE="$HOME/.local/state/network-labs-integrations"
python3 -m experiments.integrations init
python3 -m experiments.integrations serve
```

L’atelier écoute sur `http://127.0.0.1:48280/`. Avec la passerelle Compose, ouvrir `http://127.0.0.1:48282/` pour inclure le bureau Windows dans la page. Utiliser sur un poste de lab mono-utilisateur. Le serveur d’atelier reste local. Les changements du réseau de l’hôte passent par un terminal autorisé.

## VLAN partagé entre web et CLI

Le modèle YANG accepte les VLAN 1 à 4094. La configuration demandée est dans le datastore **startup**, conservé entre deux sessions. La valeur observée vient du bridge du switch via l’agent Firecracker ou le namespace Linux d’un switch OCI. Les deux interfaces utilisent le même réconciliateur. Avec un guest indisponible, la demande reste enregistrée et `sync` retente l’application. Écrire directement dans sysrepo demande aussi un `sync`.

Préparer un switch avec filtrage VLAN déjà actif, `eth0` et `eth1` en accès VLAN 10 sur `br0`. L’expérience prend en charge uniquement `eth1` de ce switch. Utiliser un lab jetable et repasser par l’atelier pour modifier ce port. Le manifeste de démarrage du lab continue à appartenir au gestionnaire Network LABS.

```sh
export NL_SWITCH_VSOCK=/chemin/du/lab/SW1/guest.vsock
python3 -m experiments.integrations switchport access vlan 20
python3 -m experiments.integrations show
python3 -m experiments.integrations sync
```

Le compte doit avoir accès au socket de l’agent. Pour le backend namespace, utiliser `--netns NOM` avant la sous-commande, pour le serveur web **et** pour le CLI. Ce backend demande les droits réseau dans le namespace choisi. Un VLAN différent sur chaque port doit interrompre le ping entre les deux postes, le retour au VLAN 10 doit le rétablir.

## Prolonger un lien Ethernet entre deux sites

Brancher le port externe Network LABS en mode **bridge** sur un bridge dédié (par exemple `nlbr0`). Sur le second hôte Linux, raccorder le réseau virtuel de la VM au bridge choisi. Une VM passerelle Linux dotée d’une interface sur le réseau de la VM Windows peut aussi héberger ce second site. Les deux points de terminaison doivent se joindre en IPv4/UDP, sur le même numéro de port.

1. Sur chaque hôte, lancer `python3 -m experiments.integrations tunnel key`. Échanger les **clés publiques**. Le secret reste local en mode 0600.
2. Dans **Tunnel Ethernet**, sélectionner A sur un hôte et B sur l’autre. Renseigner le bridge local, l’IPv4 extérieure de l’autre hôte, son port et sa clé publique. Enregistrer. En CLI, la commande équivalente est `tunnel configure A nlbr0 IP_DISTANTE CLE_PUBLIQUE_DISTANTE --port 51820`.
3. Démarrer sur chaque hôte avec `sudo python3 -m experiments.integrations --state "$NL_INTEGRATION_STATE" tunnel up`. La carte de l’atelier indique les interfaces présentes. La lecture du dernier handshake requiert les droits WireGuard.
4. Terminer avec `sudo python3 -m experiments.integrations --state "$NL_INTEGRATION_STATE" tunnel down` sur chaque hôte, avant d’arrêter le lab.

Ce prototype gère une paire par namespace. Il réserve `nl-wg`, `nl-gre` et les deux adresses internes `10.203.0.1/32` et `10.203.0.2/32`. Prévoir un underlay MTU 1500 et une MTU de 1360 au plus sur les endpoints de test pour les trames encapsulées. Les deux côtés doivent préserver les VLAN concernés si leurs bridges filtrent les tags.

## Bureau Windows via Guacamole

Sur une VM Windows disponible, activer RDP avec NLA. Choisir un nom DNS que le conteneur guacd peut résoudre et qui correspond au certificat RDP. L’autorité qui a signé ce certificat doit être approuvée par guacd.

```sh
python3 -m experiments.integrations rdp windows.lab.example --login operator
docker compose -f experiments/integrations/compose.yaml up -d
```

La commande affiche le mot de passe Guacamole généré une fois. La relancer remplace le profil et renouvelle ce mot de passe. Dans **Bureau Windows**, ouvrir une session Guacamole puis fournir les identifiants Windows lors de la connexion RDP. Le fichier XML conserve le hachage du mot de passe Guacamole. Le serveur RDP et la licence Windows sont fournis par l’utilisateur. Pour arrêter les conteneurs, utiliser `docker compose -f experiments/integrations/compose.yaml down`.

## Validation

```sh
python3 -m unittest experiments.integrations.test_integrations -v
sudo python3 -m experiments.integrations.native_smoke
```

Le second test a tourné dans un noyau Debian 6.12.117 démarré sous QEMU/TCG, avec deux endpoints et de vrais namespaces Linux. Il vérifie la perte et le retour du ping après changement de VLAN dans sysrepo, puis un handshake WireGuard aux deux extrémités et le transit de trames 802.1Q. Il coupe et rétablit GRETAP pour vérifier que la livraison dépend du tunnel. Le chemin Firecracker/vsock de cette nouvelle intégration reste à exercer sur KVM.

Le formulaire web et le CLI ont été exercés dans Chromium contre sysrepo 3.7.11. L’application officielle Apache Guacamole 1.6.0 a également servi sa page de connexion intégrée via Caddy. Son API a authentifié le compte généré et listé le profil RDP. La session graphique de bout en bout demande encore une cible Windows joignable.

### Captures

Les deux premières images montrent les réponses HTML servies pendant le test réseau dans la VM, rendues ensuite dans Chromium. La troisième montre la page Guacamole servie par Tomcat et intégrée dans l’atelier.

- [VLAN demandé et observé dans le switch](evidence/vlan.png)
- [Tunnel actif avec le handshake du pair](evidence/tunnel.png)
- [Connexion à Apache Guacamole](evidence/guacamole.png)
