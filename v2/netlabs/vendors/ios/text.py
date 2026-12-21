"""What the lab itself says on an IOS console: always in French, « Network LABS : » first.

The device's own words are in the command modules; these sentences are the lab's, for what
it does not simulate (docs/FIDELITY.md lists what is simulated and what is not).
"""

from __future__ import annotations

LAB = 'Network LABS : '
KINDS = {'router': 'routeur', 'switch': 'switch'}
LAB_TEXTS = {
    'not_simulated': '« {command} » existe sur un vrai {kind}, mais ce labo ne la simule pas.',
    'not_simulated_rest': 'ce labo ne simule pas « {command} ».',
    'help_more': 'le vrai {kind} propose aussi d’autres choix ici ; ce labo ne les simule pas.',
    'help_unknown': 'ce labo ne connaît pas la suite de cette commande.',
    'bad_pattern': 'ce labo ne comprend pas l’expression régulière « {pattern} ».',
    'dhcp_range': 'ce labo ne prend pas une plage à l’envers ({low} est plus haute que {high}).',
    'dhcp_mask': 'ce labo ne prend pas « {mask} » comme masque ; la réponse du vrai routeur '
                 'n’est pas connue.',
    'hostname': 'ce labo ne résout pas les noms (« {name} ») : tapez une adresse IP.',
    'dns_name': '« {name} » ne tient pas dans une question DNS (lettres sans accent, 63 '
                'caractères au plus entre deux points) ; la réponse du vrai routeur n’est '
                'pas connue.',
    'dns_word': '« {word} » n’est pas une commande. IOS le prendrait pour un nom de machine, '
                'mais il ne tient pas dans une question DNS (lettres sans accent, 63 '
                'caractères au plus entre deux points).',
    'telnet': 'ce labo ne simule pas telnet, qui ouvrirait ici une session vers {name}.',
    'name_servers': 'ce labo ne garde que {most} serveurs de noms ; la réponse du vrai '
                    'routeur n’est pas connue.',
    'acl_remark': 'ce labo ne prend pas une remarque de plus de {limit} caractères ; la '
                  'réponse du vrai routeur n’est pas connue.',
    'nat_mask': 'ce labo ne prend pas « {mask} » comme masque ; la réponse du vrai routeur '
                'n’est pas connue.',
    'nat_pool': 'ce labo ne prend pas ce pool : {start} doit venir avant {end}, dans le '
                'même réseau /{prefix} ; la réponse du vrai routeur n’est pas connue.',
    'nat_no_rule': 'aucune règle NAT n’utilise cette liste d’accès ; la réponse du vrai '
                   'routeur n’est pas connue.',
    'nat_static_twice': 'ce labo ne prend qu’une règle statique par adresse ({local} ou '
                        '{outer} en a déjà une) ; la réponse du vrai routeur n’est pas '
                        'connue.',
    'efp_clash': 'la service instance {other} de ce port prend déjà ces trames ; la réponse '
                 'du vrai routeur n’est pas connue.',
    'efp_rewrite': 'ce labo ne prend « rewrite ingress tag pop 1 symmetric » qu’après '
                   '« encapsulation dot1q » ; la réponse du vrai routeur n’est pas connue.',
    'efp_rewrite_first': 'ce labo ne change pas l’encapsulation tant que « rewrite ingress '
                         'tag pop 1 symmetric » est là ; la réponse du vrai routeur n’est pas '
                         'connue.',
    'bd_member': 'ce labo ne met dans un bridge-domain que les service instances d’un port ; '
                 'la réponse du vrai routeur n’est pas connue.',
    'bd_service_taken': 'la service instance {number} de {port} est déjà dans le '
                        'bridge-domain {domain} ; la réponse du vrai routeur n’est pas connue.',
    'bd_vni_taken': 'le VNI {vni} est déjà dans le bridge-domain {domain} ; la réponse du '
                    'vrai routeur n’est pas connue.',
    'bd_one_vni': 'ce labo ne met qu’un VNI par bridge-domain ({vni} y est déjà) ; la '
                  'réponse du vrai routeur n’est pas connue.',
    'nve_vni_taken': 'le VNI {vni} est déjà membre de {nve} ; la réponse du vrai routeur '
                     'n’est pas connue.',
    'nve_peer': 'ce labo ne prend pas {peer} comme VTEP ; la réponse du vrai routeur n’est '
                'pas connue.',
    'ospf_not_running': 'le processus OSPF {pid} ne tourne pas (il n’a pas de router-id) ; '
                        'ce que le vrai routeur affiche ici n’est pas connu.',
    'ospf_network_area': 'ce labo ne met pas « network {network} {wildcard} » dans deux areas '
                         '(il est déjà dans l’area {area}) ; la réponse du vrai routeur n’est '
                         'pas connue.',
}


def lab_line(key: str, **values) -> str:
    """One sentence of the lab, « Network LABS : » first."""
    if 'kind' in values:
        values['kind'] = KINDS[values['kind']]
    return LAB + LAB_TEXTS[key].format(**values)
