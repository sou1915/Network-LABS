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
}


def lab_line(key: str, **values) -> str:
    """One sentence of the lab, « Network LABS : » first."""
    if 'kind' in values:
        values['kind'] = KINDS[values['kind']]
    return LAB + LAB_TEXTS[key].format(**values)
