"""A FortiGate's decisions in words."""

from __future__ import annotations

NOTES = {
    'fw.accept': '{device} ouvre une session pour {src} vers {dst} : la politique {policy} '
                 '({inbound} vers {outbound}) l’accepte{nat}. Les réponses suivront cette '
                 'session sans autre politique.',
    'fw.deny': '{device} jette le paquet de {src} pour {dst} : {why}.',
    'fw.no-session': '{device} jette le segment TCP de {src} pour {dst} : il ne fait partie '
                     'd’aucune session, et seul un SYN peut en ouvrir une.',
    'fw.local-deny': '{device} ne répond pas {what} pour {dst} : {why}.',
}
DROPS = frozenset({'fw.deny', 'fw.no-session', 'fw.local-deny'})


def note_data(code: str, data: dict) -> dict:
    """The words a note needs: whether the FortiGate translated, why it dropped."""
    if code == 'fw.accept':
        nat = data.get('nat')
        return {'nat': f' et remplace la source par {nat} (NAT)' if nat else ''}
    if code == 'fw.deny':
        policy = data['policy']
        return {'why': f'la politique {policy} le refuse' if policy else
                'aucune politique ne l’accepte (refus implicite, politique 0)'}
    if code == 'fw.local-deny':
        return _local(data['service'], data['port'], data['interface'], data['owner'])
    return {}


def _local(service: str, port: int | None, interface: str, owner: str) -> dict:
    what = 'au ping' if port is None else f'au segment TCP (port {port})'
    if not service:
        why = 'il n’est d’aucune de ses connexions et n’en demande pas une à un service ' \
              'd’administration'
    elif owner != interface:
        why = f'cette adresse est celle de {owner}, et le paquet arrive par {interface}'
    else:
        why = f'{interface} n’a pas {service} dans son allowaccess'
    return {'what': what, 'why': why}
