"""`show nve` and `show bridge-domain` on an IOS XE router, laid out as the CSR1000V prints
them (docs/FIDELITY.md gives the captures each layout comes from)."""

from __future__ import annotations

from ...cli.reply import fail
from ...devices.bridging import AGING, Remote
from ...net.packets import VXLAN_PORT
from .handlers import command

NVE_VNI = '{:<10} {:<10} {:<15} {:<10} {:<5} {:<5} {:<3} {:<25}'
NVE_PEER = '{:<10} {:<8} {:<4} {:<20} {:<10} {:<10} {:<4} {}'
PEERS = 'Interface  VNI      Type Peer-IP          Router-RMAC    eVNI     state flags UP time'
MAC_ROW = '   {:<4}{:<15}{:<8}{:<10}{:<5}{}'
WRAP = ' ' * 45  # where the second line of a VxLAN entry starts, under Pseudoport


def _nves(session):
    bridging = session.device.bridging
    return [bridging.nves[name] for name in sorted(bridging.nves, key=lambda n: int(n[3:]))]


def _up(nve) -> bool:
    return not nve.shutdown and nve.address is not None


@command
def show_nve_vni(session, parsed):
    bridging = session.device.bridging
    lines = [NVE_VNI.format('Interface', 'VNI', 'Multicast-group', 'VNI state', 'Mode', 'BD',
                            'cfg', 'vrf')]
    for nve in _nves(session):
        for vni in nve.members:
            domain = bridging.domain_of_vni(vni)
            state = 'Down' if not _up(nve) else 'Up' if domain else 'BD Down/Re'
            shown = 'N/A' if domain is None else domain.number
            lines.append(NVE_VNI.format(nve.name, vni, 'N/A', state, 'L2DP', shown, 'CLI', 'N/A'))
    return '\n'.join(lines)


@command
def show_nve_peers(session, parsed):
    lines = [PEERS]
    for nve in _nves(session):
        for vni, peers in nve.members.items():
            for peer in peers:
                lines.append(NVE_PEER.format(nve.name, vni, 'L2DP', str(peer), '----', '-', '--',
                                             '-/-'))
    return '\n'.join(lines)


@command
def show_nve_interface(session, parsed):
    name = parsed.args['name']
    if not name.startswith('nve'):
        return fail(session.marker(parsed.starts[-1]))
    nve = session.device.bridging.nves.get(name)
    if nve is None:
        return ''
    admin = 'Down' if nve.shutdown else 'Up'
    lines = [f'Interface: {name}, State: Admin {admin}, Oper {"Up" if _up(nve) else "Down"}, '
             'Encapsulation: Vxlan,',
             f'BGP host reachability: Disable, VxLAN dport: {VXLAN_PORT}',
             f'VNI number: L3CP 0 L2CP 0 L2DP {len(nve.members)}']
    if nve.source is not None:
        address = nve.address
        primary = 'primary: UNKNOWN vrf: 0' if address is None else f'primary:{address} vrf:0'
        lines.append(f'source-interface: {nve.source} ({primary})')
    return '\n'.join(lines)


@command
def show_bridge_domain(session, parsed):
    bridging = session.device.bridging
    wanted = parsed.args.get('domain')
    numbers = sorted(bridging.domains) if wanted is None else [wanted]
    blocks = [_domain(bridging, bridging.domains[n]) for n in numbers if n in bridging.domains]
    return '\n'.join(line for block in blocks for line in block)


def _domain(bridging, domain) -> list[str]:
    members = [f'    {port} service instance {number}' for port, number in domain.members]
    if domain.vni is not None:
        members.append(f'    vni {domain.vni}')
    lines = [f'Bridge-domain {domain.number} ({len(members)} ports in all)',
             f'{"State: UP":<29}Mac learning: Enabled',
             f'Aging-Timer: {AGING} second(s)',
             'Maximum address limit: 65536'] + members
    lines.append(MAC_ROW.format('AED', 'MAC address', 'Policy', 'Tag', 'Age', 'Pseudoport'))
    for mac, learned, left in bridging.table(domain):
        where = learned.where
        text = mac.cisco().upper()
        if isinstance(where, Remote):
            lines.append(MAC_ROW.format(0, text, 'forward', 'dynamic', left,
                                        f'{where.nve}.VNI{where.vni}, VxLAN '))
            lines.append(f'{WRAP}src: {where.source} dst: {where.peer}')
        else:
            lines.append(MAC_ROW.format(0, text, 'forward', 'dynamic', left, where.pseudoport))
    return lines + ['']
