"""What the simulation says about OSPF, in French: the routers' decisions, and each packet
as a capture lists it."""

from __future__ import annotations

from ..net import ospf as o

NOTES = {
    'ospf.adjacency': '{device} (OSPF {process}) : son voisin {neighbor} ({address}, sur '
                      '{interface}) passe de {old} à {new} : {reason}.',
    'ospf.dr': '{device} (OSPF {process}) élit les routeurs désignés de {interface} : DR '
               '{dr}, BDR {bdr}.',
    'ospf.mismatch': '{device} (OSPF {process}) ignore le Hello de {router} ({source}) sur '
                     '{interface} : {what} {theirs} chez lui, {mine} ici. Il faut le même '
                     'des deux côtés.',
    'ospf.wrong-area': '{device} (OSPF {process}) ignore le paquet de {source} sur '
                       '{interface} : il vient de l’area {area}, cette interface est dans '
                       'l’area {mine}.',
    'ospf.duplicate-id': '{device} (OSPF {process}) ignore le paquet de {source} sur '
                         '{interface} : il porte son propre router-id, {router}. Deux '
                         'routeurs ont le même.',
    'ospf.no-router-id': '{device} : le processus OSPF {process} ne démarre pas, faute de '
                         'router-id (ni router-id configuré, ni interface active avec une '
                         'adresse IP).',
    'ospf.spf': '{device} (OSPF {process}) calcule les plus courts chemins (SPF) : {routes} '
                'réseau(x) en sortent.',
    'ospf.originate': '{device} (OSPF {process}) annonce son LSA {kind} {id}, numéro de '
                      'séquence {seq}, à ses voisins.',
    'ospf.flush': '{device} (OSPF {process}) retire son LSA {kind} {id} : il l’envoie avec '
                  'l’âge maximal, 3600 s.',
}
# Decisions that end a packet's trip.
DROPS = frozenset({'ospf.mismatch', 'ospf.wrong-area', 'ospf.duplicate-id'})

LSA_NAMES = {o.ROUTER_LSA: 'router', o.NETWORK_LSA: 'network', o.SUMMARY_LSA: 'summary',
             o.ASBR_SUMMARY_LSA: 'summary ASBR', o.EXTERNAL_LSA: 'externe'}
MISMATCHES = {'mask': 'masque', 'hello': 'intervalle Hello', 'dead': 'intervalle Dead'}
FLAGS = ((o.INIT, 'I'), (o.MORE, 'M'), (o.MASTER, 'MS'))


def note_data(code: str, data: dict) -> dict:
    """DATA as the sentence of CODE words it."""
    if code == 'ospf.dr':
        data['dr'], data['bdr'] = _router(data['dr']), _router(data['bdr'])
    elif code == 'ospf.mismatch':
        data['what'] = MISMATCHES.get(data['what'], data['what'])
    elif code == 'ospf.wrong-area':
        data['area'], data['mine'] = int(data['area']), int(data['mine'])
    elif code in ('ospf.originate', 'ospf.flush'):
        data['kind'] = f'{LSA_NAMES.get(data["kind"], data["kind"])}'
        data['seq'] = f'0x{data["seq"]:08X}'
    return data


def summary(packet) -> str:
    """One line about an OSPF packet, after its IP addresses."""
    ospf = packet.payload
    body = ospf.body
    line = (f'OSPF {ospf.name} {packet.src} → {packet.dst}, routeur {ospf.router}, '
            f'area {int(ospf.area)}')
    if isinstance(body, o.Hello):
        line += f', DR {_router(body.dr)}, {len(body.neighbors)} voisin(s) vu(s)'
    elif isinstance(body, o.Dbd):
        flags = '/'.join(name for bit, name in FLAGS if body.flags & bit) or 'aucun drapeau'
        line += f', {flags}, {len(body.headers)} en-tête(s) de LSA'
    elif isinstance(body, o.Lsr):
        line += f', {len(body.keys)} LSA demandé(s)'
    elif isinstance(body, o.Lsu):
        line += f', {len(body.lsas)} LSA'
    else:
        line += f', {len(body.headers)} LSA acquitté(s)'
    return line


def details(ospf) -> list[str]:
    """The OSPF header and body, one field per line, as a capture lists them."""
    lines = ['OSPF', '  Version : 2', f'  Type : {ospf.type} ({ospf.name})',
             f'  Router ID : {ospf.router}', f'  Area : {ospf.area}']
    body = ospf.body
    if isinstance(body, o.Hello):
        lines += [f'  Masque : {body.mask}', f'  Intervalle Hello : {body.hello} s',
                  f'  Options : 0x{body.options:02x}', f'  Priorité : {body.priority}',
                  f'  Intervalle Dead : {body.dead} s', f'  DR : {body.dr}',
                  f'  BDR : {body.bdr}']
        lines += [f'  Voisin vu : {router}' for router in body.neighbors]
    elif isinstance(body, o.Dbd):
        flags = ', '.join(name for bit, name in FLAGS if body.flags & bit) or 'aucun'
        lines += [f'  MTU : {body.mtu}', f'  Options : 0x{body.options:02x}',
                  f'  Drapeaux : {flags}', f'  Numéro de séquence : {body.seq}']
        lines += [f'  En-tête : {_lsa(lsa)}' for lsa in body.headers]
    elif isinstance(body, o.Lsr):
        lines += [f'  Demande : LSA {LSA_NAMES.get(kind, kind)} {lsid}, de {router}'
                  for kind, lsid, router in body.keys]
    elif isinstance(body, o.Lsu):
        lines += [f'  LSA : {_lsa(lsa)}' for lsa in body.lsas]
    else:
        lines += [f'  Acquitté : {_lsa(lsa)}' for lsa in body.headers]
    return lines


def _lsa(lsa) -> str:
    return (f'{LSA_NAMES.get(lsa.type, lsa.type)} {lsa.id}, de {lsa.router}, séquence '
            f'0x{lsa.seq:08X}, âge {lsa.age} s')


def _router(address) -> str:
    return 'aucun' if not int(address) else str(address)
