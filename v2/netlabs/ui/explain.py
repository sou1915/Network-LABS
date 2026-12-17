"""What the simulation says about each frame and each device decision, in French.

The engine reports a frame on a cable (Hop) or a decision (Note, a code and values); this
module words them for the event list, and lists a frame's headers as a capture would.
"""

from __future__ import annotations

from ..engine.events import Hop, Note
from ..engine.scheduler import MILLISECOND
from ..net import packets as p
from ..net.dhcp import INFINITE, NO_ADDRESS, Dhcp
from ..net.dns import Dns
from ..net.ospf import Ospf
from ..net.packets import Arp, Icmp, Ipv4, Udp, Vxlan
from ..vendors.ios.names import SHORT
from . import explain_dns
from . import explain_ospf as ospf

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
    'ip.no-address': '{device} ignore un paquet pour {dst} : {interface} n’a pas d’adresse IP.',
    'ip.ttl-expired': '{device} jette le paquet pour {dst} : son TTL est épuisé.',
    'ip.loopback': '{device} jette le paquet pour {dst} : sa route passe par {interface}, une '
                   'interface loopback, qui ne mène nulle part.',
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
    # DHCP: the router's server
    'dhcp.received': '{device} reçoit un {message} de {client} sur {interface}.',
    'dhcp.no-pool': '{device} ignore la demande DHCP reçue sur {interface} : aucun pool pour '
                    'le réseau {network}.',
    'dhcp.ping': '{device} envoie un ping à {ip} avant de la proposer : personne ne doit '
                 'déjà l’utiliser.',
    'dhcp.conflict': '{device} : {ip} répond au ping, elle est déjà prise (conflit) ; il en '
                     'cherche une autre.',
    'dhcp.exhausted': '{device} n’a plus d’adresse libre dans le pool {pool} : il ne répond '
                      'pas.',
    'dhcp.sent': '{device} envoie un {message} à {client}{ip}.',
    'dhcp.released': '{device} reprend l’adresse {ip} : le client la rend (DHCPRELEASE).',
    'dhcp.expired': '{device} reprend l’adresse {ip} : son bail est fini.',
    # DHCP: the PC's client
    'dhcp.bound': '{device} prend l’adresse {ip}, donnée par le serveur DHCP {server}.',
    'dhcp.no-answer': '{device} n’a reçu aucune réponse DHCP : il réessaiera dans 5 minutes.',
    'dhcp.refused': '{device} : le serveur refuse l’adresse demandée (DHCPNAK) ; il '
                    'recommence.',
    'dhcp.lease-ended': '{device} : son bail DHCP est fini ; il perd son adresse et en '
                        'redemande une.',
    # NAT on the router
    'nat.out': '{device} remplace l’adresse source {local} par {translated} (NAT : le paquet '
               'sort par une interface « outside »).',
    'nat.in': '{device} remplace l’adresse de destination {translated} par {local} (NAT : '
              'le paquet entre par une interface « outside »).',
    'nat.exhausted': '{device} n’a plus d’adresse ni de port libre pour {local} ({pool}) : il '
                     'jette le paquet.',
    'nat.no-pool': '{device} jette le paquet : le pool NAT {pool} n’existe pas.',
    'nat.no-address': '{device} jette le paquet : {interface}, dont la règle NAT prend '
                      'l’adresse, n’en a pas.',
    # access lists on the router's interfaces
    'acl.deny': '{device} jette le paquet de {src} pour {dst} : la liste d’accès {acl}, '
                'appliquée à {interface} pour le trafic {direction}, le refuse.',
    # the FortiGate's firewall
    'fw.accept': '{device} ouvre une session pour {src} vers {dst} : la politique {policy} '
                 '({inbound} vers {outbound}) l’accepte{nat}. Les réponses suivront cette '
                 'session sans autre politique.',
    'fw.deny': '{device} jette le paquet de {src} pour {dst} : {why}.',
    'fw.local-deny': '{device} ne répond pas au ping pour {dst} : {why}.',
    # bridge domains and VXLAN on an IOS XE router
    'bridge.learn': '{device} apprend que {mac} est derrière {where} (bridge-domain {domain}).',
    'bridge.forward': '{device} connaît {dst} : il envoie la trame vers {where} seulement.',
    'bridge.flood': '{device} ne connaît pas {dst} : il envoie la trame partout dans le '
                    'bridge-domain {domain} ({ports}).',
    'bridge.broadcast': '{device} diffuse la trame dans le bridge-domain {domain} ({ports}).',
    'bridge.filter': '{device} garde la trame : sa destination est derrière {where}, d’où '
                     'elle vient.',
    'bridge.split-horizon': '{device} garde la trame venue d’un VTEP : sa destination est '
                            'derrière {where}, et ce qui vient d’un VTEP ne repart jamais '
                            'vers un VTEP.',
    'bridge.no-domain': '{device} jette la trame reçue sur {port} : sa service instance '
                        '{number} n’est dans aucun bridge-domain.',
    'vxlan.out': '{device} met la trame dans un paquet VXLAN (VNI {vni}) pour le VTEP {peer}, '
                 'depuis {src} (UDP 4789).',
    'vxlan.in': '{device} reçoit un paquet VXLAN du VTEP {peer} (VNI {vni}) : il en sort la '
                'trame, pour le bridge-domain {domain}.',
    'vxlan.down': '{device} jette la trame : son interface {nve} est arrêtée (shutdown).',
    'vxlan.no-source': '{device} jette la trame : {nve} n’a pas d’adresse de VTEP '
                       '(source-interface {interface} absente, arrêtée ou sans adresse IP).',
    'vxlan.not-source': '{device} ignore le paquet VXLAN pour {dst} : aucune de ses interfaces '
                        'nve n’a cette adresse.',
    'vxlan.unknown-vni': '{device} jette le paquet VXLAN de {src} : le VNI {vni} n’est ni '
                         'dans son interface nve ni dans un bridge-domain.',
    # the Internet node
    'internet.out': '{device} envoie le paquet pour {dst} sur le vrai Internet, depuis cet '
                    'ordinateur (TTL {ttl}).',
    'internet.out-as-echo': '{device} envoie la sonde UDP pour {dst} sur le vrai Internet '
                            'comme un ping, avec le même TTL ({ttl}) : cet ordinateur ne '
                            'sait pas envoyer celles de traceroute.',
    'internet.back': '{device} reçoit du vrai Internet la réponse de {source} pour {dst}, '
                     'en {rtt} ms.',
    'internet.private-source': '{device} jette le paquet : sa source {src} est une adresse '
                               'privée. Sur le routeur, le NAT doit la remplacer par une '
                               'adresse de {network}.',
    'internet.no-way-back': '{device} jette le paquet : sa source {src} n’est pas dans son '
                            'réseau {network}, la réponse ne saurait pas revenir.',
    'internet.not-public': '{device} jette le paquet : {dst} n’est pas une adresse publique '
                           'd’Internet.',
    'internet.not-relayed': '{device} jette le paquet pour {dst} : vers le vrai Internet, '
                            'seuls ping, traceroute et UDP (DNS…) passent.',
    'internet.datagram': '{device} envoie ce datagramme UDP au vrai {dst} (port {dport}), '
                         'depuis un socket de cet ordinateur.',
    'internet.offline': '{device} jette le paquet : cet ordinateur ne peut pas envoyer de '
                        'sonde sur le vrai Internet ({reason}).',
    'internet.busy': '{device} jette le paquet pour {dst} : trop de sondes ou de flux UDP '
                     'sont déjà en route sur le vrai Internet.',
    'internet.silent': '{device} : le vrai Internet n’a rien renvoyé pour {dst} en {seconds} '
                       's.',
    'internet.failed': '{device} n’a pas pu envoyer le paquet pour {dst} depuis cet '
                       'ordinateur ({reason}).',
    **ospf.NOTES,
}

# Decisions that end a frame's trip: the simulation marks the device with a red cross.
DROPS = frozenset({'arp.drop', 'arp.failed', 'ip.no-route', 'ip.not-mine', 'ip.no-address',
                   'ip.ttl-expired', 'switch.filter', 'switch.loop', 'switch.wrong-vlan',
                   'router.no-interface', 'nic.tagged', 'nic.not-mine', 'dhcp.no-pool',
                   'dhcp.exhausted', 'nat.exhausted', 'nat.no-pool', 'nat.no-address',
                   'internet.private-source', 'internet.no-way-back', 'internet.not-public',
                   'internet.not-relayed', 'internet.offline', 'internet.busy',
                   'internet.silent', 'internet.failed', 'ip.loopback', 'bridge.filter',
                   'bridge.no-domain', 'vxlan.down', 'vxlan.no-source', 'vxlan.not-source',
                   'vxlan.unknown-vni', 'acl.deny', 'fw.deny', 'fw.local-deny'}) | ospf.DROPS

UNREACHABLE = {p.UNREACHABLE_NET: 'réseau injoignable', p.UNREACHABLE_HOST: 'hôte injoignable',
               p.UNREACHABLE_PROTOCOL: 'protocole injoignable',
               p.UNREACHABLE_PORT: 'port injoignable',
               p.UNREACHABLE_ADMIN: 'communication interdite'}
ICMP_TYPES = {p.ICMP_ECHO_REPLY: 'réponse d’écho', p.ICMP_UNREACHABLE: 'destination injoignable',
              p.ICMP_ECHO_REQUEST: 'demande d’écho', p.ICMP_TIME_EXCEEDED: 'TTL dépassé'}
PROTOCOLS = p.IP_NAMES
UNREAD = 'que le labo transporte sans les lire'


def short(port: str) -> str:
    """GigabitEthernet0/1 as Gi0/1, as IOS abbreviates it; other names as they are."""
    for long, abbreviation in SHORT.items():
        if port.startswith(long) and port[len(long):][:1].isdigit():
            return abbreviation + port[len(long):]
    return port


def milliseconds(elapsed: int) -> str:
    """A lab duration in milliseconds, to the microsecond, with a decimal comma."""
    return f'{elapsed / MILLISECOND:.3f} ms'.replace('.', ',')


def _firewall(code: str, data: dict) -> dict:
    """The words a FortiGate's note needs: whether it translated, why it dropped."""
    if code == 'fw.accept':
        nat = data.get('nat')
        return {'nat': f' et remplace la source par {nat} (NAT)' if nat else ''}
    if code == 'fw.deny':
        policy = data['policy']
        return {'why': f'la politique {policy} le refuse' if policy else
                'aucune politique ne l’accepte (refus implicite, politique 0)'}
    if data['owner'] != data['interface']:
        return {'why': f'cette adresse est celle de {data["owner"]}, et le ping arrive par '
                       f'{data["interface"]}'}
    return {'why': f'{data["interface"]} n’a pas ping dans son allowaccess'}


def note_text(note: Note) -> str:
    data = dict(note.data)
    code = note.code
    if code == 'arp.reply' and data.get('proxy'):
        code = 'arp.proxy'
    if code in ('switch.flood', 'bridge.flood') and data['dst'].is_broadcast:
        code = code.replace('flood', 'broadcast')
    if code == 'bridge.filter' and data.get('vtep'):
        code = 'bridge.split-horizon'
    if code == 'ip.forward':
        data['via'] = f' via {data["next_hop"]}' if data.get('next_hop') else ''
    if code == 'acl.deny':
        data['direction'] = 'entrant' if data['direction'] == 'in' else 'sortant'
    if code == 'icmp.error':
        data['error'] = error_name(data['kind'], data['code'])
    if code.startswith('fw.'):
        data.update(_firewall(code, data))
    if code == 'dhcp.sent':
        data['ip'] = f' (adresse {data["ip"]})' if data.get('ip') else ''
    if code.startswith('ospf.'):
        data = ospf.note_data(code, data)
    for key in ('port', 'interface', 'where'):
        if key in data:
            data[key] = short(data[key])
    if 'ports' in data:
        data['ports'] = ', '.join(short(port) for port in data['ports']) or 'aucun'
    for key in ('mac', 'dst', 'client'):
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
    if not isinstance(packet, Ipv4):
        return f'{tag}{p.protocol_name(frame)} : {packet.size} octets {UNREAD}'
    body = packet.payload
    route = f'{packet.src} → {packet.dst}'
    if isinstance(body, Ospf):
        return tag + ospf.summary(packet)
    if isinstance(body, Icmp):
        if body.is_error:
            return f'{tag}{error_name(body.type, body.code).capitalize()} : {route}'
        name = ICMP_TYPES.get(body.type, f'ICMP type {body.type}').capitalize()
        return f'{tag}{name} {route}, TTL {packet.ttl}, séquence {body.seq}'
    if not isinstance(body, Udp):
        ports = p.transport_ports(packet)
        if ports is not None:
            route = f'{packet.src}:{ports[0]} → {packet.dst}:{ports[1]}'
        return f'{tag}{p.protocol_name(frame)} {route}, TTL {packet.ttl}'
    if isinstance(body.payload, Dhcp):
        message = body.payload
        offered = f', adresse {message.yiaddr}' if message.yiaddr != NO_ADDRESS else ''
        return f'{tag}{message.name} {route}{offered}, transaction 0x{message.xid:08x}'
    if isinstance(body.payload, Vxlan):
        return f'{tag}VXLAN {route}, VNI {body.payload.vni} : {summary(body.payload.frame)}'
    if isinstance(body.payload, Dns):
        return tag + explain_dns.summary(body.payload, route)
    return f'{tag}UDP {packet.src}:{body.sport} → {packet.dst}:{body.dport}, TTL {packet.ttl}'


def details(frame: p.Frame) -> str:
    """FRAME's headers, one field per line, as a capture lists them."""
    return '\n'.join(_frame(frame) + [f'Taille sur le câble : {frame.size} octets'])


def _frame(frame: p.Frame) -> list[str]:
    dst = frame.dst.colon() + (' (diffusion)' if frame.dst.is_broadcast else '')
    lines = ['Ethernet II', f'  Destination : {dst}', f'  Source : {frame.src.colon()}']
    if frame.vlan is not None:
        lines.append(f'  Étiquette 802.1Q : VLAN {frame.vlan}')
    packet = frame.payload
    if frame.ethertype <= p.LARGEST_LENGTH:
        lines.append(f'  Longueur : {frame.ethertype} (IEEE 802.3)')
    else:
        name = p.ETHER_NAMES.get(frame.ethertype, 'inconnu')
        lines.append(f'  Type : 0x{frame.ethertype:04x} ({name})')
    if isinstance(packet, Arp):
        return lines + _arp(packet)
    if isinstance(packet, Ipv4):
        return lines + _ipv4(packet)
    return lines + [f'  Données : {packet.size} octets {UNREAD}']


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
    elif isinstance(body, Ospf):
        lines += ospf.details(body)
    elif isinstance(body, Udp):
        lines += ['UDP', f'  Port source : {body.sport}', f'  Port destination : {body.dport}',
                  f'  Données : {body.data} octets']
        if isinstance(body.payload, Dhcp):
            lines += _dhcp(body.payload)
        elif isinstance(body.payload, Dns):
            lines += explain_dns.details(body.payload)
        elif isinstance(body.payload, Vxlan):  # then the frame it carries, headers and all
            lines += ['VXLAN', f'  VNI : {body.payload.vni}'] + _frame(body.payload.frame)
    else:
        lines.append(protocol)
        ports = p.transport_ports(packet)
        if ports is not None:
            lines += [f'  Port source : {ports[0]}', f'  Port destination : {ports[1]}']
        lines.append(f'  Données : {body.size} octets {UNREAD}')
    return lines


def _dhcp(message: Dhcp) -> list[str]:
    """The fields a DHCP message fills, then its options, as a capture lists them."""
    lines = ['DHCP', f'  Type de message : {message.name} ({message.kind})',
             f'  Transaction : 0x{message.xid:08x}',
             f'  Réponse en diffusion demandée : {"oui" if message.broadcast else "non"}']
    fields = (('Adresse du client', message.ciaddr), ('Adresse donnée', message.yiaddr),
              ('Adresse du relais', message.giaddr))
    lines += [f'  {label} : {value}' for label, value in fields if value != NO_ADDRESS]
    lines.append(f'  Adresse MAC du client : {message.chaddr.colon()}')
    options = (('Nom d’hôte', message.hostname), ('Adresse demandée', message.requested),
               ('Serveur DHCP', message.server_id), ('Masque', message.mask),
               ('Passerelle', ', '.join(map(str, message.routers))),
               ('Serveurs DNS', ', '.join(map(str, message.dns))),
               ('Nom de domaine', message.domain))
    lines += [f'  {label} : {value}' for label, value in options if value]
    if message.lease is not None:
        lease = 'infini' if message.lease == INFINITE else f'{message.lease} s'
        lines.append(f'  Durée du bail : {lease}')
    return lines


def protocol_of(event) -> str | None:
    """ARP, ICMP, OSPF, DHCP, VXLAN or UDP for a frame or a decision about one; None
    otherwise."""
    if isinstance(event, Hop):
        return p.protocol_name(event.frame)
    family = event.code.split('.')[0]
    return {'arp': 'ARP', 'icmp': 'ICMP', 'dhcp': 'DHCP', 'vxlan': 'VXLAN', 'dns': 'DNS',
            'ospf': 'OSPF'}.get(family)
