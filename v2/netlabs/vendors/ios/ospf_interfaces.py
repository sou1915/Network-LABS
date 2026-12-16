"""`show ip ospf interface` and `show ip ospf neighbor`, laid out as IOS prints them."""

from __future__ import annotations

from ...cli.reply import fail
from ...devices.ospf.interface import BRIEF_NAMES, BROADCAST, DOWN, LOOPBACK_TYPE
from ...devices.ospf.neighbor import FULL
from ...engine.scheduler import SECOND
from ...net.ospf import DBD_OPTIONS, HELLO_OPTIONS, NO_ROUTER, OPTION_E, OPTION_L, OPTION_O
from .ages import age, clock
from .handlers import command
from .names import short
from .ospf_common import NOT_RUNNING, interfaces, missing_interface, processes
from .states import interface_status
from .text import lab_line

FIRST_ID = 7  # IOS XE on a CSR1000V: GigabitEthernet1 is interface 7, the next ones follow
OOB_RESYNC = 40  # seconds, or the dead interval when it is longer
TOPOLOGY = '  Topology-MTID    Cost    Disabled    Shutdown      Topology Name'
NSF = ['  Supports Link-local Signaling (LLS)', '  Cisco NSF helper support enabled',
       '  IETF NSF helper support enabled']
LFA = ['  Can be protected by per-prefix Loop-Free FastReroute',  # IOS XE
       '  Can be used for per-prefix Loop-Free FastReroute repair paths',
       '  Not Protected by per-prefix TI-LFA']
BRIEF = 'Interface    PID   Area            IP Address/Mask    Cost  State Nbrs F/C'
NEIGHBORS = 'Neighbor ID     Pri   State           Dead Time   Address         Interface'
BITS = ((OPTION_E, 'E-bit'), (OPTION_L, 'L-bit'), (OPTION_O, 'O-bit'))


# ---- show ip ospf interface ----

@command
def show_ip_ospf_interface(session, parsed):
    name = parsed.args.get('name')
    if name is not None and name not in session.device.stack.interfaces:
        return missing_interface(session, parsed)
    lines, rows = [], []
    for process in processes(session, parsed):
        if not process.running:
            if name is None:
                lines.append(NOT_RUNNING.format(pid=process.pid))
            continue
        for iface in interfaces(process):
            if name in (None, iface.name):
                rows.append(_brief(iface) if 'brief' in parsed.keywords
                            else '\n'.join(_interface(session, iface)))
    if name is not None and not rows:
        return f'%OSPF: OSPF not enabled on {name}'
    if rows and 'brief' in parsed.keywords:
        rows.insert(0, BRIEF)
    return '\n'.join(lines + rows)


def _brief(iface) -> str:
    process = iface.process
    full = sum(1 for neighbor in iface.neighbors.values() if neighbor.state == FULL)
    area = process.config.area_text(iface.area.id)
    return (f'{short(iface.name):<13}{process.pid:<6}{area:<16}{_address(iface):<19}'
            f'{iface.cost:<6}{BRIEF_NAMES[iface.state]:<6}{full}/{len(iface.neighbors)}')


def _address(iface) -> str:
    return f'{iface.address.ip}/{iface.address.network.prefixlen}'


def _interface(session, iface) -> list[str]:
    process, device = iface.process, session.device
    status, protocol = interface_status(device).get(iface.name, ('up', 'up'))
    area = process.config.area_text(iface.area.id)
    how = 'Interface Enable' if iface.how == 'interface' else 'Network Statement'
    lines = [f'{iface.name} is {status}, line protocol is {protocol} ']
    if session.system.xe:
        number = FIRST_ID + list(device.stack.interfaces).index(iface.name)
        lines += [f'  Internet Address {_address(iface)}, Interface ID {number}, Area {area}',
                  f'  Attached via {how}']
    else:
        lines.append(f'  Internet Address {_address(iface)}, Area {area}, Attached via {how}')
    lines += [f'  Process ID {process.pid}, Router ID {process.router_id}, Network Type '
              f'{iface.kind}, Cost: {iface.cost}', TOPOLOGY,
              f'        0           {iface.cost:<10}no          no            Base']
    if iface.how == 'interface':
        lines.append('  Enabled by interface config, including secondary ip addresses')
    if iface.kind == LOOPBACK_TYPE:
        return lines + ['  Loopback interface is treated as a stub Host']
    return lines + _running(session, iface)


def _running(session, iface) -> list[str]:
    """What an interface that is not a loopback adds: its state, timers and neighbours."""
    broadcast = iface.kind == BROADCAST
    priority = f', Priority {iface.priority}' if broadcast else ''
    lines = [f'  Transmit Delay is 1 sec, State {iface.state_name}{priority}']
    if broadcast:
        lines += [_elected(iface, iface.dr, 'Designated Router', 'designated router'),
                  _elected(iface, iface.bdr, 'Backup Designated router',
                           'backup designated router')]
    lines += [f'  Timer intervals configured, Hello {iface.hello}, Dead {iface.dead}, '
              f'Wait {iface.dead}, Retransmit {iface.retransmit_interval}',
              f'    oob-resync timeout {max(OOB_RESYNC, iface.dead)}']
    due = iface.hello_due()
    if iface.state != DOWN and iface.passive:
        lines.append('    No Hellos (Passive interface)')
    elif iface.state != DOWN and due is not None:
        lines.append(f'    Hello due in {remaining(due)}')
    lines += NSF + (LFA if session.system.xe else [])
    if iface.state == DOWN:
        return lines
    neighbors = sorted(iface.neighbors.values(), key=lambda neighbor: int(neighbor.address))
    adjacent = [neighbor for neighbor in neighbors if neighbor.state == FULL]
    lines.append(f'  Neighbor Count is {len(neighbors)}, Adjacent neighbor count is '
                 f'{len(adjacent)} ')
    for neighbor in adjacent:
        lines.append(f'    Adjacent with neighbor {neighbor.router_id}{_role(iface, neighbor)}')
    return lines + ['  Suppress hello for 0 neighbor(s)']


def _elected(iface, address, title: str, missing: str) -> str:
    if address == NO_ROUTER:
        return f'  No {missing} on this network'
    return f'  {title} (ID) {iface.router_of(address)}, Interface address {address}'


def _role(iface, neighbor) -> str:
    if neighbor.address == iface.dr:
        return '  (Designated Router)'
    if neighbor.address == iface.bdr:
        return '  (Backup Designated Router)'
    return ''


# ---- show ip ospf neighbor ----

@command
def show_ip_ospf_neighbor(session, parsed):
    name, wanted = parsed.args.get('name'), parsed.args.get('neighbor')
    detail = 'detail' in parsed.keywords
    if name is not None and name not in session.device.stack.interfaces:
        return missing_interface(session, parsed, -2 if detail else -1)
    if isinstance(wanted, str):
        return fail(lab_line('hostname', name=wanted))
    lines = []
    for process in processes(session, parsed):
        if not process.running:
            lines.append(NOT_RUNNING.format(pid=process.pid))
            continue
        found = [neighbor for iface in interfaces(process) if name in (None, iface.name)
                 for neighbor in sorted(iface.neighbors.values(), key=lambda n: int(n.address))
                 if wanted in (None, neighbor.router_id)]
        if detail:
            lines += [line for neighbor in found for line in _detail(session, neighbor)]
        elif found:
            lines += ['', NEIGHBORS] + [_row(neighbor) for neighbor in found]
    return '\n'.join(lines)


def _row(neighbor) -> str:
    iface = neighbor.iface
    if iface.kind != BROADCAST:
        role = '  -'
    else:
        role = 'DR' if neighbor.address == iface.dr else \
            'BDR' if neighbor.address == iface.bdr else 'DROTHER'
    state = f'{neighbor.state_name}/{role}'
    return (f'{str(neighbor.router_id):<15}{neighbor.priority:>4}   {state:<16}'
            f'{remaining(neighbor.dead_due()):<12}{str(neighbor.address):<16}{iface.name}')


def _detail(session, neighbor) -> list[str]:
    iface = neighbor.iface
    area = iface.process.config.area_text(iface.area.id)
    up = (session.device.clock.now - neighbor.since) // SECOND
    lines = [f' Neighbor {neighbor.router_id}, interface address {neighbor.address}',
             f'    In the area {area} via interface {iface.name}',
             f'    Neighbor priority is {neighbor.priority}, State is {neighbor.state_name}, '
             f'{neighbor.changes} state changes',
             f'    DR is {neighbor.dr} BDR is {neighbor.bdr}',
             f'    Options is {_options(HELLO_OPTIONS, "Hello")}']
    if neighbor.described:
        lines.append(f'    Options is {_options(DBD_OPTIONS, "DBD")}')
    return lines + ['    LLS Options is 0x1 (LR)',
                    f'    Dead timer due in {remaining(neighbor.dead_due())}',
                    f'    Neighbor is up for {age(up):<8}']


def _options(options: int, packet: str) -> str:
    """0x52 in DBD (E-bit, L-bit, O-bit): every router of the lab sends the options IOS
    does."""
    names = ', '.join(name for bit, name in BITS if options & bit)
    return f'0x{options:X} in {packet} ({names})'


def remaining(micro: int) -> str:
    """A timer's time left, as IOS counts it down: 9 s just after a 10 s timer started."""
    return clock(micro - 1)
