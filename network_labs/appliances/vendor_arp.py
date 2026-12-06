"""The ARP table on Junos, Huawei VRP, RouterOS, FortiOS and PAN-OS, as each prints it (IOS and EOS: ios_exec.arp).

The entries are what the node's guest kernel has resolved (« ip neigh »); while the lab is stopped, what its terminals'
pings and traceroutes resolved (draft_lab). VRP also lists the node's own addresses (type « I »), the other four only
what they learned.
"""
import ipaddress

COMMANDS = {'junos': ('show arp', 'show arp no-resolve'), 'vrp': ('display arp',), 'routeros': ('/ip arp print',),
            'fortios': ('get system arp',), 'panos': ('show arp all',)}


def wanted(syntax, command):
    """The ARP command COMMAND stands for in SYNTAX (all but PAN-OS take the start of each word: dis arp, sh arp, /ip arp pr),
    None for another command."""
    typed = ' '.join(command.split()).lower()
    for known in COMMANDS.get(syntax, ()):
        words, full = typed.split(), known.split()
        if typed == known or (syntax != 'panos' and len(words) == len(full) and all(f.startswith(w) for w, f in zip(words, full))):
            return known
    return None


def answer(console, command):
    """The console's ARP table for COMMAND; None when COMMAND is not one."""
    known = wanted(console.syntax, command)
    if known is None:
        return None
    return table(console.syntax, known, console.node(), console.query('addresses'), console.query('neighbors'))


def _entries(node, addresses_text, neighbors_text):
    """(own, learned): own [(ip, mac, port)] for each address of the node's ports, learned [(ip, mac, port, state)]."""
    from .pc_commands import interfaces, neighbors
    ports = {*(node.get('interfaces') or {}), *(node.get('subinterfaces') or {})}  # a subinterface's too (Gi0/0/0.10)
    own = [(address.ip, item['mac'], item['name']) for item in interfaces(addresses_text) if item['mac'] and item['name'] in ports
           for address in item['addresses']]
    learned = [(ipaddress.IPv4Address(e['address']), e['mac'], e['port'], e['state']) for e in neighbors(neighbors_text)
               if e['port'] in ports and ':' not in e['address']]
    return sorted(own), sorted(learned)


def table(syntax, command, node, addresses_text, neighbors_text):
    from .vendor_show import _names
    own, learned = _entries(node, addresses_text, neighbors_text)
    name = _names(node, full=False)
    if syntax == 'junos':
        return _junos(learned, name, resolve=command == 'show arp')
    if syntax == 'vrp':
        return _vrp(own, learned, name)
    if syntax == 'routeros':
        lines = ['Flags: X - disabled, I - invalid, H - DHCP, D - dynamic, P - published, C - complete',
                 f' #    {"ADDRESS":<16}{"MAC-ADDRESS":<18}INTERFACE']
        lines += [f'{index:>2} DC {str(ip):<16}{mac.upper():<18}{name(port)}' for index, (ip, mac, port, _) in enumerate(learned)]
        return '\n'.join(lines)
    if syntax == 'fortios':
        lines = [f'{"Address":<18}{"Age(min)":<11}{"Hardware Addr":<19}Interface']
        return '\n'.join(lines + [f'{str(ip):<18}{"0":<11}{mac} {name(port)}' for ip, mac, port, _ in learned])
    return _panos(learned, name)


def _junos(learned, name, resolve):
    """« show arp »: MAC first, the address again as its name (no reverse DNS here) unless « no-resolve », the unit."""
    def unit(port):
        return name(port) if '.' in port else name(port) + '.0'
    head = f'{"MAC Address":<18}{"Address":<16}' + (f'{"Name":<26}' if resolve else '') + f'{"Interface":<24}Flags'
    lines = [head]
    for ip, mac, port, state in learned:
        flags = 'permanent' if state == 'PERMANENT' else 'none'
        lines.append(f'{mac:<18}{str(ip):<16}' + (f'{str(ip):<26}' if resolve else '') + f'{unit(port):<24}{flags}')
    return '\n'.join(lines + [f'Total entries: {len(learned)}'])


def _vrp_mac(mac):
    digits = mac.replace(':', '').lower()
    return '-'.join(digits[i:i + 4] for i in range(0, 12, 4))


def _vrp(own, learned, name):
    """« display arp » on an AR router, by address: its own addresses (I), the dynamic entries (D, 20 minutes left), the
    static ones (S)."""
    rows = [(ip, f'{str(ip):<16}{_vrp_mac(mac):<16}{"":<10}{"I -":<12}{name(port)}') for ip, mac, port in own]
    for ip, mac, port, state in learned:
        expire, kind = ('', 'S--') if state == 'PERMANENT' else ('20', 'D-0')
        rows.append((ip, f'{str(ip):<16}{_vrp_mac(mac):<16}{expire:<10}{kind:<12}{name(port)}'))
    static = sum(state == 'PERMANENT' for *_, state in learned)
    rule = '-' * 78
    lines = [f'{"IP ADDRESS":<16}{"MAC ADDRESS":<16}{"EXPIRE(M)":<10}{"TYPE":<12}{"INTERFACE":<15}VPN-INSTANCE',
             f'{"":<42}VLAN/CEVLAN PVC', rule, *[row for _, row in sorted(rows)], rule,
             f'{"Total:" + str(len(rows)):<16}{"Dynamic:" + str(len(learned) - static):<16}{"Static:" + str(static):<13}'
             f'Interface:{len(own)}']
    return '\n'.join(lines)


def _panos(learned, name):
    """« show arp all »: the table's limits, then one row per entry (c: complete, ttl in seconds)."""
    lines = ['', f'{"maximum of entries supported :":<36}2500', f'{"default timeout:":<36}1800 seconds',
             f'{"total ARP entries in table :":<36}{len(learned)}', f'{"total ARP entries shown :":<36}{len(learned)}',
             'status: s - static, c - complete, e - expiring, i - incomplete', '',
             f'{"interface":<18}{"ip address":<16}{"hw address":<18}{"port":<18}{"status":<9}ttl', '-' * 80]
    for ip, mac, port, state in learned:
        status = 's' if state == 'PERMANENT' else 'c'
        lines.append(f'{name(port):<18}{str(ip):<16}{mac:<18}{name(port):<20}{status:<7}{1800}')
    return '\n'.join(lines)
