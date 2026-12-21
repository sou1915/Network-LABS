"""What the lab says in a FortiGate's console, in French, after « Network LABS : »: what it
does not simulate, never words a FortiGate would not print (docs/FIDELITY.md)."""

LAB = 'Network LABS : '
TEXTS = {
    'real-path': '« {verb} {path} » existe sur un vrai FortiGate, mais ce labo ne la simule '
                 'pas.',
    'command': '{command} n’est pas encore simulé.',
    'get-router': 'get router {rest} n’est pas encore simulé : get router info routing-table '
                  'all l’est.',
    'in-table': '`{command}` n’est pas encore simulé dans cette table.',
    'get-in-entry': '`get` dans une entrée n’est pas encore simulé : `show` ou `show '
                    'full-configuration` montrent ses valeurs.',
    'new-interface': 'les interfaces VLAN, loopback et agrégées ne sont pas encore simulées : '
                     'seuls les ports existent.',
    'delete-port': 'les interfaces physiques ne se suppriment pas.',
    'in-use': '"{key}" est utilisé (une politique ou un groupe le nomme) : FortiOS refuse de '
              'le supprimer ; son message exact n’est pas encore vérifié.',
    'overlap': 'ce sous-réseau chevauche celui de {name}. FortiOS le refuse aussi ; son '
               'message exact n’est pas encore vérifié.',
    'flow-show': 'les noms de fonctions (func=, line=) ne sont pas simulés : debug flow écrit '
                 'id, trace_id et msg.',
    'session-filter': 'diagnose sys session list et clear sont simulés, pas encore filter.',
    'sniff-interface': '{name} : seuls les ports (port1...) et any sont simulés.',
    'sniff-filter': 'filtre non compris près de « {error} ».',
    'sniff-verbose': 'le contenu des paquets (verbose 2, 3, 5, 6) n’est pas encore écrit ; '
                     'seuls leurs en-têtes le sont.',
    'no-address': 'aucune adresse pour {target} (le message de FortiOS n’est pas encore '
                  'vérifié).',
    'dns-name': '« {name} » ne tient pas dans une question DNS (lettres sans accent, 63 '
                'caractères au plus entre deux points) ; la réponse de FortiOS n’est pas '
                'encore vérifiée.',
    'ping-source': 'la source choisie est notée, mais le labo envoie encore depuis l’adresse '
                   'de l’interface de sortie.',
}


def lab_line(key: str, **data) -> str:
    return LAB + TEXTS[key].format(**data)
