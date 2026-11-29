"""A lab port joined to the computer the lab runs on: the lab's way out.

Two modes, like GNS3's NAT and Cloud nodes:
- « nat »: the port reaches the Internet through this computer. The computer takes a gateway address on the port's
  subnet (10.250.0.1/24, say) and masquerades what comes from that subnet; a lab device on the subnet uses that
  address as its gateway. Networks behind a lab router go out when that router does its own NAT, as behind an ISP.
- « bridge »: the port joins a Linux bridge of this computer (created if it does not exist). What else sits on that
  bridge shares the lab port's Ethernet: virt-manager or GNOME Boxes VMs (KVM, like the lab), libvirt's default
  network « virbr0 », or a physical interface added by the user.

A VirtualBox or VMware VM cannot run beside the lab on the same computer: both need the processor's virtualization,
which KVM holds while the lab runs. Their disks convert for virt-manager (qemu-img convert -O qcow2 disk.vmdk ...).

In a lab file: "external": [{"name": "Internet", "node": "R1", "port": "eth1", "mode": "nat", "address": "10.250.0.1/24"}]
or {"name": "VMs", "node": "SW1", "port": "eth3", "mode": "bridge", "bridge": "nlbr0"}. The port is then taken, as by a
cable.
"""
import ipaddress
import json
import re
from pathlib import Path

MODES = ('nat', 'bridge')
COMMENT = 'network-labs external'
ALIAS = 'network-labs'  # the bridges Network LABS creates: removed when no lab and no VM uses them any more
FORWARDING = Path('/proc/sys/net/ipv4/ip_forward')


def _keys(entry, allowed):
    if not isinstance(entry, dict) or set(entry) - set(allowed):
        raise ValueError(f'external: object with known fields required ({", ".join(allowed)}).')


def validate(data):
    """The lab's « external » list, after its nodes and cables: each port exists and is not cabled."""
    if 'external' not in data:
        return
    entries = data['external']
    if not isinstance(entries, list) or len(entries) > 16:
        raise ValueError('external: a list of at most 16 entries.')
    from .spec import identifier
    nodes = {n['name']: n for n in data['nodes']}
    cabled = {tuple(endpoint) for link in data.get('links', []) for endpoint in link}
    names, taken, subnets = set(nodes), set(), []
    for entry in entries:
        _keys(entry, ('name', 'node', 'port', 'mode', 'address', 'bridge'))
        name = identifier(entry.get('name'))
        if name in names:
            raise ValueError('external: name already used in the lab: ' + name)
        names.add(name)
        node, port = entry.get('node'), entry.get('port')
        if node not in nodes or port not in nodes[node]['interfaces']:
            raise ValueError(f'external {name}: unknown port {node} {port}.')
        if (node, port) in cabled or (node, port) in taken:
            raise ValueError(f'external {name}: {node} {port} already has a cable.')
        taken.add((node, port))
        mode = entry.get('mode')
        if mode not in MODES:
            raise ValueError(f'external {name}: mode nat or bridge.')
        if mode == 'nat':
            if 'bridge' in entry:
                raise ValueError(f'external {name}: a NAT exit has an address, not a bridge.')
            try:
                gateway = ipaddress.IPv4Interface(entry.get('address'))
            except (ValueError, TypeError):
                raise ValueError(f'external {name}: gateway address such as 10.250.0.1/24 required.') from None
            if gateway.network.prefixlen > 30 or gateway.ip in (gateway.network.network_address,
                                                                 gateway.network.broadcast_address):
                raise ValueError(f'external {name}: a host address in a /30 or larger subnet.')
            if any(gateway.network.overlaps(other) for other in subnets):
                raise ValueError(f'external {name}: its subnet overlaps another exit of the lab.')
            subnets.append(gateway.network)
            for other_port, address in nodes[node]['interfaces'].items():
                if address and ipaddress.IPv4Interface(address).ip == gateway.ip:
                    raise ValueError(f'external {name}: {gateway.ip} is the computer\'s side; {node} {other_port} '
                                     'needs another address of the subnet.')
        else:
            if 'address' in entry:
                raise ValueError(f'external {name}: a bridge has no address; the devices on it have theirs.')
            if not isinstance(entry.get('bridge'), str) or not re.fullmatch(r'[a-zA-Z][a-zA-Z0-9_.-]{0,14}', entry['bridge']):
                raise ValueError(f'external {name}: bridge name of 1 to 15 letters, digits, _ . -')


def ports(spec):
    """The (node, port) pairs taken by an exit, as by a cable."""
    return {(entry['node'], entry['port']) for entry in spec.get('external', [])}


def host_conflicts(spec, addresses=None, routes=None):
    """Exits whose NAT subnet is already used on this computer (an address or a route): the lab would take it over."""
    if not any(entry['mode'] == 'nat' for entry in spec.get('external', [])):
        return []  # nothing to compare: the computer is not asked
    from .runtime import run
    if addresses is None:
        addresses = json.loads(run(['ip', '-4', '-j', 'addr', 'show']).stdout)
    if routes is None:
        routes = json.loads(run(['ip', '-4', '-j', 'route', 'show', 'table', 'all']).stdout)
    used = [ipaddress.IPv4Interface(f'{a["local"]}/{a["prefixlen"]}').network
            for item in addresses for a in item.get('addr_info', []) if a.get('local')]
    used += [ipaddress.IPv4Network(r['dst'], strict=False) for r in routes
             if r.get('dst') not in (None, 'default') and r.get('type', 'unicast') == 'unicast'
             and not ipaddress.IPv4Network(r['dst'], strict=False).is_loopback]
    problems = []
    for entry in spec.get('external', []):
        if entry['mode'] == 'nat':
            network = ipaddress.IPv4Interface(entry['address']).network
            clash = next((str(u) for u in used if u.overlaps(network)), None)
            if clash:
                problems.append(f'{entry["name"]}: {network} overlaps {clash}, already used on this computer; '
                                'choose another subnet (10.250.0.0/24, 10.251.0.0/24…).')
    return problems


def _iptables(table, action, chain, rule, check=True):
    from .runtime import run
    return run(['iptables', '-w', '-t', table, action, chain, *rule, '-m', 'comment', '--comment', COMMENT], check=check)


def _ours(bridge):
    try:
        return Path('/sys/class/net', bridge, 'bridge').is_dir() and \
            Path('/sys/class/net', bridge, 'ifalias').read_text().strip() == ALIAS
    except OSError:
        return False


def _bridge_filtered():
    """Docker loads br_netfilter: bridged frames then cross iptables' FORWARD chain, whose policy it sets to DROP."""
    path = Path('/proc/sys/net/bridge/bridge-nf-call-iptables')
    return path.exists() and path.read_text().strip() == '1'


def connect(manager, spec):
    """Each exit: a veth whose inner end is the node's port, its outer end on this computer (NAT or bridge)."""
    from .runtime import RuntimeFailure, run
    from .spec import namespace, prefix
    indexes = {n['name']: (i, n) for i, n in enumerate(spec['nodes'])}
    records = manager.state.setdefault('external', [])
    for position, entry in enumerate(spec.get('external', [])):
        outer, inner = f'{prefix(spec)}x{position}', f'{prefix(spec)}x{position}i'
        if any(run(['ip', 'link', 'show', 'dev', name], check=False).returncode == 0 for name in (outer, inner)):
            raise RuntimeFailure('Host link name collision; refusing to replace it.')
        run(['ip', 'link', 'add', outer, 'type', 'veth', 'peer', 'name', inner])
        manager.state['host_links'].append(outer)
        record = {'name': entry['name'], 'mode': entry['mode'], 'host': outer, 'rules': []}
        records.append(record)
        manager.save()
        index, node = indexes[entry['node']]
        run(['ip', 'link', 'set', inner, 'netns', namespace(spec, index)])
        manager.ns(index, 'ip', 'link', 'set', inner, 'name', entry['port'])
        if node['runtime'] == 'firecracker':
            manager.ns(index, 'ip', 'link', 'set', entry['port'], 'up')
            manager.join_cable(index, entry['port'])
        if entry['mode'] == 'nat':
            network = str(ipaddress.IPv4Interface(entry['address']).network)
            record['address'] = entry['address']
            run(['ip', 'address', 'add', entry['address'], 'dev', outer])
            run(['ip', 'link', 'set', outer, 'up'])
            if FORWARDING.read_text().strip() != '1':
                from .runtime import STATE_ROOT
                (STATE_ROOT / 'external-forwarding').write_text('off before\n')  # the last lab out puts it back
                FORWARDING.write_text('1\n')
            rules = [('nat', 'POSTROUTING', ['-s', network, '!', '-d', network, '-j', 'MASQUERADE']),
                     ('filter', 'FORWARD', ['-i', outer, '-j', 'ACCEPT']),
                     ('filter', 'FORWARD', ['-o', outer, '-m', 'conntrack', '--ctstate', 'RELATED,ESTABLISHED', '-j', 'ACCEPT'])]
        else:
            bridge = entry['bridge']
            record['bridge'] = bridge
            if not Path('/sys/class/net', bridge).exists():
                run(['ip', 'link', 'add', bridge, 'type', 'bridge'])
                run(['ip', 'link', 'set', bridge, 'alias', ALIAS])
            elif not Path('/sys/class/net', bridge, 'bridge').is_dir():
                raise RuntimeFailure(f'{entry["name"]}: {bridge} exists on this computer and is not a bridge.')
            run(['ip', 'link', 'set', bridge, 'up'])
            run(['ip', 'link', 'set', outer, 'master', bridge])
            run(['ip', 'link', 'set', outer, 'up'])
            rules = [('filter', 'FORWARD', ['-i', bridge, '-o', bridge, '-j', 'ACCEPT'])] if _bridge_filtered() else []
        for table, chain, rule in rules:
            _iptables(table, '-I', chain, rule)  # first, ahead of ufw's or Docker's own FORWARD rules
            record['rules'].append([table, chain, rule])
            manager.save()


def _others_go_out(own):
    """Whether another running lab has a NAT exit (IP forwarding must then stay on)."""
    from .runtime import STATE_ROOT
    for path in STATE_ROOT.glob('*/state.json'):
        if path.parent.name == own:
            continue
        try:
            state = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if any(record.get('mode') == 'nat' for record in state.get('external', [])):
            return True
    return False


def disconnect(manager, state):
    """After the lab's links are gone: its iptables rules, a bridge it created and left empty, IP forwarding."""
    from .runtime import run
    errors = []
    for record in reversed(state.get('external', [])):
        for table, chain, rule in record.get('rules', []):
            if _iptables(table, '-C', chain, rule, check=False).returncode == 0:
                result = _iptables(table, '-D', chain, rule, check=False)
                if result.returncode:
                    errors.append(result.stderr.strip())
        bridge = record.get('bridge')
        if bridge and _ours(bridge):
            if not any(Path('/sys/class/net', bridge, 'brif').iterdir()):
                result = run(['ip', 'link', 'delete', bridge], check=False)
                if result.returncode:
                    errors.append(result.stderr.strip())
    from .runtime import STATE_ROOT
    marker = STATE_ROOT / 'external-forwarding'
    if any(r['mode'] == 'nat' for r in state.get('external', [])) and marker.exists() and not _others_go_out(manager.name):
        FORWARDING.write_text('0\n')  # a lab turned it on: the last one out turns it off
        marker.unlink()
    return errors


def describe(state):
    """What « status » says of the exits."""
    return [{key: record[key] for key in ('name', 'mode', 'host', 'address', 'bridge') if key in record}
            for record in state.get('external', [])]
