# Campus · Exercice VLAN sur Ubuntu

Une sonde ICMP part du SVI Vlan10 de CapeOS Bolt (192.0.2.2), traverse le trunk
802.1Q de SW1, puis son port d'accès eth1, jusqu'à PC1 (192.0.2.1).
Le même PC passe du VLAN 10 au VLAN 20 puis revient au VLAN 10. Les résultats
attendus sont une réponse, zéro réponse, puis une réponse. Le switch utilise
le même adaptateur de port Linux que l'atelier YANG de Network-LABS.

Depuis le dossier extrait, sous Ubuntu 24.04+ :

```bash
bash campus.sh reference
```

Le banc de référence demande sudo pour créer trois namespaces temporaires. Git
récupère le code CapeOS épinglé. Bolt lit la configuration du pair et son moteur
L2 installe le bridge, le trunk et le SVI dans Linux. L'adaptateur de référence
applique l'adresse produite par le générateur FRR. PC1 est un namespace Linux.
Ce mode permet de vérifier le trafic et le correcteur sur une machine sans KVM.

```bash
bash campus.sh setup && bash campus.sh run
```

Le parcours complet exige Ubuntu x86_64 avec /dev/kvm, /dev/net/tun, Docker
Engine local et Internet au premier lancement. Le setup construit le VMM Tarit
et prépare son image Ubuntu selon la procédure amont, puis récupère CapeOS Bolt
0.11.2. Le VMM prend un snapshot d'un PC de 256 Mio et 1 vCPU sur un disque
privé. Un second processus restaure ce snapshot avec un overlay et un TAP, vérifie
le même identifiant de démarrage et applique l'adresse par l'agent invité.
CapeOS utilise son image officielle avec son service FRR et une configuration de
switch. La gestion Docker reste sur un réseau interne propre à l'exercice.
Ce scénario restaure une VM par exécution. Le dimensionnement d'un pool reste
une expérience séparée. SW1 est un bridge Linux dans un namespace dans les deux modes.

Les trois propriétés portent sur les compteurs mesurés par ping. Le JsonParser
amont de NetAgentBench évalue chaque propriété. Une erreur de commande ou une
sortie incomplète interrompt l'expérience. Tout résultat garde le mode, les
sorties ICMP et, en mode Tarit, les mesures de démarrage et de restauration.
L'agent IA de NetAgentBench n'est pas nécessaire.

`bash campus.sh doctor` vérifie la présence des prérequis locaux du parcours
complet. La dernière ligne de chaque exécution indique le rapport HTML (à ouvrir
avec Firefox) et `result.json` se trouve à côté. Les rapports de chaque tentative
sont conservés sous `${XDG_STATE_HOME:-~/.local/state}/network-labs-campus`.
Codes de sortie : 0 pour trois propriétés validées, 1 pour une divergence, 2
pour une exécution incomplète. Les ressources réseau et VM sont temporaires.

Sources : [CapeOS Bolt](https://gitlab.com/networkdoodles/capeos/-/tree/a61c43c02eebefdaf0dec82ad8e41a44d4a16e37),
[protocole VMM Tarit](https://github.com/instavm/tarit/blob/18a8e9dfdeaf00492d1462475f805fe48abc24dd/vmm/docs/INTEGRATION.md),
[parseur NetAgentBench](https://github.com/twabi/NetAgentBench/blob/a65080674f4ce259409b47b057a347efc6a5ca09/src/benchmark/evaluator/parsers.py).

Le workflow manuel GitHub Actions **Campus VLAN · CapeOS and Tarit** exécute
le parcours KVM sur Ubuntu 24.04 et conserve le rapport sous `campus-native`.

[Rapport de référence](evidence/index.html) · [Sorties ICMP mesurées](evidence/result.json)
· [Capture du rapport](evidence/reference.png). Ce passage a été exécuté sur un noyau
Linux 6.12 sous QEMU en émulation logicielle. Le résultat du mode Tarit se mesure
séparément avec `bash campus.sh run`.
