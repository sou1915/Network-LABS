"""`show ip ospf`, `show ip ospf border-routers` and `show ip protocols`, laid out as IOS
prints them (IOS 15 and IOS XE 17 differ in a few lines)."""

from __future__ import annotations

from ipaddress import IPv4Address

from ...devices.ospf.interface import LOOPBACK_TYPE
from ...devices.ospf.neighbor import FULL
from ...devices.ospf.spf import BACKBONE, ordered
from ...devices.routing import DISTANCE, OSPF
from ...engine.scheduler import SECOND
from ...net.ospf import ASBR_SUMMARY_LSA
from .ages import age, precise
from .handlers import command
from .ospf_common import NOT_RUNNING, TITLE, area_ids, dc_bitless, processes, role
from .states import interface_order
from .text import lab_line

NSF = '*** IP Routing is NSF aware ***'
FEATURES = (' Supports only single TOS(TOS0) routes', ' Supports opaque LSA',
            ' Supports Link-local Signaling (LLS)', ' Supports area transit capability',
            ' Supports NSSA (compatible with RFC 3101)')
PACING = (' LSA group pacing timer 240 secs', ' Interface flood pacing timer 33 msecs',
          ' Retransmission pacing timer 66 msecs')
APPLICATION = [  # IOS XE lists this protocol first
    'Routing Protocol is "application"',
    '  Sending updates every 0 seconds',
    '  Invalid after 0 seconds, hold down 0, flushed after 0',
    '  Outgoing update filter list for all interfaces is not set',
    '  Incoming update filter list for all interfaces is not set',
    '  Maximum path: 32',
    '  Routing for Networks:',
    '  Routing Information Sources:',
    '    Gateway         Distance      Last Update',
    '  Distance: (default is 4)',
    '',
]


# ---- show ip ospf ----

@command
def show_ip_ospf(session, parsed):
    lines = []
    for process in processes(session, parsed):
        if process.running:
            lines += _process(session, process)
        else:
            lines.append(NOT_RUNNING.format(pid=process.pid))
    return '\n'.join(lines)


def _process(session, process) -> list[str]:
    xe, now = session.system.xe, session.device.clock.now
    timers = process.timers
    lines = [f' Routing Process "ospf {process.pid}" with ID {process.router_id}',
             f' Start time: {precise(process.started - session.system.booted)}, '
             f'Time elapsed: {precise(now - process.started)}', *FEATURES]
    if xe:
        lines.append(' Supports Database Exchange Summary List Optimization (RFC 5243)')
    lines.append(' Event-log enabled, Maximum number of events: 1000, Mode: cyclic')
    if role(process):
        lines.append(f' {role(process)}')
    if process.is_asbr():
        lines.append(' Redistributing External Routes from,')
    lines += [' Router is not originating router-LSAs with maximum metric',
              f' Initial SPF schedule delay {timers.spf_start} msecs',
              f' Minimum hold time between two consecutive SPFs {timers.spf_hold} msecs',
              f' Maximum wait time between two consecutive SPFs {timers.spf_max} msecs',
              ' Incremental-SPF disabled']
    if timers.lsa_throttle:
        lines += [f' Initial LSA throttle delay {timers.lsa_start} msecs',
                  f' Minimum hold time for LSA throttle {timers.lsa_hold} msecs',
                  f' Maximum wait time for LSA throttle {timers.lsa_max} msecs']
    else:
        lines.append(f' Minimum LSA interval {timers.lsa_hold // 1000} secs')
    lines += [f' Minimum LSA arrival {timers.arrival} msecs', *PACING]
    if xe:
        lines.append(' EXCHANGE/LOADING adjacency limit: initial 300, process maximum 300')
    externals = process.externals.lsas()
    count = len(area_ids(process))
    lines += [f' Number of external LSA {len(externals)}. Checksum Sum '
              f'0x{process.externals.checksum_sum():06X}',
              ' Number of opaque AS LSA 0. Checksum Sum 0x000000',
              f' Number of DCbitless external and opaque AS LSA {dc_bitless(externals)}',
              ' Number of DoNotAge external and opaque AS LSA 0',
              f' Number of areas in this router is {count}. {count} normal 0 stub 0 nssa',
              ' Number of areas transit capable is 0', ' External flood list length 0',
              ' IETF NSF helper support enabled', ' Cisco NSF helper support enabled',
              f' Reference bandwidth unit is {process.config.reference} mbps']
    for area_id in area_ids(process):
        lines += _area(process, area_id, now)
    return lines + ['']


def _area(process, area_id: IPv4Address, now: int) -> list[str]:
    area = process.areas.get(area_id)
    text = process.config.area_text(area_id)
    if area_id == BACKBONE:  # with no full neighbour, IOS calls the backbone inactive
        full = area is not None and any(neighbor.state == FULL
                                        for iface in area.interfaces.values()
                                        for neighbor in iface.neighbors.values())
        text = f'BACKBONE({text})' + ('' if full else ' (Inactive)')
    members = [] if area is None else list(area.interfaces.values())
    loopbacks = sum(1 for iface in members if iface.kind == LOOPBACK_TYPE)
    count = f'{len(members)}' + (f' ({loopbacks} loopback)' if loopbacks else '')
    lsas = [] if area is None else area.db.lsas()
    total = 0 if area is None else area.db.checksum_sum()
    last = 'never' if area is None or area.last_spf is None else precise(now - area.last_spf)
    indication = sum(1 for lsa in lsas if lsa.type == ASBR_SUMMARY_LSA and lsa.id == lsa.router)
    return [f'    Area {text}', f'        Number of interfaces in this area is {count}',
            '\tArea has no authentication', f'\tSPF algorithm last executed {last} ago',
            f'\tSPF algorithm executed {0 if area is None else area.spf_runs} times',
            '\tArea ranges are',
            f'\tNumber of LSA {len(lsas)}. Checksum Sum 0x{total:06X}',
            '\tNumber of opaque link LSA 0. Checksum Sum 0x000000',
            f'\tNumber of DCbitless LSA {dc_bitless(lsas)}',
            f'\tNumber of indication LSA {indication}',
            '\tNumber of DoNotAge LSA 0', '\tFlood list length 0']


# ---- show ip ospf border-routers ----

@command
def show_ip_ospf_border_routers(session, parsed):
    lines = []
    for process in processes(session, parsed):
        if not process.running:
            lines.append(NOT_RUNNING.format(pid=process.pid))
            continue
        lines += ['', TITLE.format(rid=process.router_id, pid=process.pid), '', '',
                  '\t\tBase Topology (MTID 0)', '', 'Internal Router Routing Table',
                  'Codes: i - Intra-area route, I - Inter-area route', '']
        lines += _border_routers(process)
    return '\n'.join(lines)


def _border_routers(process) -> list[str]:
    """Each way to an area border or AS boundary router, one line a next hop."""
    rows = []
    for router in sorted(process.spf.routers, key=int):
        entries = sorted(process.spf.routers[router], key=lambda e: (int(e.area), e.inter))
        for entry in entries:
            if not (entry.abr or entry.asbr):
                continue
            kind = '/'.join(name for name, on in (('ABR', entry.abr), ('ASBR', entry.asbr))
                            if on)
            area = process.config.area_text(entry.area)
            for next_hop, name in ordered(entry.hops):
                rows.append(f'{"I" if entry.inter else "i"} {router} [{entry.cost}] via '
                            f'{next_hop}, {name}, {kind}, Area {area}, '
                            f'SPF {process.calculation.runs}')
    return rows


# ---- show ip protocols ----

@command
def show_ip_protocols(session, parsed):
    lines = [NSF, '']
    if session.system.xe:
        lines += APPLICATION
    for process in processes(session, parsed):
        lines += _protocol(session, process)
    return '\n'.join(lines)


def _protocol(session, process) -> list[str]:
    config = process.config
    lines = [f'Routing Protocol is "ospf {process.pid}"',
             '  Outgoing update filter list for all interfaces is not set',
             '  Incoming update filter list for all interfaces is not set']
    if not process.running:
        return lines + [lab_line('ospf_not_running', pid=process.pid), '']
    lines.append(f'  Router ID {process.router_id}')
    if role(process):
        lines.append(f'  {role(process)}')
    if process.is_asbr():
        lines.append(' Redistributing External Routes from,')
    count = len(area_ids(process))
    lines += [f'  Number of areas in this router is {count}. {count} normal 0 stub 0 nssa',
              '  Maximum path: 4', '  Routing for Networks:']
    lines += [f'    {network.address} {network.wildcard} area '
              f'{config.area_text(network.area)}'
              for network in sorted(config.networks, key=lambda n: (int(n.address),
                                                                     int(n.wildcard)))]
    for area_id in sorted(process.areas, key=int):
        explicit = [iface.name for iface in process.areas[area_id].ordered()
                    if iface.how == 'interface']
        if explicit:
            lines.append('  Routing on Interfaces Configured Explicitly '
                         f'(Area {config.area_text(area_id)}):')
            lines += [f'    {name}' for name in explicit]
    passive = [name for name in interface_order(session.device) if config.is_passive(name)]
    if passive:
        lines += ['  Passive Interface(s):'] + [f'    {name}' for name in passive]
    lines += ['  Routing Information Sources:', '    Gateway         Distance      Last Update']
    now = session.device.clock.now
    for gateway, since in _sources(session.device, process.pid):
        lines.append(f'    {str(gateway):<15}{DISTANCE[OSPF]:>9}      '
                     f'{age((now - since) // SECOND)}')
    return lines + [f'  Distance: (default is {DISTANCE[OSPF]})', '']


def _sources(device, pid: int) -> list:
    """(router, when it last gave a route) for the routes of process PID in the routing
    table: the most recent first."""
    last: dict[IPv4Address, int] = {}
    for route in device.stack.learned:
        if route.source == OSPF and route.detail.pid == pid:
            adv = route.detail.adv
            last[adv] = max(last.get(adv, route.detail.since), route.detail.since)
    return sorted(last.items(), key=lambda item: (-item[1], int(item[0])))
