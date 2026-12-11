"""What the lab's windows say, in French.

Errors come from the layers below as a code and values (LabError, ProjectError); this
module words them. What a device prints is not here: it is in its system's text.py.
"""

from __future__ import annotations

ERRORS = {
    # changes the lab refuses
    'unknown-model': 'Modèle inconnu : « {model} ».',
    'name-taken': 'Le nom « {name} » est déjà pris.',
    'name-empty': 'Un équipement doit avoir un nom.',
    'same-device': 'Un câble relie deux équipements différents.',
    'port-taken': 'Le port {port} de {device} a déjà un câble.',
    'mac-taken': '« {name} » : ses adresses MAC sont déjà utilisées dans le labo.',
    'mac-count': '« {name} » : ce modèle a {count} adresses MAC.',
    # a project file that cannot be opened
    'unreadable': 'Impossible de lire le fichier « {path} ».',
    'not-a-project': 'Ce fichier n’est pas un projet Network LABS 2.',
    'bad-json': 'Le fichier est abîmé (JSON invalide à la ligne {line}).',
    'too-new': 'Ce projet vient d’une version plus récente de Network LABS (format {version}).',
    'bad-field': 'Le fichier est abîmé : « {field} » doit être une liste.',
    'bad-device': 'Équipement n° {number} : la valeur « {field} » manque ou n’est pas valable.',
    'bad-macs': '« {name} » : adresses MAC illisibles.',
    'bad-language': '« {name} » : langue de Windows inconnue (« {language} »).',
    'bad-vlans': '« {name} » : liste de VLAN illisible.',
    'bad-pc-address': '« {name} » : adresse IPv4, passerelle ou serveur DNS impossible.',
    'bad-link': 'Câble n° {number} : il faut un équipement et un port à chaque bout.',
    'link-device': 'Câble n° {number} : l’équipement « {name} » n’existe pas.',
    'link-port': 'Câble n° {number} : « {name} » n’a pas de port « {port} ».',
    'bad-ios': '« {name} » : configuration IOS illisible.',
}

REFUSED = '« {name} » : IOS a refusé la ligne « {line} » en démarrant.'


def error_text(error) -> str:
    """The French sentence for a LabError or a ProjectError."""
    return ERRORS[error.code].format(**error.data)
