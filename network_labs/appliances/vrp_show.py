"""Huawei VRP display commands for what vendor_vrp reads beyond addresses and routes: ACLs, DHCP pools and relay, NAT,
VRRP, RIP, STP, Eth-Trunk, the MAC address table and the interfaces' states.

Each display prints what the lab holds or what the running guest reports, from the same sources as the Cisco show
commands (ios_exec): the rules the guest's firewall runs, its DHCP leases, its tracked connections, the VRRP and STP
states, the LACP bonds and the bridge's table. A column VRP fills from counters or timers the lab does not keep (rule
matches, lease ages, utilisation) is left out, never made up.
"""
import ipaddress
import re

from . import command_catalogue, ios_store, vendor_config, vendor_vrp
from .native_models import port_names
from .vendor_config import _port, vrp_name

RULE = '-' * 77
SHOW_STATES = {'FWD': 'FORWARDING', 'LRN': 'LEARNING'}  # listening and blocking: DISCARDING, as VRP says for both
ROLES = {'Root': ('ROOT', 'Root Port'), 'Desg': ('DESI', 'Designated Port'), 'Altn': ('ALTE', 'Alternate Port')}


def answer(console, command):
    """The reply to a VRP display this module prints, or None for another command."""
    typed = command_catalogue.expand(console.catalogue_node, ' '.join(command.split()), 'user')
    for pattern, printer in DISPLAYS:
        match = re.fullmatch(pattern, typed, re.IGNORECASE)
        if match:
            return printer(console, *match.groups())
    return None


def known(command):
    """True when COMMAND (written in full) is one of these displays (the catalogue's examples are checked against it)."""
    return any(re.fullmatch(pattern, command, re.IGNORECASE) for pattern, _ in DISPLAYS)


def name_of(node, port, full=True):
    """A port as VRP names it: GigabitEthernet0/0/1 (GE0/0/1 when not FULL), Eth-Trunk1, Vlanif10, a subinterface's
    GigabitEthernet0/0/1.10."""
    parent, dot, vid = port.partition('.')
    if re.fullmatch(r'bond\d+', parent):
        return f'Eth-Trunk{parent[4:]}'
    svis = node.get('svis') or {}
    if parent in svis:
        return f'Vlanif{svis[parent]["vlan"]}'
    label = port_names(node).get(parent, parent)
    return (vrp_name(label) if full else label) + dot + vid


def _vrp_mac(mac):
    digits = re.sub(r'[^0-9a-f]', '', mac.lower())
    return '-'.join(digits[i:i + 4] for i in range(0, 12, 4)) if len(digits) == 12 else '-'


def _wrong(console):
    """VRP's refusal of a display this device does not have (an S switch's on an AR router…): its caret, as typed."""
    return console.refused(getattr(console, 'as_typed', '') or 'display')


# ---- ACLs ----

def acl(console, which):
    """« display acl all | N | name NAME »: each list's rules, as VRP numbers them (no match counters)."""
    node = console.node()
    lists, numbers = node.get('acls') or {}, vendor_vrp.acl_numbers(node)
    which = which.split()
    if which == ['all']:
        chosen = sorted(lists, key=lambda name: numbers[name])
    else:
        wanted = which[-1]
        chosen = [n for n in lists if str(n) == wanted and str(n).isdigit() == (which[0] != 'name')]
        if not chosen:
            return 'Info: The ACL does not exist.'
    blocks = []
    for name in chosen:
        kind = vendor_vrp.acl_kind(name)
        rules = vendor_vrp.acl_rules(node, name)
        label = ('Basic ACL ' if kind == 'basic' else 'Advanced ACL ') + (f'{name}' if str(name).isdigit() else f'{name} {numbers[name]}')
        lines = [f'{label}, {len(rules)} rule{"s" if len(rules) > 1 else ""}', f'Acl\'s step is {vendor_vrp.STEP}']
        lines += [f' rule {number} {vendor_vrp.rule_text(entry, kind)}' for number, entry in rules]
        blocks.append('\n'.join(lines))
    if which != ['all']:
        return blocks[0]
    nonempty = sum(1 for name in chosen if lists[name])
    return '\n\n'.join([f' Total quantity of nonempty ACL number is {nonempty}'] + blocks)


# ---- DHCP ----

def _pools(node):
    """[{'name', 'interface' (an interface pool's port, else None), 'network', 'gateway', 'lease', 'dns', 'run',
    'excluded'}] as VRP holds them: the global pools by name, then the interface pools."""
    from .lan import addresses
    enabled, pools, ports = vendor_vrp.dhcp_view(node)
    held = {p: ipaddress.IPv4Interface(a) for p, a in addresses(node).items() if a}
    found = []
    for name, lines in sorted(pools.items()):
        value = vendor_vrp._value(lines, 'network ')
        network = ipaddress.IPv4Network(value.replace(' mask ', '/')) if value else None
        gateway = vendor_vrp._value(lines, 'gateway-list ')
        skip = {ipaddress.IPv4Address(gateway)} if gateway else set()
        skip |= {own.ip for own in held.values() if network and own.ip in network}
        excluded = vendor_vrp._ranges(lines, 'excluded-ip-address ')
        found.append({'name': name, 'interface': None, 'network': network, 'gateway': gateway, 'excluded': excluded,
                      'lease': vendor_vrp._value(lines, 'lease '), 'dns': (vendor_vrp._value(lines, 'dns-list ') or '').split(),
                      'run': vendor_vrp._first_run(network, skip, excluded) if network else None})
    for port, lines in sorted(ports.items(), key=lambda item: item[0]):
        if 'dhcp select interface' not in lines or port not in held:
            continue
        own = held[port]
        excluded = vendor_vrp._ranges(lines, 'dhcp server excluded-ip-address ')
        found.append({'name': name_of(node, port), 'interface': port, 'network': own.network, 'gateway': str(own.ip),
                      'excluded': excluded, 'lease': vendor_vrp._value(lines, 'dhcp server lease '),
                      'dns': (vendor_vrp._value(lines, 'dhcp server dns-list ') or '').split(),
                      'run': vendor_vrp._first_run(own.network, {own.ip}, excluded)})
    return found


def _serving(node, pool, run):
    """The lab's note under a pool's counts: the range the micro-VM's DHCP server hands out, or why it hands out
    nothing from this pool yet."""
    from .dhcp import pools as current
    if any((server['start'], server['end']) == (str(run[0]), str(run[1])) for server in current(node)):
        return f'  Network LABS : le serveur DHCP de la micro-VM distribue {run[0]} - {run[1]}.'
    if not vendor_vrp.dhcp_view(node)[0]:
        return '  Network LABS : ce pool ne distribue rien : DHCP n’est pas activé (dhcp enable).'
    if pool['interface']:
        return None
    return ('  Network LABS : ce pool ne distribue rien : il faut « dhcp select global » sur le port de son réseau '
            '(ou sur celui par où arrivent les requêtes relayées).')


def _lease_words(text):
    seconds = vendor_vrp._lease(text.split()) if text else 86400
    return f'{seconds // 86400} Days {seconds // 3600 % 24} Hours {seconds // 60 % 60} Minutes'


def _counts(pool, leases):
    """(first, last, total, used, idle, disabled) of POOL's network as VRP counts them: every host address but the
    gateway; the ones the lab's DHCP server does not hand out (excluded, or outside the one range it serves) disabled."""
    network = pool['network']
    hosts = list(network.hosts()) if network.prefixlen < 31 else []
    gateway = ipaddress.IPv4Address(pool['gateway']) if pool['gateway'] else None
    total = len(hosts) - (1 if gateway is not None and gateway in network else 0)  # (a pool may have no gateway-list)
    used = [lease for lease in leases if ipaddress.IPv4Address(lease['address']) in network]
    run = pool['run']
    served = int(run[1]) - int(run[0]) + 1 if run else 0
    idle = max(0, served - len(used))
    return str(hosts[0]) if hosts else '-', str(hosts[-1]) if hosts else '-', total, len(used), idle, max(0, total - len(used) - idle)


def _pool_head(pool, number, detail):
    lines = [f'  Pool-name      : {pool["name"]}', f'  Pool-No        : {number}']
    if detail:
        lines += [f'  Lease          : {_lease_words(pool["lease"])}', '  Domain-name    : -']
        lines += [f'  DNS-server{index:<5}: {server}' for index, server in enumerate(pool['dns'] or ['-'])]
        lines += ['  NBNS-server0   : -', '  Netbios-type   : -']
    position = 'Interface' if pool['interface'] else 'Local'
    lines += [f'  Position       : {position:<16}Status           : Unlocked',
              f'  Gateway-0      : {pool["gateway"] or "-"}',
              f'  Mask           : {pool["network"].netmask if pool["network"] else "-"}', '  VPN instance   : --']
    return lines


def pools(console, kind=None, wanted=None, used=None):
    """« display ip pool [name NAME | interface PORT] [used] »: the pools and their address counts (no expiry or
    conflict counters: the lab does not keep them)."""
    node = console.node()
    if node.get('role') != 'router':
        return _wrong(console)
    found = _pools(node)
    numbered = {pool['name']: index for index, pool in enumerate(found)}
    if kind is None:
        if not found:
            return 'Info: The pool does not exist.'
        leases = console.dhcp_bindings()
        lines = []
        for pool in found:
            lines += ['  ' + '-' * 71] + _pool_head(pool, numbered[pool['name']], False)
        lines.append('  ' + '-' * 71)
        counts = [_counts(pool, leases) for pool in found if pool['network']]
        total, used_count, idle, disabled = (sum(c[i] for c in counts) for i in (2, 3, 4, 5))
        lines += ['', '  IP address Statistic', f'    Total       :{total}', f'    Used        :{used_count:<11}Idle        :{idle}',
                  f'    Disable     :{disabled}']
        return '\n'.join(lines)
    if kind == 'interface':
        try:
            port = _port(node, wanted)
        except ValueError:
            return _wrong(console)
        pool = next((p for p in found if p['interface'] == port), None)
    else:
        pool = next((p for p in found if p['name'] == wanted and not p['interface']), None)
    if pool is None:
        return 'Info: The pool does not exist.'
    leases = console.dhcp_bindings()
    lines = _pool_head(pool, numbered[pool['name']], True)
    if pool['network']:
        first, last, total, used_count, idle, disabled = _counts(pool, leases)
        lines += [' ' + RULE, f'{"Start":>14}{"End":>16}{"Total":>8}{"Used":>6}{"Idle":>6}{"Disable":>9}', ' ' + RULE,
                  f'{first:>16}{last:>16}{total:>6}{used_count:>6}{idle:>6}{disabled:>9}', ' ' + RULE]
        run = pool['run']
        note = _serving(node, pool, run) if run else None
        if note:
            lines.append(note)
    if used:
        hosts = list(pool['network'].hosts()) if pool['network'] else []
        rows = sorted((ipaddress.IPv4Address(lease['address']), lease['mac']) for lease in leases
                      if pool['network'] and ipaddress.IPv4Address(lease['address']) in pool['network'])
        lines += ['', '  Network section :', '  ' + '-' * 60, f'  {"Index":>5}{"IP":>16}{"MAC":>17}   Status', '  ' + '-' * 60]
        lines += [f'  {int(address) - int(hosts[0]):>5}{str(address):>16}{_vrp_mac(mac):>17}   Used' for address, mac in rows]
        lines.append('  ' + '-' * 60)
    return '\n'.join(lines)


def relay(console, which):
    """« display dhcp relay all | interface PORT »: the ports that relay, their server and the gateway address they set."""
    from .ios_relay import helpers
    from .lan import addresses
    node = console.node()
    if node.get('role') != 'router':
        return _wrong(console)
    found = helpers(node)
    if which.lower() != 'all':
        try:
            port = _port(node, which.split()[-1])
        except ValueError:
            return _wrong(console)
        found = {p: s for p, s in found.items() if p == port}
    own = addresses(node)
    lines = []
    for port, server in sorted(found.items()):
        lines += [f' DHCP relay agent running information of interface {name_of(node, port)} :',
                  f' Server IP address [01] : {server}', f' Gateway address in use : {str(own.get(port, "")).split("/")[0] or "-"}']
    return '\n'.join(lines)


# ---- NAT ----

def _outbound(node):
    """[(port, acl, address group or None, no-pat)] of the « nat outbound » lines, in port order."""
    found = []
    for port, lines in ios_store.config(node)['interfaces'].items():
        for line in lines:
            match = vendor_vrp.OUTBOUND.fullmatch(line)
            if match:
                found.append((port, match[1], int(match[2]) if match[2] else None, bool(match[3])))
    return found


def nat_outbound(console):
    from .lan import addresses
    node = console.node()
    if node.get('role') != 'router':
        return _wrong(console)
    held = addresses(node)
    lines = [' NAT Outbound Information:', ' ' + '-' * 74,
             f' {"Interface":<30}{"Acl":<8}{"Address-group/IP/Interface":<32}Type', ' ' + '-' * 74]
    rows = _outbound(node)
    for port, number, group, no_pat in rows:
        target = str(group) if group is not None else str(held.get(port, '')).split('/')[0] or '-'
        kind = 'easyip' if group is None else 'no-pat' if no_pat else 'pat'
        lines.append(f' {name_of(node, port):<30}{number:<8}{target:<32}{kind}')
    return '\n'.join(lines + [' ' + '-' * 74, f'  Total : {len(rows)}'])


def nat_static(console):
    node = console.node()
    if node.get('role') != 'router':
        return _wrong(console)
    lines, count = ['  Static Nat Information:'], 0
    for port, typed in ios_store.config(node)['interfaces'].items():
        for line in typed:
            match = vendor_vrp.STATIC.fullmatch(line)
            if match:
                count += 1
                lines += [f'  Interface  : {name_of(node, port)}', f'    Global IP/Port     : {match[1]}/----',
                          f'    Inside IP/Port     : {match[2]}/----', '    Protocol : ----', '    VPN instance-name  : ----',
                          '    Acl number         : ----', '    Netmask  : 255.255.255.255', '    Description : ----', '']
    return '\n'.join(lines + [f'  Total :    {count}'])


def nat_groups(console):
    node = console.node()
    if node.get('role') != 'router':
        return _wrong(console)
    groups = vendor_vrp.address_groups(node)
    lines = [' NAT Address-Group Information:', ' ' + '-' * 38, f' {"Index":<8}{"Start-address":>15}{"End-address":>15}', ' ' + '-' * 38]
    lines += [f' {index:<8}{str(first):>15}{str(last):>15}' for index, (first, last) in sorted(groups.items())]
    return '\n'.join(lines + [' ' + '-' * 38, f'  Total : {len(groups)}'])


PROTOCOL_NUMBERS = {'icmp': 1, 'tcp': 6, 'udp': 17}


def nat_sessions(console):
    """« display nat session all »: the connections the guest kernel tracks with an address translated (no source
    ports: the lab reads the destination port only)."""
    node = console.node()
    if node.get('role') != 'router':
        return _wrong(console)
    lines, count = ['  NAT Session Table Information:', ''], 0
    for s in console.observe().get('sessions') or []:
        source_changed = s.get('reply_destination') and s['reply_destination'] != s['source']
        destination_changed = s.get('reply_source') and s['reply_source'] != s['destination']
        if not (source_changed or destination_changed):
            continue
        count += 1
        destination = f'     DestAddr  Port Vpn : {s["destination"]:<16}{s["port"]}' if s.get('port') else \
            f'     DestAddr  Vpn     : {s["destination"]}'
        lines += [f'     Protocol          : {s["protocol"].upper()}({PROTOCOL_NUMBERS.get(s["protocol"], 0)})',
                  f'     SrcAddr   Vpn     : {s["source"]}', destination, '     NAT-Info',
                  f'       New SrcAddr     : {s["reply_destination"] if source_changed else "----"}',
                  f'       New DestAddr    : {s["reply_source"] if destination_changed else "----"}', '']
    return '\n'.join(lines + [f'  Total : {count}'])


# ---- VRRP ----

def _vrrp_rows(console, node):
    from . import vrrp
    if console.running():
        states = vrrp.parse(console.query('vrrp-show'))
    else:
        states = {(port, group): state for (name, port, group), state in vrrp.election(console.spec_now()).items() if name == node['name']}
    return list(vrrp._rows(node, states))


def vrrp_show(console, brief=None):
    """« display vrrp [brief] »: the groups as the router guest runs them, or as a stopped lab elects them."""
    from .vrrp import virtual_mac
    node = console.node()
    if node.get('role') != 'router':
        return _wrong(console)
    rows = _vrrp_rows(console, node)
    state_name = lambda state: {'master': 'Master', 'backup': 'Backup'}.get(state['state'], 'Initialize')
    if brief:
        masters = sum(1 for *_, state in rows if state['state'] == 'master')
        backups = sum(1 for *_, state in rows if state['state'] == 'backup')
        lines = [f'Total:{len(rows):<6}Master:{masters:<6}Backup:{backups:<6}Non-active:{len(rows) - masters - backups}',
                 f'{"VRID":<6}{"State":<13}{"Interface":<25}{"Type":<9}Virtual IP', '-' * 64]
        lines += [f'{group:<6}{state_name(state):<13}{name_of(node, port, full=False):<25}{"Normal":<9}{settings["ip"] or "-"}'
                  for port, group, settings, state in rows]
        return '\n'.join(lines)
    blocks = []
    for port, group, settings, state in rows:
        own = ipaddress.IPv4Interface(node['interfaces'].get(port) or (node.get('subinterfaces') or {}).get(port) or '0.0.0.0/32')
        master = str(own.ip) if state['master'] == 'local' else state['master'] or '-'
        master_priority = settings['effective'] if state['master'] == 'local' else state['master_priority'] or '-'
        mac = virtual_mac(group).replace('.', '-')
        blocks.append('\n'.join([
            f'  {name_of(node, port)} | Virtual Router {group}', f'    State : {state_name(state)}',
            f'    Virtual IP : {settings["ip"] or "-"}', f'    Master IP : {master}', f'    PriorityRun : {settings["effective"]}',
            f'    PriorityConfig : {settings["priority"]}', f'    MasterPriority : {master_priority}',
            f'    Preempt : {"YES" if settings["preempt"] else "NO"}   Delay Time : 0 s',
            f'    TimerRun : {settings["advertise"]:g} s', f'    TimerConfig : {settings["advertise"]:g} s',
            f'    Auth type : {"SIMPLE" if settings["auth"] else "NONE"}', f'    Virtual MAC : {mac}',
            '    Config type : normal-vrrp']))
    return '\n\n'.join(blocks)


# ---- RIP ----

def _rip_block(node):
    return next(((h, l) for h, l in vendor_vrp.blocks(node, r'rip \d+')), (None, None))


def rip(console):
    """« display rip »: the process as configured and as it runs (its ports, the routes it has learned)."""
    from .rip import process
    node = console.node()
    header, lines = _rip_block(node)
    if header is None:
        return ''
    running = process(node)
    networks = [line.split()[1] for line in lines if line.startswith('network ')]
    silent = [line.split(None, 1)[1] for line in lines if line.startswith('silent-interface ')]
    learned = [r for r in console.observe()['routes'] if r.get('protocol') == 'rip']
    shown = [' Public VPN-instance', f'   RIP process : {header.split()[1]}',
             f'       RIP version   : {running["version"] if running else 2}',
             '       Preference    : 100', '       Silent-interfaces :' + ('' if silent else ' None')]
    shown += [f'           {name_of(node, _port(node, port))}' for port in silent]
    shown += ['       Networks :'] + [f'           {network}' for network in networks]
    shown += [f'       Number of routes in database : {len(learned)}',
              f'       Number of interfaces enabled : {len(running["interfaces"]) if running else 0}',
              '       Network LABS : mises à jour toutes les 5 s (rythme accéléré du lab).']
    return '\n'.join(shown)


def rip_route(console, number):
    """« display rip N route »: the routes learned from each neighbour (no ages: the lab does not read them)."""
    node = console.node()
    header, _ = _rip_block(node)
    if header != f'rip {int(number)}':
        return 'Info: The RIP process does not exist.'
    learned = [r for r in console.observe()['routes'] if r.get('protocol') == 'rip']
    lines = [' Route Flags : R - RIP', '               A - Aging, G - Garbage-collect', ' ' + '-' * 76]
    for (gateway, port) in sorted({(r['gateway'], r['port']) for r in learned}):
        lines += [f' Peer {gateway}  on {name_of(node, port)}',
                  f'{"Destination/Mask":>22}{"Nexthop":>15}{"Cost":>7}{"Tag":>6}{"Flags":>8}']
        mine = [r for r in learned if (r['gateway'], r['port']) == (gateway, port)]
        lines += [f'{r["network"]:>22}{gateway:>15}{r["metric"] if r.get("metric") is not None else "-":>7}{0:>6}{"RA":>8}'
                  for r in sorted(mine, key=lambda r: ipaddress.IPv4Network(r['network']))]
    return '\n'.join(lines)


# ---- STP ----

def _stp(console):
    """The switch's tree view (guest_stp), or the reply when it has none."""
    node = console.node()
    if node.get('role') != 'switch':
        return node, None, _wrong(console)
    if (node.get('spanning_tree') or {}).get('mode') != 'stp':
        return node, None, ('Info: The STP is disabled.\n% Network LABS : le spanning tree du switch démarre dès qu’un câble '
                            'ferme une boucle, ou avec « stp enable » (system-view).')
    from .ios_exec import stp_view
    return node, stp_view(console), None


def _protection(node, port):
    from .port_guard import policy
    settings = policy(node).get(port) or {}
    root = (((node.get('spanning_tree') or {}).get('ports') or {}).get(port) or {}).get('root_guard')
    return 'BPDU' if settings.get('bpduguard') else 'ROOT' if root else 'NONE'


def stp(console, brief=None):
    """« display stp [brief] »: the 802.1D tree the switch guest's bridge runs (computed from the cables on a stopped
    lab), with VRP's role and state names."""
    node, view, refusal = _stp(console)
    if view is None:
        return refusal
    rows = [(p, ROLES[p['role']], SHOW_STATES.get(p['state'], 'DISCARDING')) for p in view['ports']]
    table = [f' {"MSTID":<7}{"Port":<28}{"Role":<6}{"STP State":<14}Protection']
    table += [f'   {0:<5}{name_of(node, p["port"]):<28}{role[0]:<6}{state:<14}{_protection(node, p["port"])}' for p, role, state in rows]
    if brief:
        return '\n'.join(table)
    hello, age, delay = view['timers']
    bridge = lambda priority, mac: f'{priority:<5}.{mac.replace(".", "-")}'
    root_port = next((f'{p["priority"]}.{p["number"]}' for p in view['ports'] if p['port'] == view.get('root_port')), '0.0')
    protection = 'stp bpdu-protection' in vendor_vrp.kept(node)
    lines = ['-------[CIST Global Info][Mode STP]-------', f'CIST Bridge         :{bridge(view["priority"], view["address"])}',
             f'Config Times        :Hello {hello}s MaxAge {age}s FwDly {delay}s',
             f'Active Times        :Hello {hello}s MaxAge {age}s FwDly {delay}s',
             f'CIST Root/ERPC      :{bridge(view["root_priority"], view["root_address"])} / {view["root_cost"]}',
             f'CIST RootPortId     :{root_port}', f'BPDU-Protection     :{"Enabled" if protection else "Disabled"}']
    typed_ports = ((node.get('spanning_tree') or {}).get('ports') or {})
    for p, role, state in rows:
        cost = typed_ports.get(p['port'], {}).get('cost')
        configured = 'auto' if cost in (None, vendor_vrp._default_cost(node, p['port'])) else cost
        edged = 'stp edged-port enable' in vendor_vrp.kept(node, port=p['port'])
        lines += [f'----[Port{p["number"]}({name_of(node, p["port"])})][{state}]----', ' Port Protocol       :Enabled',
                  f' Port Role           :{role[1]}', f' Port Priority       :{p["priority"]}',
                  f' Port Cost(Dot1T )   :Config={configured} / Active={p["cost"]}',
                  f' Port Edged          :Config={"enabled" if edged else "default"} / Active={"enabled" if edged else "disabled"}',
                  f' Protection Type     :{_protection(node, p["port"]).capitalize().replace("Bpdu", "BPDU")}', ' Port STP Mode       :STP']
    return '\n'.join(lines)


# ---- Eth-Trunk ----

def _selected(console, node):
    """{bond: the members LACP has bundled}: read in the switch guest's bonds while it runs, else the lab's outcome (each
    unshut member of a trunk whose other end is a trunk too)."""
    from .etherchannel import bundles, parse_bonds, partners
    found = bundles(node)
    if console.running():
        guest = parse_bonds(console.query('bond-show'))
        return {bond: (guest.get(bond, {}).get('bundled') or set()) if guest.get(bond, {}).get('up') else set() for bond in found}
    formed, down = partners(console.spec_now()), set(node.get('shutdown') or [])
    return {bond: {m for m in channel['members'] if m not in down} if (node['name'], bond) in formed else set()
            for bond, channel in found.items()}


def eth_trunk(console, number=None):
    """« display eth-trunk [N] »: each trunk in LACP mode, its members selected or not (read in the switch guest's bonds
    while it runs, the lab's outcome otherwise)."""
    from .etherchannel import bundles
    node = console.node()
    if node.get('role') != 'switch':
        return _wrong(console)
    found, selected = bundles(node), _selected(console, node)
    wanted = [f'bond{int(number)}'] if number else sorted(found, key=lambda b: int(b[4:]))
    blocks = []
    for bond in wanted:
        if bond not in found:
            return 'Error: The Eth-Trunk does not exist.' if number else ''
        channel, bundled = found[bond], selected[bond]
        lines = [f'{name_of(node, bond)}\'s state information is:', 'Local:',
                 f'{"LAG ID: " + bond[4:]:<28}WorkingMode: LACP',
                 f'{"Least Active-linknumber: " + str(channel.get("min_links", 1)):<28}',
                 f'{"Operate status: " + ("up" if len(bundled) >= channel.get("min_links", 1) and bundled else "down"):<28}'
                 f'Number Of Up Port In Trunk: {len(bundled)}', '-' * 80, f'{"ActorPortName":<23}{"Status":<11}PortType']
        for member in channel['members']:
            label = port_names(node).get(member, member)
            kind = '10GE' if label.upper().startswith('XGE') else '1GE'
            lines.append(f'{name_of(node, member):<23}{"Selected" if member in bundled else "Unselect":<11}{kind}')
        blocks.append('\n'.join(line.rstrip() for line in lines))
    return '\n\n'.join(blocks)


# ---- MAC address table ----

def mac_address(console, sticky=None):
    """« display mac-address [sticky] »: the addresses the switch guest's bridge has learned, and port security's
    sticky and secure ones, per VLAN and port."""
    node = console.node()
    if node.get('role') != 'switch':
        return _wrong(console)
    from .etherchannel import bridged_ports
    from .guest_startup import vlan_plan
    from .ios_exec import guard_states
    from .port_guard import policy
    secured = {}
    for port, state in guard_states(console).items():
        sticky_port = (policy(node).get(port) or {}).get('sticky')
        for mac, kind in state.get('macs', []):  # configured (s) and learned sticky (k) entries are VRP's sticky ones
            secured[_vrp_mac(mac)] = (port, 'sticky' if kind == 'k' or kind == 's' or sticky_port else 'security')
    plan = vlan_plan(node)
    members = None if plan is None else {(port, vid) for port, vid, _ in plan}
    rows = {}
    if not sticky:
        bridged = bridged_ports(node)
        for line in console.query('bridge-fdb').splitlines():
            port, mac, vlan = line.split()
            vid = 1 if members is None else int(vlan)
            if port in bridged and (members is None or (port, vid) in members):
                rows[_vrp_mac(mac)] = (vid, port, 'dynamic')
    vlan_of = lambda port: next((vid for p, vid, untagged in (plan or []) if p == port and untagged), 1)
    for mac, (port, kind) in secured.items():
        if kind == 'sticky' or not sticky:
            rows[mac] = (rows.get(mac, (vlan_of(port),))[0], port, kind)
    if sticky:
        rows = {mac: row for mac, row in rows.items() if row[2] == 'sticky'}
    rule = '-' * 79
    lines = [rule, f'{"MAC Address":<15}{"VLAN/":<12}{"PEVLAN":<7}{"CEVLAN":<7}{"Port":<16}{"Type":<10}LSP/LSR-ID',
             f'{"":<15}{"VSI/SI":<12}{"":<7}{"":<7}{"":<16}{"":<10}MAC-Tunnel', rule]
    for mac, (vid, port, kind) in sorted(rows.items(), key=lambda item: (item[1][0], item[0])):
        tunnel = '0/-' if kind == 'dynamic' else '-'
        lines.append(f'{mac:<15}{vid:<12}{"-":<7}{"-":<7}{name_of(node, port, full=False):<16}{kind:<10}{tunnel}')
    lines += [rule, f'Total matching items on slot 0 displayed = {len(rows)}']
    return '\n'.join(lines)


# ---- interfaces ----

def interface_brief(console):
    """« display interface brief »: each port's physical and protocol state, an Eth-Trunk's members under it (the
    utilisation and error counters are left out: the lab does not count them)."""
    node = console.node()
    states = {i['port']: i['up'] for i in console.observe()['interfaces']}
    shut = set(node.get('shutdown') or [])
    from .etherchannel import bundles
    trunks = bundles(node) if node.get('role') == 'switch' else {}
    states.update({bond: bool(members) for bond, members in _selected(console, node).items()} if trunks else {})
    members = {m for channel in trunks.values() for m in channel['members']}
    lines = ['PHY: Physical', '*down: administratively down', '(l): loopback', '(s): spoofing',
             f'{"Interface":<28}{"PHY":<6}Protocol']

    def row(port, indent=''):
        up = states.get(port, False)
        physical = '*down' if port in shut else 'up' if up else 'down'
        return f'{indent + name_of(node, port):<28}{physical:<6}{"up" if up and port not in shut else "down"}'
    ordered_ports = sorted(trunks, key=lambda b: int(b[4:])) + list(node['interfaces'])
    for port in ordered_ports:
        if port in trunks:
            lines.append(row(port))
            lines += [row(member, '  ') for member in trunks[port]['members']]
        elif port not in members:
            lines.append(row(port))
    for svi in sorted(node.get('svis') or {}, key=lambda s: node['svis'][s]['vlan']):
        lines.append(row(svi))
    return '\n'.join(lines)


def current_interface(console, typed):
    """« display current-configuration interface GE0/0/1 »: that interface's block of the configuration, between its
    « # » as VRP prints it. A port the device does not have: VRP's « Wrong parameter » under it."""
    from .guest_console import vrp_blocks, vrp_view_name
    node = console.node()
    header = f'interface {vrp_view_name(node, "".join(typed.split()))}'
    block = next((found for found in vrp_blocks(vendor_config.render(console.spec_now(), node['name'])) if found[0] == header), None)
    if block is None:
        command = f'display current-configuration interface {typed}'
        return console.vrp_caret(command, len(command) - len(typed), 'Wrong parameter')
    return '\n'.join(['#', *block, '#', 'return'])


DISPLAYS = [
    (r'display acl (all|\d+|name \S+)', acl),
    (r'display ip pool', pools),
    (r'display ip pool (name|interface) (\S+)( used)?', pools),
    (r'display dhcp relay (all|interface \S+)', relay),
    (r'display nat outbound', nat_outbound),
    (r'display nat static', nat_static),
    (r'display nat address-group', nat_groups),
    (r'display nat session all', nat_sessions),
    (r'display vrrp( brief)?', vrrp_show),
    (r'display rip', rip),
    (r'display rip (\d+) route', rip_route),
    (r'display stp( brief)?', stp),
    (r'display eth-trunk(?: (\d+))?', eth_trunk),
    (r'display mac-address( sticky)?', mac_address),
    (r'display interface brief', interface_brief),
    (r'display current-configuration interface (.+)', current_interface),
]
