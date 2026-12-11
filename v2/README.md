# Network LABS 2

Un simulateur de réseau pour apprendre : on pose des routeurs, des switches et
des PC, on les relie, on les configure comme les vrais (CLI Cisco IOS, invite de
commandes Windows) et on regarde les trames passer, une par une.

- **Fidèle** : les appareils répondent avec les mots des vrais. Les sources sont
  dans [docs/FIDELITY.md](docs/FIDELITY.md).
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

## Les labs d'exemple

Le dossier `labs/` contient des projets prêts à ouvrir (fichiers `.netlab`) :

| Fichier | Ce qu'on y apprend |
| --- | --- |
| `01-deux-pc.netlab` | Deux PC dans le même réseau : `ping`, `ipconfig`, `arp -a` |
| `02-deux-reseaux.netlab` | Un routeur entre deux réseaux : passerelle, `tracert`, `show ip route` |
| `03-vlans-et-routeur.netlab` | Deux VLAN routés par un seul port du routeur (router-on-a-stick) |
| `04-exercice-routeur.netlab` | Exercice : configurer le routeur pour que les deux PC se joignent |

Ils sont produits par `python tools/make_samples.py`, comme un élève les ferait :
équipements, câbles, puis commandes tapées dans les consoles.

## Tester

```bash
cd v2
python -m unittest discover -s tests
python tools/check_style.py
```

## Comment c'est construit

Voir [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) : les erreurs de la v1 et les
règles de la v2.
