"""A Linux PC's « ip addr », « ip link » and « ifconfig », as the guest's BusyBox prints them.

Both read the guest's own « ip addr » and /proc/net/dev while the lab runs, and the project's model while it is stopped: the
same interfaces, MAC addresses and addresses, and no traffic yet, so every counter reads zero.
"""
import ipaddress
import re

OBJECTS = ('address', 'route', 'link', 'neigh')
# ifconfig's flags in the order BusyBox prints them (RUNNING is « ip »'s LOWER_UP).
FLAGS = ('UP', 'BROADCAST', 'DEBUG', 'LOOPBACK', 'POINTOPOINT', 'NOTRAILERS', 'RUNNING', 'NOARP', 'PROMISC', 'ALLMULTI', 'SLAVE',
         'MASTER', 'MULTICAST', 'DYNAMIC')
SCOPES = {'global': 'Global', 'link': 'Link', 'host': 'Host', 'site': 'Site'}
LINKS = {'link/ether': 'Ethernet', 'link/loopback': 'Local Loopback', 'link/sit': 'IPv6-in-IPv4', 'link/ipip': 'IPIP Tunnel'}


def parse(words):
    """(object, family, device) for « ip [-4|-6] OBJECT [show|list] [[dev] NAME] », OBJECT one of OBJECTS, family '4', '6' or
    None, device None for every interface. BusyBox takes any start of a word (ip a, ip r, ip addr sh). None for another
    command or a change (« ip addr add … » is applied elsewhere)."""
    if words[:1] != ['ip'] or len(words) < 2:
        return None
    rest, family = words[1:], None
    if rest[0] in ('-4', '-6'):
        family, rest = rest[0][1], rest[1:]
    if not rest:
        return None
    found = 'neigh' if rest[0] in ('neighbor', 'neighbour') else next((name for name in OBJECTS if name.startswith(rest[0])), None)
    rest = rest[1:]
    if rest and any(verb.startswith(rest[0]) for verb in ('show', 'list', 'lst')):
        rest = rest[1:]
    device = None
    if found in ('address', 'link') and rest:
        if rest[0] == 'dev':
            rest = rest[1:]
        if len(rest) != 1:
            return None
        device, rest = rest[0], []
    if found is None or rest or (found in ('route', 'neigh') and family == '6'):
        return None
    return found, family, device


def blocks(addresses_text):
    """[(name, lines)]: each interface of « ip addr », its header line first."""
    found = []
    for line in addresses_text.splitlines():
        header = re.match(r'^\d+: ([^:@]+)', line)
        if header:
            found.append((header[1], [line]))
        elif found and line.strip():
            found[-1][1].append(line)
    return found


def view(addresses_text, family=None, device=None, link=False):
    """« ip addr » (« ip -4 addr »: the IPv4 addresses only, « -6 »: IPv6) or « ip link », of one interface or all."""
    chosen = [(name, lines) for name, lines in blocks(addresses_text) if device in (None, name)]
    if not chosen:
        raise ValueError(f"ip: can't find device '{device}'")
    shown = []
    for _, (header, *details) in chosen:
        kept, keep = [], False
        for line in details:
            kind = line.split()[0]
            if kind.startswith('link/'):
                keep = link or family is None
            elif kind in ('inet', 'inet6'):
                keep = not link and family in (None, '4' if kind == 'inet' else '6')
            if keep:  # an address's « valid_lft … » line goes with it
                kept.append(line)
        if kept or family is None:
            shown += [header, *kept]
    return '\n'.join(shown)


def _after(words, key):
    return words[words.index(key) + 1] if key in words[:-1] else None


def _interface(lines):
    """{'flags', 'mtu', 'qlen', 'link', 'mac', 'inet': (address, broadcast) or None, 'inet6': [(address, scope)]}."""
    header = re.match(r'^\d+: [^:]+: <([^>]*)>(.*)', lines[0])
    rest = header[2].split() if header else []
    item = {'flags': set(header[1].split(',')) if header else set(), 'mtu': _after(rest, 'mtu'), 'qlen': _after(rest, 'qlen'),
            'link': None, 'mac': None, 'inet': None, 'inet6': []}
    for line in lines[1:]:
        words = line.split()
        if words[0].startswith('link/'):
            item['link'], item['mac'] = words[0], words[1] if words[0] == 'link/ether' and len(words) > 1 else None
        elif words[0] == 'inet' and len(words) > 1 and item['inet'] is None:  # ifconfig shows the first, the primary one
            item['inet'] = (ipaddress.IPv4Interface(words[1]), _after(words, 'brd'))
        elif words[0] == 'inet6' and len(words) > 1:
            item['inet6'].append((words[1], _after(words, 'scope') or 'global'))
    return item


def _counters(dev_text):
    """{interface: the sixteen numbers of its /proc/net/dev line}."""
    found = {}
    for line in dev_text.splitlines()[2:]:
        name, _, values = line.partition(':')
        numbers = [int(value) for value in values.split()] if values else []
        if len(numbers) >= 16:
            found[name.strip()] = numbers
    return found


def _scaled(count):
    """« (1.1 KiB) »: the bytes in the largest unit reached, one decimal truncated, as BusyBox's print_bytes_scaled()."""
    value, tenth, unit = count, 0, ''
    for name in ('Ki', 'Mi', 'Gi', 'Ti'):
        if value >= 1024:
            value, tenth, unit = value // 1024, (value % 1024) * 10 // 1024, name
    return f'({value}.{tenth} {unit}B)'


def _ifconfig_block(name, item, numbers):
    flags = set(item['flags'])
    if 'LOWER_UP' in flags and 'NO-CARRIER' not in flags:
        flags.add('RUNNING')
    loopback = item['link'] == 'link/loopback' or 'LOOPBACK' in flags
    title = 'Local Loopback' if loopback else LINKS.get(item['link'] or 'link/ether', 'UNSPEC')
    lines = [f'{name:<9} Link encap:{title}' + (f'  HWaddr {item["mac"].upper()}' if item['mac'] else '')]
    if item['inet']:
        address, broadcast = item['inet']
        bcast = f'  Bcast:{broadcast or "0.0.0.0"}' if 'BROADCAST' in flags else ''  # 0.0.0.0: an address added without one
        lines.append(f'          inet addr:{address.ip}{bcast}  Mask:{address.netmask}')
    lines += [f'          inet6 addr: {address} Scope:{SCOPES.get(scope, "Unknown")}' for address, scope in item['inet6']]
    mtu = item['mtu'] or (65536 if loopback else 1500)
    lines.append('          ' + ''.join(f'{flag} ' for flag in FLAGS if flag in flags) + f' MTU:{mtu}  Metric:1')
    rx_bytes, rx_packets, rx_errors, rx_dropped, rx_overruns, rx_frame = numbers[:6]
    tx_bytes, tx_packets, tx_errors, tx_dropped, tx_overruns, collisions, carrier = numbers[8:15]
    return lines + [f'          RX packets:{rx_packets} errors:{rx_errors} dropped:{rx_dropped} overruns:{rx_overruns} frame:{rx_frame}',
                    f'          TX packets:{tx_packets} errors:{tx_errors} dropped:{tx_dropped} overruns:{tx_overruns} carrier:{carrier}',
                    f'          collisions:{collisions} txqueuelen:{item["qlen"] or 1000}',
                    f'          RX bytes:{rx_bytes} {_scaled(rx_bytes)}  TX bytes:{tx_bytes} {_scaled(tx_bytes)}', '']


def ifconfig(addresses_text, dev_text, words):
    """« ifconfig » (the interfaces that are up), « ifconfig -a » (all of them) or « ifconfig NAME »: in name order, as
    BusyBox sorts its list (eth0, eth1, eth10, eth2… lo), each followed by an empty line."""
    everything = words == ['-a']
    device = words[0] if words and not everything else None
    interfaces = {name: _interface(lines) for name, lines in blocks(addresses_text)}
    if device is not None and device not in interfaces:
        raise ValueError(f'ifconfig: {device}: error fetching interface information: Device not found')
    counters = _counters(dev_text)
    shown = []
    for name in sorted(interfaces):
        if device in (None, name) and (device or everything or 'UP' in interfaces[name]['flags']):
            shown += _ifconfig_block(name, interfaces[name], counters.get(name, [0] * 16))
    return '\n'.join(shown)
