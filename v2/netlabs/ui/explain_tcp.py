"""TCP in words: the Info line of a capture, a segment's fields, and a device's decisions."""

from __future__ import annotations

from ..net import packets as p
from ..net import wire_tcp

NOTES = {
    'tcp.connect': '{device} demande une connexion TCP à {dst}, port {port} : il envoie un SYN.',
    'tcp.open': '{device} : la connexion TCP avec {peer} (port {port}) est ouverte.',
    'tcp.again': '{device} n’a pas eu la réponse attendue de {dst} (port {port}) : il renvoie '
                 'son segment TCP.',
    'tcp.closed-port': '{device} refuse la connexion de {src} : aucun service n’écoute sur son '
                       'port {port} (il répond RST).',
    'tcp.not-simulated': '{device} ne répond pas à {src} : le labo ne simule pas encore son '
                         'service {service} (port {port}), qu’un vrai équipement offre.',
    'tcp.end': '{device} : la connexion TCP avec {peer} (port {port}) est finie : {why}.',
}
DROPS = frozenset({'tcp.not-simulated'})
ENDS = {'closed': 'les deux côtés l’ont fermée', 'refused': 'elle est refusée (RST)',
        'reset': 'l’autre côté l’a coupée (RST)', 'timeout': 'aucune réponse',
        'unreachable': 'un routeur répond que la destination est injoignable',
        'no-route': 'aucune route n’y mène', 'aborted': 'il l’a coupée lui-même'}
FLAGS = ((p.TCP_SYN, 'SYN'), (p.TCP_FIN, 'FIN'), (p.TCP_RST, 'RST'), (p.TCP_PSH, 'PSH'),
         (p.TCP_ACK, 'ACK'), (0x20, 'URG'), (0x40, 'ECE'), (0x80, 'CWR'))


def note_data(data: dict) -> dict:
    return data | {'why': ENDS[data['why']]} if 'why' in data else data


def flag_names(tcp: p.Tcp) -> str:
    return ', '.join(name for flag, name in FLAGS if tcp.flags & flag) or 'aucun'


def summary(packet: p.Ipv4) -> str:
    """« TCP 10.0.0.1:51000 → 10.0.0.2:23 [SYN], séquence 7, fenêtre 64240 »."""
    tcp = packet.payload
    text = (f'TCP {packet.src}:{tcp.sport} → {packet.dst}:{tcp.dport} [{flag_names(tcp)}], '
            f'séquence {tcp.seq}')
    if tcp.flags & p.TCP_ACK:
        text += f', acquitte {tcp.ack}'
    if tcp.data:
        text += f', {len(tcp.data)} octets'
    return text


def details(tcp: p.Tcp) -> list[str]:
    lines = ['TCP', f'  Port source : {tcp.sport}', f'  Port destination : {tcp.dport}',
             f'  Numéro de séquence : {tcp.seq}']
    if tcp.flags & p.TCP_ACK:
        lines.append(f'  Numéro d’acquittement : {tcp.ack}')
    lines += [f'  Drapeaux : {flag_names(tcp)}', f'  Fenêtre : {tcp.window}']
    lines += _options(tcp.options)
    return lines + [f'  Données : {len(tcp.data)} octets']


def _options(data: bytes) -> list[str]:
    options = wire_tcp.read_options(data)
    lines = []
    if options.mss is not None:
        lines.append(f'  Option MSS : {options.mss} octets')
    if options.scale is not None:
        lines.append(f'  Option échelle de fenêtre : × {1 << options.scale}')
    if options.sack:
        lines.append('  Option SACK permis')
    if options.stamp is not None:
        lines.append(f'  Option horodatage : {options.stamp[0]}, écho {options.stamp[1]}')
    return lines
