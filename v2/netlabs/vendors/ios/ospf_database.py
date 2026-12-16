"""`show ip ospf database`: the link-state databases of each process, as a table, or LSA by
LSA for one type of LSA."""

from __future__ import annotations

from ipaddress import IPv4Address

from ...devices.ospf.spf import asbr_entry
from ...net.ospf import (
    ABR_BIT, ASBR_BIT, ASBR_SUMMARY_LSA, EXTERNAL_LSA, NETWORK_LSA, OPTION_DC, POINT_TO_POINT,
    ROUTER_LSA, STUB, SUMMARY_LSA, TRANSIT,
)
from .handlers import command
from .ospf_common import NOT_RUNNING, TITLE, processes

KEYWORDS = {'router': ROUTER_LSA, 'network': NETWORK_LSA, 'summary': SUMMARY_LSA,
            'asbr-summary': ASBR_SUMMARY_LSA, 'external': EXTERNAL_LSA}
SECTIONS = {ROUTER_LSA: 'Router Link States', NETWORK_LSA: 'Net Link States',
            SUMMARY_LSA: 'Summary Net Link States', ASBR_SUMMARY_LSA: 'Summary ASB Link States'}
EXTERNALS = '\t\tType-5 AS External Link States'
HEADER = 'Link ID         ADV Router      Age         Seq#       Checksum'
TAILS = {ROUTER_LSA: ' Link count', EXTERNAL_LSA: ' Tag'}
LS_TYPES = {ROUTER_LSA: 'Router Links', NETWORK_LSA: 'Network Links',
            SUMMARY_LSA: 'Summary Links(Network)',
            ASBR_SUMMARY_LSA: 'Summary Links(AS Boundary Router)',
            EXTERNAL_LSA: 'AS External Link'}
ID_NOTES = {ROUTER_LSA: '', NETWORK_LSA: ' (address of Designated Router)',
            SUMMARY_LSA: ' (summary Network Number)',
            ASBR_SUMMARY_LSA: ' (AS Boundary Router address)',
            EXTERNAL_LSA: ' (External Network Number )'}
LINKS = {STUB: ('a Stub Network', 'Network/subnet number', 'Network Mask'),
         TRANSIT: ('a Transit Network', 'Designated Router address',
                   'Router Interface address'),
         POINT_TO_POINT: ('another Router (point-to-point)', 'Neighboring Router ID',
                          'Router Interface address')}
UNREACHABLE = '  Adv Router is not-reachable in topology Base with MTID 0'
METRIC_TYPES = {True: '2 (Larger than any link state path)',
                False: '1 (Comparable directly to link state metric)'}


@command
def show_ip_ospf_database(session, parsed):
    kind = next((KEYWORDS[word] for word in parsed.keywords if word in KEYWORDS), None)
    lsid = parsed.args.get('lsid')
    lines = []
    for process in processes(session, parsed):
        if not process.running:
            lines.append(NOT_RUNNING.format(pid=process.pid))
            continue
        lines += ['', TITLE.format(rid=process.router_id, pid=process.pid)]
        for area, title, db, lsas in _sections(process, kind, lsid):
            if kind is None:
                header = HEADER + TAILS.get(lsas[0].type, '')
                lines += ['', title, '', header] + [_row(db, lsa) for lsa in lsas]
            else:
                lines += ['', title, '']
                lines += [line for lsa in lsas for line in _lsa(process, area, db, lsa)]
    return '\n'.join(lines)


def _sections(process, kind: int | None, lsid: IPv4Address | None):
    """(area, title, database, LSAs) of each section that has LSAs to show."""
    for area_id in sorted(process.areas, key=int):
        area = process.areas[area_id]
        text = process.config.area_text(area_id)
        for number, name in SECTIONS.items():
            lsas = [lsa for lsa in area.db.lsas(number) if lsid in (None, lsa.id)]
            if lsas and kind in (None, number):
                yield area, f'\t\t{name} (Area {text})', area.db, lsas
    lsas = [lsa for lsa in process.externals.lsas(EXTERNAL_LSA) if lsid in (None, lsa.id)]
    if lsas and kind in (None, EXTERNAL_LSA):
        yield None, EXTERNALS, process.externals, lsas


def _row(db, lsa) -> str:
    row = (f'{str(lsa.id):<16}{str(lsa.router):<16}{db.shown_age(lsa.key):<12}'
           f'0x{lsa.seq:08X} 0x{lsa.checksum:06X}')
    if lsa.type == ROUTER_LSA:
        return f'{row} {len(lsa.body.links)}'
    if lsa.type == EXTERNAL_LSA:
        return f'{row} {lsa.body.tag}'
    return row


def _lsa(process, area, db, lsa) -> list[str]:
    """One LSA as `show ip ospf database router` (or network...) prints it."""
    lines = []
    shown = db.shown_age(lsa.key)
    if lsa.is_max_age:
        lines.append('  Delete flag is set for this LSA')
        shown = f'MAXAGE({shown})'
    elif not _reachable(process, area, lsa.router):
        lines.append(UNREACHABLE)
    dc = ', DC' if lsa.options & OPTION_DC else ''
    upward = ', Upward' if lsa.type in (SUMMARY_LSA, ASBR_SUMMARY_LSA, EXTERNAL_LSA) else ''
    lines += [f'  LS age: {shown}', f'  Options: (No TOS-capability{dc}{upward})',
              f'  LS Type: {LS_TYPES[lsa.type]}',
              f'  Link State ID: {lsa.id}{ID_NOTES[lsa.type]}',
              f'  Advertising Router: {lsa.router}', f'  LS Seq Number: {lsa.seq:08X}',
              f'  Checksum: 0x{lsa.checksum:X}', f'  Length: {lsa.size}']
    return lines + BODIES[lsa.type](lsa)


def _reachable(process, area, router: IPv4Address) -> bool:
    """Whether the last SPF run found a way to ROUTER: in AREA, or to it as an AS boundary
    router (AREA None)."""
    if router == process.router_id:
        return True
    if area is None:
        return asbr_entry(process.spf, router) is not None
    return any(entry.area == area.id and not entry.inter
               for entry in process.spf.routers.get(router, []))


def _router(lsa) -> list[str]:
    body = lsa.body
    lines = ['  Area Border Router'] if body.flags & ABR_BIT else []
    lines += ['  AS Boundary Router'] if body.flags & ASBR_BIT else []
    lines += [f'  Number of Links: {len(body.links)}', '']
    for link in body.links:
        kind, ident, data = LINKS[link.type]
        lines += [f'    Link connected to: {kind}', f'     (Link ID) {ident}: {link.id}',
                  f'     (Link Data) {data}: {link.data}', '      Number of MTID metrics: 0',
                  f'       TOS 0 Metrics: {link.metric}', '']
    return lines + ['']


def _mask(lsa) -> str:
    return f'  Network Mask: /{bin(int(lsa.body.mask)).count("1")}'


def _network(lsa) -> list[str]:
    return [_mask(lsa)] + [f'\tAttached Router: {router}' for router in lsa.body.routers] + ['']


def _summary(lsa) -> list[str]:
    return [_mask(lsa), f'\tMTID: 0 \tMetric: {lsa.body.metric} ', '']


def _external(lsa) -> list[str]:
    body = lsa.body
    return [_mask(lsa), f'\tMetric Type: {METRIC_TYPES[body.e2]}', '\tMTID: 0',
            f'\tMetric: {body.metric}', f'\tForward Address: {body.forward}',
            f'\tExternal Route Tag: {body.tag}', '']


BODIES = {ROUTER_LSA: _router, NETWORK_LSA: _network, SUMMARY_LSA: _summary,
          ASBR_SUMMARY_LSA: _summary, EXTERNAL_LSA: _external}
