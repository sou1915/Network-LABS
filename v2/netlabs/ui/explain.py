"""What the simulation says about each frame and each device decision, in French.

The engine reports a frame on a cable (Hop) or a decision (Note, a code and values); this
module words them for the event list, and lists a frame's headers as a capture would.
"""

from __future__ import annotations

from ..engine.events import Hop, Note
from ..engine.scheduler import MILLISECOND
from ..net import packets as p
from ..net.packets import Arp, Icmp, Ipv4, Udp
from ..vendors.ios.names import SHORT

NOTES = {
    'arp.request': '{device} demande sur {interface} : qui a l’adresse {target} ? '
                   '(requête ARP envoyée à tous)',
    'arp.reply': '{device} répond à {to} : {ip}, c’est moi (réponse ARP).',
    'arp.proxy': '{device} répond à {to} à la place de {ip} (proxy ARP).',
    'arp.learn': '{device} note dans sa table ARP : {ip} est à {mac}.',
    'arp.drop': '{device} jette le paquet pour {dst} : l’adresse MAC de {target} est '
                'encore inconnue (une requête ARP est partie).',
    'arp.failed': '{device} n’a reçu aucune réponse ARP de {target} : il abandonne.',
    'ip.forward': '{device} transmet le paquet pour {dst} par {interface} '
                  '(route {network}{via}).',
    'ip.no-route': '{device} n’a aucune route vers {dst} : il jette le paquet.',
    'ip.not-mine': '{device} ignore un paquet pour {dst} : il n’est pas pour lui.',
    'ip.ttl-expired': '{device} jette le paquet pour {dst} : son TTL est épuisé.',
    'icmp.echo-reply': '{device} répond à la demande d’écho de {to}.',
    'icmp.error': '{device} prévient {to} : {error}.',
    'icmp.rate-limited': '{device} n’envoie pas d’erreur ICMP à {dst} : au plus une '
                         'toutes les 500 ms.',
    'switch.learn': '{device} apprend que {mac} est derrière {port} (VLAN {vlan}).',
    'switch.forward': '{device} connaît {dst} : il envoie la trame par {port} seulement.',
    'switch.flood': '{device} ne connaît pas {dst} : il envoie la trame sur les autres ports '
                    'du VLAN {vlan} ({ports}).',
    'switch.broadcast': '{device} diffuse la trame sur les autres ports du VLAN {vlan} '
                        '({ports}).',
    'switch.filter': '{device} garde la trame : sa destination est derrière {port}, le port '
                     'd’où elle vient.',
    'switch.loop': '{device} voit revenir une trame déjà transmise (boucle de câbles) : il '
                   'la jette.',
    'switch.wrong-vlan': '{device} jette une trame reçue sur {port} : ce port ne transporte '
                         'pas son VLAN.',
    'router.no-interface': '{device} jette une trame du VLAN {vlan} reçue sur {port} : '
                           'aucune sous-interface pour ce VLAN.',
    'nic.tagged': '{device} jette une trame étiquetée VLAN {vlan} : la carte réseau d’un PC '
                  'ne lit pas les étiquettes 802.1Q.',
    'nic.not-mine': '{device} ignore une trame pour {dst} : ce n’est pas son adresse MAC.',
    'port.up': '{device} : le port {port} passe actif.',
    'port.down': '{device} : le port {port} passe inactif.',
}

# Decisions that end a frame's trip: the simulation marks the device with a red cross.
DROPS = frozenset({'arp.drop', 'arp.failed', 'ip.no-route', 'ip.not-mine', 'ip.ttl-expired',
                   'switch.filter', 'switch.loop', 'switch.wrong-vlan', 'router.no-interface',
                   'nic.tagged', 'nic.not-mine'})

UNREACHABLE = {p.UNREACHABLE_NET: 'réseau injoignable', p.UNREACHABLE_HOST: 'hôte injoignable',
               p.UNREACHABLE_PROTOCOL: 'protocole injoignable',
               p.UNREACHABLE_PORT: 'port injoignable',
               p.UNREACHABLE_ADMIN: 'communication interdite'}
ICMP_TYPES = {p.ICMP_ECHO_REPLY: 'réponse d’écho', p.ICMP_UNREACHABLE: 'destination injoignable',
              p.ICMP_ECHO_REQUEST: 'demande d’écho', p.ICMP_TIME_EXCEEDED: 'TTL dépassé'}
PROTOCOLS = {p.PROTO_ICMP: 'ICMP', p.PROTO_TCP: 'TCP', p.PROTO_UDP: 'UDP'}


def short(port: str) -> str:
    """GigabitEthernet0/1 as Gi0/1, as IOS abbreviates it; other names as they are."""
    for long, abbreviation in SHORT.items():
        if port.startswith(long) and port[len(long):][:1].isdigit():
            return abbreviation + port[len(long):]
    return port


def milliseconds(elapsed: int) -> str:
    """A lab duration in milliseconds, to the microsecond, with a decimal comma."""
    return f'{elapsed / MILLISECOND:.3f} ms'.replace('.', ',')


def note_text(note: Note) -> str:
    data = dict(note.data)
    code = note.code
    if code == 'arp.reply' and data.get('proxy'):
        code = 'arp.proxy'
    if code == 'switch.flood' and data['dst'].is_broadcast:
        code = 'switch.broadcast'
    if code == 'ip.forward':
        data['via'] = f' via {data["next_hop"]}' if data.get('next_hop') else ''
    if code == 'icmp.error':
        data['error'] = error_name(data['kind'], data['code'])
    for key in ('port', 'interface'):
        if key in data:
            data[key] = short(data[key])
    if 'ports' in data:
        data['ports'] = ', '.join(short(port) for port in data['ports']) or 'aucun'
    for key in ('mac', 'dst'):
        if hasattr(data.get(key), 'colon'):
            data[key] = data[key].colon()
    return NOTES[code].format(device=note.device.name, **data)


def error_name(kind: int, code: int) -> str:
    if kind == p.ICMP_UNREACHABLE:
        return UNREACHABLE.get(code, f'destination injoignable (code {code})')
    return ICMP_TYPES.get(kind, f'ICMP type {kind}')


def where(hop: Hop) -> str:
    sender, receiver = hop.sender, hop.receiver
    return (f'{sender.device.name} {short(sender.name)} → '
            f'{receiver.device.name} {short(receiver.name)}')


def summary(frame: p.Frame) -> str:
    """One line about FRAME, as the Info column of a capture."""
    packet = frame.payload
    tag = f'[VLAN {frame.vlan}] ' if frame.vlan is not None else ''
    if isinstance(packet, Arp):
        if packet.op == p.ARP_REQUEST:
            return f'{tag}Qui a {packet.target_ip} ? Répondre à {packet.sender_ip}'
        return f'{tag}{packet.sender_ip} est à {packet.sender_mac.colon()}'
    body = packet.payload
    route = f'{packet.src} → {packet.dst}'
    if isinstance(body, Icmp):
        if body.is_error:
            return f'{tag}{error_name(body.type, body.code).capitalize()} : {route}'
        name = ICMP_TYPES.get(body.type, f'ICMP type {body.type}').capitalize()
        return f'{tag}{name} {route}, TTL {packet.ttl}, séquence {body.seq}'
    return f'{tag}UDP {packet.src}:{body.sport} → {packet.dst}:{body.dport}, TTL {packet.ttl}'


def details(frame: p.Frame) -> str:
    """FRAME's headers, one field per line, as a capture lists them."""
    dst = frame.dst.colon() + (' (diffusion)' if frame.dst.is_broadcast else '')
    lines = ['Ethernet II', f'  Destination : {dst}', f'  Source : {frame.src.colon()}']
    if frame.vlan is not None:
        lines.append(f'  Étiquette 802.1Q : VLAN {frame.vlan}')
    name = 'ARP' if frame.ethertype == p.ETHERTYPE_ARP else 'IPv4'
    lines.append(f'  Type : 0x{frame.ethertype:04x} ({name})')
    packet = frame.payload
    if isinstance(packet, Arp):
        lines += _arp(packet)
    else:
        lines += _ipv4(packet)
    lines.append(f'Taille sur le câble : {frame.size} octets')
    return '\n'.join(lines)


def _arp(arp: Arp) -> list[str]:
    operation = 'requête (1)' if arp.op == p.ARP_REQUEST else 'réponse (2)'
    return ['ARP', f'  Opération : {operation}',
            f'  MAC de l’émetteur : {arp.sender_mac.colon()}',
            f'  IP de l’émetteur : {arp.sender_ip}',
            f'  MAC cible : {arp.target_mac.colon()}', f'  IP cible : {arp.target_ip}']


def _ipv4(packet: Ipv4) -> list[str]:
    protocol = PROTOCOLS.get(packet.proto, str(packet.proto))
    lines = ['IPv4', f'  Source : {packet.src}', f'  Destination : {packet.dst}',
             f'  TTL : {packet.ttl}', f'  Protocole : {packet.proto} ({protocol})',
             f'  Identification : 0x{packet.ident:04x}']
    body = packet.payload
    if isinstance(body, Icmp):
        name = ICMP_TYPES.get(body.type, '')
        lines += ['ICMP', f'  Type : {body.type} ({name})', f'  Code : {body.code}']
        if body.quoted is not None:
            quoted = body.quoted
            lines.append(f'  Paquet en cause : {quoted.src} → {quoted.dst}, TTL {quoted.ttl}')
        else:
            lines += [f'  Identifiant : {body.ident}', f'  Séquence : {body.seq}',
                      f'  Données : {body.data} octets']
    elif isinstance(body, Udp):
        lines += ['UDP', f'  Port source : {body.sport}', f'  Port destination : {body.dport}',
                  f'  Données : {body.data} octets']
    return lines


def protocol_of(event) -> str | None:
    """ARP, ICMP or UDP for a frame or a decision about one; None when it is about neither."""
    if isinstance(event, Hop):
        return p.protocol_name(event.frame)
    family = event.code.split('.')[0]
    return {'arp': 'ARP', 'icmp': 'ICMP'}.get(family)
