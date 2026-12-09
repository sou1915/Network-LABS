"""An interactive terminal for one running micro-VM, in its vendor's style, run as root in a real terminal window.

A modelled router gets its vendor's prompt and modes: show commands and ping read the running guest; configuration
lines are collected while in configuration mode and applied live when it ends (IOS/EOS « end », VRP « return »,
Junos and PAN-OS « commit », a FortiOS « config … end » block, a RouterOS line): static routes, gateway, OSPF,
BGP and access lists change on the running router, and a firewall policy on a firewall. A host gets a small shell
with BusyBox's own output: ping, ip addr, ip route. There is still no shell in the guest: every command is one of
the agent's typed requests. The lab lock is held only while a command runs, so the workbench keeps working.
"""
import ipaddress
import re

from . import command_catalogue, vendor_config, vendor_routeros, vendor_show
from .junos_console import JunosConsole

CLEAR = '\f'  # a reply that empties the terminal's screen (cls on Windows, clear on Linux)
# What « ver » and the Command Prompt's first lines say, per Windows model.
WINDOWS_VERSIONS = {'windows-11': '10.0.22631.4460', 'windows-10': '10.0.19045.5131', 'windows-server': '10.0.20348.2849'}

# VRP's names in a view's prompt: a port's full name (vendor_config.vrp_name), its logical interfaces as it writes them.
VRP_LOGICAL = {'vlanif': 'Vlanif', 'loopback': 'LoopBack', 'eth-trunk': 'Eth-Trunk', 'tunnel': 'Tunnel', 'null': 'NULL'}


def vrp_view_name(node, typed):
    """The interface a VRP view is in, as its prompt shows it: g0/0/1, GE0/0/1 or « GigabitEthernet 0/0/1 » give
    GigabitEthernet0/0/1, « vlanif 10 » Vlanif10. Another name stays as typed."""
    from .native_models import port_names
    try:
        label = port_names(node)[vendor_config._port(node, typed)]
    except (ValueError, KeyError):
        label = None
    if label:
        return vendor_config.vrp_name(label)
    match = re.fullmatch(r'([A-Za-z-]+?)(\d[\d/.:]*)', typed)
    return VRP_LOGICAL.get(match[1].lower(), match[1]) + match[2] if match else typed


VRP_BLOCK_VIEWS = ('acl-basic', 'acl-adv', 'ip-pool', 'rip', 'ui', 'aaa', 'vlan')  # views headed by their own line
# VRP's output filters on a display, their keywords abbreviated or not: « | i ip », « | exclude ^ », « | begin rip ».
VRP_FILTER = re.compile(r'(\S+\s.+?)\s*\|\s*(b|be|beg|begi|begin|e|ex|exc|excl|exclu|exclud|exclude|'
                        r'i|in|inc|incl|inclu|includ|include)\s+(.+)', re.IGNORECASE)
# A value the parser could not read (an address, a mask, a number): VRP's « Wrong parameter », the caret under it.
VRP_WRONG_VALUE = re.compile(r'octets? |netmask|does not appear to be|Only decimal digits|Leading zeros|invalid literal|'
                             r'not permitted in|has host bits set|Expected at most')


def vrp_view_label(mode, words):
    """What VRP's prompt shows for the view WORDS enter (MODE is the catalogue's name for it; interfaces and OSPF areas
    aside): acl-basic-2000, acl-adv-WEB, ip-pool-LAN, rip-1, ui-vty0-4, ui-console0, aaa, vlan10, ospf-1, bgp."""
    low = [word.lower() for word in words]
    if mode in ('acl-basic', 'acl-adv'):
        return f'{mode}-{words[2] if low[1] in ("number", "name") else words[1]}'
    if mode == 'ip-pool':
        return f'ip-pool-{words[2]}'
    if mode == 'rip':
        return f'rip-{int(words[1]) if len(words) > 1 else 1}'
    if mode == 'ui':
        kind = 'console' if low[1].startswith('con') else 'vty'
        return f'ui-{kind}{int(words[2])}' + (f'-{int(words[3])}' if len(words) > 3 else '')
    if mode == 'vlan':
        return f'vlan{int(words[1])}'
    return {'ospf': f'ospf-{words[1] if len(words) > 1 else 1}', 'bgp': 'bgp', 'bgp-af-ipv4': 'bgp-af-ipv4', 'aaa': 'aaa'}[mode]


def vrp_blocks(text):
    """display current-configuration's blocks (each a list of lines), without the « # » between them nor the notice that
    the node runs Linux, not VRP."""
    blocks, block = [], []
    for line in text.split('\n'):
        if line in ('#', 'return'):
            blocks.append(block)
            block = []
        elif not line.startswith('# '):
            block.append(line)
    return [found for found in blocks + [block] if found]


def vrp_view_header(context, label):
    """The line display current-configuration heads the view's block with (a named ACL's: its start, VRP adds the
    number): « acl number 3000 », « acl name WEB », « ip pool LAN », « rip 1 », « user-interface vty 0 4 », « vlan 10 »."""
    if context in ('acl-basic', 'acl-adv'):
        name = label.split('-', 2)[2]
        return f'acl number {name}' if name.isdigit() else f'acl name {name} '
    if context == 'ui':
        match = re.fullmatch(r'ui-(vty|console)(\d+)(?:-(\d+))?', label)
        return f'user-interface {"con" if match[1] == "console" else "vty"} {match[2]}' + (f' {match[3]}' if match[3] else '')
    prefix = {'ip-pool': 'ip-pool-', 'rip': 'rip-', 'vlan': 'vlan'}.get(context)
    return {'ip-pool': 'ip pool ', 'rip': 'rip ', 'vlan': 'vlan '}[context] + label[len(prefix):] if prefix else label


# The PC commands that need a destination: typed without one, the PC says so (they exist, on Linux as on Windows).
TARGETED = {'ping': 'ping 192.0.2.1', 'traceroute': 'traceroute 192.0.2.1', 'tracert': 'tracert 192.0.2.1',
            'pathping': 'pathping 192.0.2.1', 'nslookup': 'nslookup www.lab.local', 'telnet': 'telnet 192.0.2.1',
            'ssh': 'ssh -l admin 192.0.2.1', 'curl': 'curl http://192.0.2.1/', 'wget': 'wget -qO- http://192.0.2.1/'}
def windows_unknown(command):
    """What cmd.exe says of a command it does not know, then what this Windows PC knows."""
    return (f"'{command.split()[0]}' n’est pas reconnu en tant que commande interne\nou externe, un programme exécutable ou "
            'un fichier de commandes.\n(Network LABS : ipconfig, ping, tracert, pathping, nslookup, netstat, route print, '
            'arp -a, netsh, telnet, ssh, curl, hostname, ver, cls, exit · « help » : la liste.)')


IOS_PLAIN = ('Command rejected', 'Default VLAN ', 'Bad mask ', 'Not a valid host address - ')  # IOS prints these
# refusals as they are, without « % »


def ios_error(message):
    return message if message.startswith(IOS_PLAIN) else '% ' + message


# RouterOS's own replies to a line it refuses, printed as they are (the lab's own reasons keep their « % »).
ROUTEROS_REPLIES = ('input does not match any value of', 'invalid value for argument', 'no such item', 'failure:',
                    'expected end of command', 'syntax error', 'bad command name', 'ambiguous value')


def routeros_error(message):
    """A refused RouterOS line as RouterOS says it: each line is applied on its own, so its « Ligne 1 : … » is left out."""
    if message.startswith('Ligne ') and '\n' in message:
        message = message.split('\n', 1)[1]
    if message.startswith(ROUTEROS_REPLIES):
        return message
    return '% ' + message.replace('\n', '\n% ')


class Console(JunosConsole):
    def __init__(self, lab, node, manager_factory=None):
        from .runtime import Manager
        self.lab, self.name = lab, node
        self.factory = manager_factory or Manager
        self.mode = 'exec'  # exec, enable, config
        self.pending = []
        self.depth = 0  # FortiOS « config » blocks
        self.context = None  # configuration sub-mode (IOS config-if, VRP interface…), from the command catalogue
        self.label = ''  # what the prompt shows for it on VRP (GE0/0/0, ospf-1, bgp…)
        self.spec = None
        self.base = None  # IOS: the lab when « configure terminal » was typed; the block typed since applies onto it
        node = self.node()
        self.syntax = vendor_config.dialect(node) if node['role'] != 'host' else None
        from .service_commands import windows
        self.windows = self.syntax is None and windows(node)  # a Windows PC or server: its Command Prompt, C:\>
        self.catalogue_node = node
        from . import ios_store
        self.hostname = ios_store.hostname(node)
        self.typed, self.clock_offset, self.started = [], 0.0, __import__('time').monotonic()
        self.ros_menu = ''  # the RouterOS menu the prompt is in (« ip address »: [admin@R1] /ip address>), '' the root
        self.shift = 0  # how far the RouterOS line, read from the root, puts each word from where it was typed
        self.attempts = 0
        self.remote = self.remote_address = self.login_state = None  # telnet / ssh into another device
        self.dialog = None  # the questions of « copy running-config tftp: » (service_commands)
        self.vty = False  # this console is a telnet / ssh session (IOS's vty rules): {'user', 'from'} then
        # A console line with « login » and a password asks for it first, as IOS does.
        self.awaiting = 'login' if self.syntax in ('ios', 'eos') and ios_store.console_login(node) else None

    # ---- the running lab ----

    def manager(self):
        return self.factory(self.lab)

    def node(self, spec=None):
        if spec is None:
            with self.manager().locked() as manager:
                spec = manager.read()['spec']
        node = next((n for n in spec['nodes'] if n['name'] == self.name), None)
        if node is None:
            raise ValueError(f'Nœud inconnu dans le lab {self.lab} : {self.name}')
        if node['runtime'] != 'firecracker':
            raise ValueError('Ce terminal sert aux micro-VM ; un nœud OCI ouvre son shell Linux.')
        return node

    def observe(self):
        """The node as it runs (or as the project says, the lab stopped); a port with no cable is down, as on IOS (its
        guest device stays administratively up)."""
        with self.manager().locked() as manager:
            manager.state = None
            observation = manager.observe_node(self.name)
            spec = manager.read()['spec']
        cabled = {end[1] for link in spec['links'] for end in link if end[0] == self.name}
        for interface in observation.get('interfaces', []):
            port = interface['port'].split('.')[0]
            if port.startswith('eth') and port not in cabled:
                interface['up'] = False
        return observation

    def ping(self, destination, count=5):
        """COUNT echoes (any number: the runtime sends five at most per request, Windows' « -n 8 » takes two)."""
        replies, result = [], None
        while count > 0:
            with self.manager().locked() as manager:
                manager.state = None
                result = manager.ping_node(self.name, destination, count=min(5, count))
            replies += [dict(reply, sequence=len(replies) + index) for index, reply in enumerate(result['replies'])]
            count -= 5
        return dict(result, replies=replies)

    def guest(self, operation, **values):
        """One request to this running PC's agent (its netstat tables, a DHCP renew or release); ValueError('stopped') while
        the lab is stopped."""
        from .guest_startup import query
        with self.manager().locked() as manager:
            if hasattr(manager, 'query_node'):
                raise ValueError('stopped')
            return query(manager.directory / self.name / 'guest.vsock', operation, **values)

    def counters(self):
        """The running guest's /proc/net/dev; '' while the lab is stopped: no traffic yet, ifconfig's counters read zero."""
        try:
            return self.guest('procnet-dev')
        except ValueError as error:
            if str(error) == 'stopped':
                return ''
            if 'unsupported operation' in str(error):
                from .pc_net import OLD_DISK
                raise ValueError(OLD_DISK) from None
            raise

    def node_change(self, mutate):
        """MUTATE a copy of this node, then bring the running node (or the project, the lab stopped) to it: the message."""
        import copy
        with self.manager().locked() as manager:
            manager.state = None
            spec = manager.read()['spec']
            wanted = copy.deepcopy(self.node(spec))
            mutate(wanted)
            return self.change(manager, spec, wanted)

    def dhcp_bindings(self):
        """[{'address', 'mac', 'hostname'}] this node's DHCP server has given: the guest's lease file, or the model's leases
        (the stopped lab's: the MAC the client's port will have, no host name, as BusyBox's client sends none)."""
        from .dhcp import pool_network, pools, with_pool
        node = self.node()
        if not pools(node):
            return []
        networks = [pool_network(with_pool(node, pool)) for pool in pools(node)]  # every pool: one per LAN or VLAN
        with self.manager().locked() as manager:
            if hasattr(manager, 'query_node'):  # the lab is stopped: the leases the network model gives, to each client's port
                from . import network_model
                from .draft_lab import port_mac
                spec = manager.read()['spec']
                model, nodes = network_model.Model(spec), {n['name']: n for n in spec['nodes']}
                return [{'address': str(lease.ip), 'mac': port_mac(nodes[name], port) or '', 'hostname': ''}
                        for (name, port), (lease, _) in model.leases.items() if any(lease.ip in network for network in networks)]
            from .guest_startup import leases
            socket = manager.directory / self.name / 'guest.vsock'
            return [row for pool in pools(node) for row in leases(socket, pool['interface'])]

    # ---- telnet / ssh into another device ----

    def remote_open(self, command):
        """« telnet A » / « ssh -l USER A »: IOS's answer, and the login (or the session) it starts."""
        from . import ios_store, network_model, remote_login
        kind, user, address = remote_login.parse(command)
        try:
            address = str(ipaddress.IPv4Address(address))
        except ValueError:
            return '% Unknown command or computer name, or unable to find computer address'
        trying = f'Trying {address} ...' if kind == 'telnet' else ''
        if self.syntax == 'vrp':  # VRP's client: « Trying … », « Press CTRL+K to abort », then « Connected to … »
            trying = f'Trying {address} ...\nPress CTRL+K to abort'
        if self.syntax == 'routeros':  # RouterOS's client, a Unix telnet: « Trying A... », « Connected to A. »
            trying = f'Trying {address}...' if kind == 'telnet' else ''
        spec = self.spec_now()
        target = remote_login.owner(spec, address)
        model = network_model.Model(spec)
        # The address must answer for real (a ping through the running guests), and no list may drop the connection.
        answered = target is not None and any(r['ok'] for r in self.ping(address, count=2)['replies'])
        if not answered or not model.ping(self.name, address, 'tcp', 23 if kind == 'telnet' else 22)[0]:
            return '\n'.join(filter(None, [trying, remote_login.TIMED_OUT]))
        why = remote_login.opening(kind, target, model.source_address(self.name, ipaddress.IPv4Address(address)))
        if why == remote_login.REFUSED:
            return '\n'.join(filter(None, [trying, why]))
        opened = [f'{trying}Open'] if kind == 'telnet' else []
        if self.syntax == 'vrp':
            opened = [trying, f'Connected to {address} ...']
        if self.syntax == 'routeros' and kind == 'telnet':
            opened = [trying, f'Connected to {address}.', "Escape character is '^]'."]
        if why:
            return '\n'.join(opened + ['', why, '', f'[Connection to {address} closed by foreign host]'])
        banner = ios_store.banner(target)
        verification = 'Login authentication' if remote_login.huawei(target) else 'User Access Verification'
        if remote_login.mikrotik(target):  # RouterOS's telnet server names itself, then asks « Login: »
            from .vendor_status import ROUTEROS_VERSION
            banner, verification = None, f'MikroTik v{ROUTEROS_VERSION}'
        opened += ([banner] if banner else []) + (['', verification, ''] if kind == 'telnet' else [''])
        login = remote_login.login(target)
        source = model.source_address(self.name, ipaddress.IPv4Address(address))
        state = {'kind': kind, 'target': target['name'], 'address': address, 'user': user, 'attempts': 0, 'login': login,
                 'from': str(source) if source else '', 'mikrotik': remote_login.mikrotik(target),
                 'stage': 'username' if login == 'local' and (kind == 'telnet' or user is None) else 'password'}
        if login is None:  # no « login » on the vty lines: straight in
            self.remote_start(state)
        else:
            self.login_state = state
        return '\n'.join(opened)

    def remote_login(self, typed):
        """A line typed at the Username: / Password: of a telnet or ssh login: three tries, as IOS."""
        from . import remote_login
        state = self.login_state
        if state['stage'] == 'username':
            state['user'], state['stage'] = typed.strip(), 'password'
            return ''
        target = next(n for n in self.spec_now()['nodes'] if n['name'] == state['target'])
        local = state['login'] == 'local'
        if (remote_login.user_ok(target, state['user'], typed, state['kind']) if local else typed == remote_login.line_password(target)):
            self.login_state = None
            self.remote_start(state)
            return ''
        state['attempts'] += 1
        rejected = 'Error: Local authentication is rejected.' if remote_login.huawei(target) else None
        if state.get('mikrotik'):
            rejected = 'Login failed, incorrect username or password'
        if state['attempts'] < 3:
            state['stage'] = 'username' if local and state['kind'] == 'telnet' else 'password'
            return rejected + '\n' if rejected else '% Login invalid\n' if local else ''
        self.login_state = None
        refused = rejected or ('% Login invalid' if local else '% Bad passwords')
        return refused + f'\n\n[Connection to {state["address"]} closed by foreign host]'

    def remote_start(self, state):
        remote = Console(self.lab, state['target'], self.factory)
        remote.awaiting, remote.vty = None, {'user': state['user'] or '', 'from': state['from']}
        self.remote, self.remote_address = remote, state['address']

    def trace(self, destination):
        with self.manager().locked() as manager:
            manager.state = None
            return manager.trace_node(self.name, destination)

    def traceroute(self, syntax, command):
        """The reply to a traceroute / tracert line, or None when COMMAND is not one."""
        from . import trace
        matched, destination = trace.parse(syntax, command)
        if not matched:
            return None
        if destination is None:
            return trace.unknown(syntax, command)
        from .service_commands import windows
        return trace.text(syntax, self.trace(destination), command, french=syntax == 'host' and windows(self.node()))

    def service(self, operation, values=None):
        """(exit code, output) of a service request in the running guest (a DNS query, an HTTP GET, a syslog datagram…);
        None while the lab is stopped, the caller then answers from the project."""
        with self.manager().locked() as manager:
            if hasattr(manager, 'query_node'):
                return None
            from .guest_control import request
            result = request(manager.directory / self.name / 'guest.vsock', operation, service=values, timeout=8)
            return result['exit_code'], result['output']

    def query(self, operation):
        from .guest_startup import query
        with self.manager().locked() as manager:
            if hasattr(manager, 'query_node'):  # the project, while the lab is stopped (draft_lab.DraftLab)
                return manager.query_node(self.name, operation)
            return query(manager.directory / self.name / 'guest.vsock', operation)

    # ---- prompt ----

    def prompt(self):
        if self.remote is not None:
            return self.remote.prompt()
        if self.login_state is not None:
            asks = 'Login: ' if self.login_state.get('mikrotik') else 'Username: '  # RouterOS's « Login: »
            return asks if self.login_state['stage'] == 'username' else 'Password: '
        name = self.name
        if self.syntax is None:
            return 'C:\\>' if self.windows else f'root@{name}:~# '
        if self.syntax in ('ios', 'eos'):  # IOS types straight after the prompt, without a space
            if self.awaiting:
                return 'Password: '
            if self.dialog:
                return self.dialog['steps'][0][1]
            name = self.hostname
            shown = {'config-rip': 'config-router', 'config-eigrp': 'config-router'}.get(self.context, self.context)
            config = f'{name}({shown or "config"})#'
            return {'exec': f'{name}>', 'enable': f'{name}#', 'config': config}[self.mode]
        if self.syntax == 'vrp':  # typed straight after it, as on a Huawei console: <R1>display version
            name = self.hostname
            return f'[{name}{"-" + self.label if self.label else ""}]' if self.mode == 'config' else f'<{name}>'
        if self.junos_question:
            return 'Exit with uncommitted changes? [yes,no] (yes) '
        if self.syntax in ('junos', 'panos'):
            return f'admin@{name}' + ('# ' if self.mode == 'config' else '> ')
        if self.syntax == 'routeros':  # the user and the menu, as RouterOS 6 shows them: [admin@R1] /ip address>
            user = (self.vty or {}).get('user') or 'admin'
            return f'[{user}@{name}] ' + (f'/{self.ros_menu}' if self.ros_menu else '') + '> '
        return vendor_show.PROMPTS[self.syntax].format(name) + ' '

    # ---- one line ----

    def line(self, text):
        """The reply to one typed line ('' for none); raises EOFError to close the terminal."""
        if self.remote is not None:  # inside telnet / ssh: the other device answers, « exit » comes back here
            try:
                return self.remote.line(text)
            except EOFError:
                address, self.remote = self.remote_address, None
                return f'\n[Connection to {address} closed by foreign host]'
        if self.login_state is not None:
            return self.remote_login(text)
        if self.junos_question:
            return self.junos_answer(text)
        if self.syntax in ('ios', 'eos'):
            reply = self.ios_line(text)
            from .service_commands import logged
            logged(self, reply)  # the log messages: in the buffer, and to the « logging host » collectors
            return reply
        command = ' '.join(text.split())
        low = command.lower()
        if not command:
            return ''
        if self.mode != 'config' and (low in ('exit', 'quit', 'logout') or self.syntax == 'routeros' and low == '/quit'):
            raise EOFError  # as on a real console: exit ends the session (disable goes back to user mode)
        if low == '?' and self.syntax == 'routeros' and self.ros_menu:
            return self.context_help('/' + self.ros_menu)  # « ? » in a menu: its commands
        if low in ('?', 'help'):
            return self.help()
        if low.startswith(('help ', '? ')):
            return self.topic_help(command.split(None, 1)[1])
        self.as_typed = text.strip()  # where each word stands on the line (carets, columns)
        if self.syntax == 'routeros':
            reply, command = self.routeros_line(text.strip())
            if reply is not None:
                return reply
            low = command.lower()
        if command.endswith('?'):
            return self.context_help(command[:-1])
        if self.syntax is None:
            return self.host(command, low)
        if self.mode == 'config' and low.startswith('do '):
            # « do show … » from configuration, as on IOS, which has applied every line typed so far.
            applied = self.apply(quiet=True) if self.syntax in ('ios', 'eos', 'vrp') else ''
            shown = self.execute(command[3:].strip())
            return '\n'.join(part for part in (applied, shown) if part)
        if self.mode == 'config' and self.syntax in ('ios', 'eos', 'vrp'):
            command = command_catalogue.expand(self.catalogue_node, command)
            low = command.lower()
        if self.mode == 'config' and self.syntax == 'vrp' and low.startswith(('display ', 'ping ', 'tracert ')):
            return self.vrp_display(command, low)  # VRP displays, pings and traces from any view, no « do »: never configuration
        if self.mode == 'config' or self.entering(low):
            return self.configure(command, low)
        return self.execute(command)

    # ---- Cisco IOS (and Arista EOS), as Packet Tracer and the real CLI behave ----

    def shown(self, reply):
        """REPLY as the terminal prints it: on a Windows PC, an empty line before the next prompt, as cmd.exe leaves one."""
        shell = self.windows and self.remote is None and self.login_state is None
        return reply + '\n' if shell and reply and reply != '\f' else reply

    def greeting(self):
        """What the console shows before its first prompt: the banner motd, then the login (as IOS)."""
        from . import ios_store
        if self.windows:
            return f'Microsoft Windows [version {WINDOWS_VERSIONS.get(self.node().get("model"), WINDOWS_VERSIONS["windows-11"])}]\n' \
                   '(c) Microsoft Corporation. Tous droits réservés.\n'
        if self.syntax not in ('ios', 'eos'):
            return ''
        node = self.node()
        parts = [ios_store.banner(node)] if ios_store.banner(node) else []
        if self.awaiting == 'login':
            parts.append('\nUser Access Verification\n')
        return '\n'.join(parts)

    def password(self, typed):
        """The line typed at « Password: » (console login or enable): three tries, as IOS."""
        from . import ios_store
        node = self.node()
        good = typed == ios_store.console_login(node) if self.awaiting == 'login' else bool(ios_store.check_enable(node, typed))
        if good:
            self.mode = 'enable' if self.awaiting == 'enable' else self.mode
            self.awaiting, self.attempts = None, 0
            return ''
        self.attempts += 1
        if self.attempts < 3:
            return ''
        failed, self.awaiting, self.attempts = self.awaiting, None, 0
        if failed == 'login':
            self.awaiting = 'login'
            return '% Bad passwords'
        return '% Bad secrets'

    def node_now(self):
        return self.node()

    def running(self):
        """True when this console reaches a running micro-VM (False: the project, the lab stopped)."""
        with self.manager().locked() as manager:
            return not hasattr(manager, 'query_node')

    def spec_now(self):
        with self.manager().locked() as manager:
            return manager.read()['spec']

    def uptime(self):
        minutes = int((__import__('time').monotonic() - self.started) // 60)
        return f'{minutes} minute' + ('s' if minutes != 1 else '')

    def store_startup(self, text):
        """« copy running-config startup-config »: the configuration kept in the device's stored IOS lines."""
        import copy
        from . import ios_store
        with self.manager().locked() as manager:
            manager.state = None
            spec = manager.read()['spec']
            wanted = copy.deepcopy(self.node(spec))
            current = ios_store.config(wanted)
            current['startup'] = text
            wanted['cli_config'] = current
            ios_store.validate(wanted)
            return self.change(manager, spec, wanted)

    def ios_line(self, text):
        """One IOS line: « ? » help, IOS errors with the ^ marker, each configuration line applied at once."""
        if self.awaiting:
            return self.password(text)
        node, mode = self.catalogue_node, self.catalogue_mode()
        if text.strip() and not text.rstrip().endswith('?'):
            self.typed.append(' '.join(text.split()))
        if text.rstrip().endswith('?'):
            return command_catalogue.own_prompts(command_catalogue.ios_help(node, mode, text.rstrip()[:-1], self.mode != 'exec'),
                                                 self.hostname)
        if self.dialog:  # an answer to « Address or name of remote host []? »…
            from .service_commands import dialog_answer
            return dialog_answer(self, text)
        command = ' '.join(text.split())
        low = command.lower()
        if not command:
            return ''
        if low == 'help' or low.startswith('help '):
            return self.topic_help(command[5:]) if low.startswith('help ') else self.help()
        if self.mode != 'config':
            return self.ios_exec(command)
        if low.startswith('do '):
            return self.ios_exec(command[3:].strip(), from_config=True)
        command = command_catalogue.expand(node, command)
        low = command.lower()
        if low in ('end', 'exit') and (low == 'end' or self.context is None):
            reply = self.ios_apply(final=True)
            self.mode, self.context, self.pending, self.base = 'enable', None, [], None
            return '\n'.join(part for part in (reply, '%SYS-5-CONFIG_I: Configured from console by console') if part)
        if low == 'exit':
            self.pending.append(command)  # the parser leaves its sub-mode too
            self.context = None
            return ''
        status, detail = command_catalogue.ios_check(node, mode, command)
        if status == 'incomplete':
            return '% Incomplete command.'
        if status == 'ambiguous':
            return f'% Ambiguous command:  "{detail}"'
        if status == 'invalid' and not self.parses(command):
            return self.marker(detail)
        where, count = (self.context, self.label), len(self.pending)
        self.pending.append(command)
        self.enter(command, low)
        reply = self.ios_apply()
        if len(self.pending) == count:  # the line was refused (« vlan 0 »): IOS stays where it was
            self.context, self.label = where
        return reply

    def ios_exec(self, command, from_config=False):
        """User and privileged EXEC; « show … | include|exclude|begin|section TEXT » filters the output, as on IOS."""
        match = re.fullmatch(r'(.+?)\s*\|\s*(i|in|inc|incl|include|e|ex|exc|exclude|b|be|begin|s|se|sec|section)\s+(.+)', command,
                             re.IGNORECASE)
        if match:
            output = self.ios_command(match[1], from_config)
            if output.lstrip(' ^\n').startswith('%'):
                return output  # an error is shown whole, whatever the filter
            return _filter(output, match[2].lower()[:1], match[3])
        return self.ios_command(command, from_config)

    def ios_command(self, command, from_config=False):
        node = self.catalogue_node
        low = command_catalogue.expand(node, command).lower()
        if low in ('exit', 'logout', 'quit') and not from_config:
            raise EOFError
        if low in ('enable', 'en'):
            from . import ios_store
            if not from_config and self.mode == 'exec' and ios_store.check_enable(self.node(), '') is not None:
                self.awaiting = 'enable'  # « Password: », as IOS asks when an enable secret or password is set
                return ''
            if not from_config and self.vty and self.mode == 'exec':
                return '% No password set'  # over telnet / ssh, IOS wants an enable secret before privileged mode
            self.mode = 'enable' if not from_config else self.mode
            return ''
        if low == 'disable' and not from_config:
            self.mode = 'exec'
            return ''
        if low in ('configure terminal', 'conf t', 'config t', 'configure') and not from_config:
            if self.mode == 'exec':
                return self.marker(0)
            self.mode, self.pending, self.context = 'config', [], None
            with self.manager().locked() as manager:
                self.base = manager.read()['spec']
            return 'Enter configuration commands, one per line.  End with CNTL/Z.'
        if re.fullmatch(r'(write( memory)?|wr|copy running-config startup-config|copy run start|erase startup-config|write erase)',
                        low) and self.mode == 'exec' and not from_config:
            return self.marker(0)
        if self.mode == 'exec' and not from_config and re.fullmatch(r'(show|sh) (running-config|run|startup-config|start)( .*)?', low):
            return self.marker(re.match(r'\s*\S+\s+', command).end())  # privileged EXEC only (R1#), as on IOS
        if re.fullmatch(r'(show|sh) (running-config|run)', low):
            return self.ios_running()
        from . import ios_exec
        extra = ios_exec.answer(self, low)
        if extra is not None:
            return extra
        from .service_commands import ios_copy, ios_ping
        named = ios_ping(self, command)  # « ping www.lab.local »: « ip host », then the name server
        if named is not None:
            return named
        copied = ios_copy(self, command) if self.mode == 'enable' else None  # copy running-config tftp: …
        if copied is not None:
            return copied
        from .remote_login import parse as remote_command
        if remote_command(command):
            return self.remote_open(command)
        traced = self.traceroute(self.syntax, low)
        if traced is not None:
            return traced
        request = vendor_show.ping_request(self.node(), low)
        if request:
            return vendor_show.ping_text(self.node(), self.ping(request[0], request[1]))
        if low.split()[0] == 'show' or low.startswith('sh '):
            try:
                return vendor_show.show(self.node(), self.observe(), low)
            except ValueError as error:
                status, detail = command_catalogue.ios_check(node, 'exec', low)
                if status == 'incomplete':
                    return '% Incomplete command.'
                return self.marker(detail) if status == 'invalid' else '% ' + str(error)
        status, detail = command_catalogue.ios_check(node, 'exec', low)
        if status == 'incomplete':
            return '% Incomplete command.'
        if status == 'ambiguous':
            return f'% Ambiguous command:  "{detail}"'
        return (f'Translating "{command.split()[0]}"...domain server (255.255.255.255)\n'
                '% Unknown command or computer name, or unable to find computer address')

    def marker(self, position):
        """IOS's answer to a wrong word: a ^ under it (the line is shown just above, after the prompt)."""
        return ' ' * (len(self.prompt()) + (position or 0)) + "^\n% Invalid input detected at '^' marker."

    def parses(self, command):
        """Whether the vendor parser takes this line after the block typed so far (lines the catalogue omits)."""
        try:
            vendor_config.apply(self.base, self.name, '\n'.join(self.pending + [command]))
            return True
        except ValueError as error:
            return not str(error).startswith(f'Ligne {len(self.pending) + 1} :')

    def ios_apply(self, final=False):
        """Apply the block typed since « configure terminal » to the running device, as IOS applies each line.
        A sub-mode block the lab cannot take yet (BGP without a neighbour, « router ospf » without a network of its ports)
        waits for its next lines, and the lines around it take effect meanwhile; at « end » it is said, and left out."""
        if not self.pending:
            return ''
        note = ''
        try:
            changed = vendor_config.apply(self.base, self.name, '\n'.join(self.pending))
        except ValueError as error:
            text = str(error)
            if text.startswith(f'Ligne {len(self.pending)} :'):
                self.pending.pop()
                return ios_error(text.split('\n', 1)[-1])
            dropped = self.drop_culprit() if final else None
            if dropped is not None:
                note = f'% {text}\n% Ligne ignorée : {dropped} (les autres lignes sont appliquées)'
                changed = vendor_config.apply(self.base, self.name, '\n'.join(self.pending))
            else:
                changed, waiting = self.without_waiting()
                if changed is None:
                    return f'% {text} (pas encore appliqué)' if final else ''
                if final:
                    kind = 'Bloc ignoré' if len(waiting) > 1 or command_catalogue.context(self.syntax, waiting[0]) else 'Ligne ignorée'
                    note = f'% {text}\n% {kind} : {waiting[0]} (les autres lignes sont appliquées)'
        wanted = next(n for n in changed['nodes'] if n['name'] == self.name)
        with self.manager().locked() as manager:
            manager.state = None
            spec = manager.read()['spec']
            before = self.node(spec)
            reply = self.change(manager, spec, wanted)
        if reply.startswith('%'):
            return '\n'.join(part for part in (note, reply) if part)
        from . import ios_store
        self.hostname = ios_store.hostname(wanted)
        return '\n'.join(part for part in (note, self.ios_events(before, wanted, spec)) if part)

    def without_waiting(self):
        """The lab with the pending lines IOS has taken, in their order, leaving out each block (or line) the lab refuses
        at its turn: (the changed lab, the first segment left out), or (None, None) when nothing is left out that way."""
        kept, waiting = [], None
        for segment in self.ios_segments():
            try:
                vendor_config.apply(self.base, self.name, '\n'.join(kept + segment))
            except ValueError:
                waiting = waiting or segment
                continue
            kept += segment
        if waiting is None:
            return None, None
        try:
            return vendor_config.apply(self.base, self.name, '\n'.join(kept)), waiting
        except ValueError:
            return None, None

    def ios_segments(self):
        """The pending lines as IOS reads them: each global line alone, each sub-mode block whole (the line that enters
        it, its lines, and the « exit » that leaves it; a global line leaves it too)."""
        segments, inside = [], False
        for line in self.pending:
            low = line.lower()
            if command_catalogue.context(self.syntax, low) is not None:
                segments.append([line])
                inside = True
            elif inside and (low == 'exit' or not command_catalogue.global_command(self.catalogue_node, low)):
                segments[-1].append(line)
                inside = low != 'exit'
            else:
                segments.append([line])
                inside = False
        return segments

    def drop_culprit(self):
        """At « end », a block the lab refuses because of one line: that line is left out and the others are applied,
        as IOS keeps each line it took. The latest such line typed, or None when no single line explains the refusal
        (a line that enters a sub-mode is never left out: the lines after it would land elsewhere)."""
        enters = re.compile(r'(interface|router|vlan|ip access-list|ip dhcp pool|line|exit|address-family)\b', re.IGNORECASE)
        for index in range(len(self.pending) - 1, -1, -1):
            if enters.match(self.pending[index]):
                continue
            trial = self.pending[:index] + self.pending[index + 1:]
            try:
                vendor_config.apply(self.base, self.name, '\n'.join(trial))
            except ValueError:
                continue
            dropped, self.pending = self.pending[index], trial
            return dropped
        return None

    def ios_events(self, before, after, spec):
        """The console messages IOS prints when a port goes up or down."""
        from .vendor_config import ios_name, port_names
        shown = port_names(after)
        cabled = {end[1] for link in spec['links'] for end in link if end[0] == self.name}
        lines = []
        typed = re.fullmatch(r'switchport access vlan (\d+)', self.pending[-1].lower()) if self.pending else None
        if typed and int(typed[1]) not in (before.get('vlans') or [1]) and int(typed[1]) in (after.get('vlans') or []):
            lines.append(f'% Access VLAN does not exist. Creating vlan {typed[1]}')  # as a Catalyst says it
        for port in [*after['interfaces'], *(after.get('svis') or {})]:  # ports, then a switch's interface vlan
            name = ios_name(shown.get(port, port)) if self.syntax == 'ios' else shown.get(port, port)
            if port in (after.get('svis') or {}):
                cabled = cabled | ({port} if cabled else set())  # an SVI comes up with a connected port in its VLAN
            was, now = port in (before.get('shutdown') or []), port in (after.get('shutdown') or [])
            if was and not now:
                state = 'up' if port in cabled else 'down'
                lines.append(f'%LINK-5-CHANGED: Interface {name}, changed state to {state}')
                if port in cabled:
                    lines.append(f'%LINEPROTO-5-UPDOWN: Line protocol on Interface {name}, changed state to up')
            elif now and not was and not (port in (after.get('svis') or {}) and port not in (before.get('svis') or {})):
                # (a new interface vlan exists already shut on a Catalyst: nothing to report)
                lines += [f'%LINK-5-CHANGED: Interface {name}, changed state to administratively down',
                          f'%LINEPROTO-5-UPDOWN: Line protocol on Interface {name}, changed state to down']
        return '\n'.join(lines)

    def ios_running(self):
        """« show running-config » laid out as IOS prints it."""
        with self.manager().locked() as manager:
            body = vendor_config.render(manager.read()['spec'], self.name)
        lines = [line for line in body.splitlines() if not line.startswith(('! Network LABS', '! le nœud'))]
        while lines and lines[0] == '!':
            lines.pop(0)
        encrypted = any(line == 'service password-encryption' for line in lines)
        text = '\n'.join(['version 16.9', 'no service timestamps log datetime msec', 'no service timestamps debug datetime msec']
                         + ([] if encrypted else ['no service password-encryption']) + ['!'] + lines)
        return f'Building configuration...\n\nCurrent configuration : {len(text) + 1} bytes\n!\n{text}'

    def execute(self, command):
        """An exec-mode command: mode changes, the running configuration, ping or a show command."""
        if self.syntax == 'junos':
            return self.junos_operational(command)
        if self.syntax == 'vrp':
            return self.vrp_filtered(command)
        return self.run_command(command)

    def vrp_filtered(self, command):
        """A VRP display, its keywords whole or abbreviated (« dis cur »), and its output filter: « | include TEXT »,
        « | exclude TEXT », « | begin TEXT » (a regular expression, as VRP takes it). « | no-more » changes nothing here:
        the terminal does not page."""
        command = re.sub(r'\s*\|\s*no-more$', '', command, flags=re.IGNORECASE)
        match = VRP_FILTER.fullmatch(command)
        shown = command_catalogue.expand(self.catalogue_node, match[1] if match else command, 'user')
        if not shown.lower().startswith('display '):
            return self.run_command(command)
        if not match:
            return self.run_command(shown)
        try:
            re.compile(match[3])
        except re.error:
            return self.vrp_caret(command, match.start(3), 'Wrong parameter')
        output = self.run_command(shown)
        if output.lstrip(' ^\n').startswith('Error:'):
            return output  # an error is shown whole, whatever the filter
        return _filter(output, match[2].lower()[:1], match[3])

    def run_command(self, command):
        low = command.lower()
        if self.syntax in ('ios', 'eos') and low in ('enable', 'en'):
            self.mode = 'enable'
            return ''
        if self.syntax in ('ios', 'eos') and low == 'disable':
            self.mode = 'exec'
            return ''
        if self.syntax == 'vrp':
            from .remote_login import parse as remote_command
            if remote_command(command) and low.split()[0] in ('telnet', 'stelnet'):  # VRP's own clients
                return self.remote_open(command)
        if self.syntax == 'routeros' and low.startswith('/') and low.endswith(' export'):
            return self.routeros_export(low[1:-len(' export')])
        if self.syntax == 'routeros' and low.startswith(('/system telnet', '/system ssh')):
            return self.routeros_client(command)
        if re.fullmatch(r'(show|sh) (running-config|run|configuration|full-configuration)|display current-configuration'
                        r'|show config running|/export', low):
            node = self.node()
            with self.manager().locked() as manager:  # the prompt comes on the next line, no empty line before it
                return vendor_config.render(manager.read()['spec'], node['name']).rstrip('\n')
        traced = self.traceroute(self.syntax, command)
        if traced is not None:
            return traced
        request = vendor_show.ping_request(self.node(), command)
        if request:
            return vendor_show.ping_text(self.node(), dict(self.ping(request[0], request[1]), rapid=request[2]))
        from . import vendor_arp, vendor_status
        arp = vendor_arp.answer(self, command)  # show arp, display arp, /ip arp print, get system arp, show arp all
        if arp is not None:
            return arp
        status = vendor_status.answer(self, command)  # display version, /system resource print, get system status…
        if status is not None:
            return status
        if self.syntax == 'vrp':
            from . import vrp_show
            shown = vrp_show.answer(self, command)  # display acl, ip pool, nat, vrrp, rip, stp, eth-trunk, mac-address…
            if shown is not None:
                return shown
        if self.syntax == 'routeros':
            from . import routeros_show
            shown = routeros_show.answer(self, command)  # /ip pool, dhcp-server, firewall nat, routing rip|ospf, user, service…
            if shown is not None:
                return shown
        try:
            return vendor_show.show(self.node(), self.observe(), command)
        except ValueError as error:
            if self.syntax not in ('vrp', 'routeros', 'fortios', 'panos') or not str(error).startswith('Commandes disponibles'):
                raise  # Junos puts its own caret (junos_operational); a known command's reason stays as it is
            return self.refused(command)

    def refused(self, command):
        """A command the device does not know, refused as it says so: VRP's caret and « Error: … found at '^' position. »,
        RouterOS' « bad command name », FortiOS' parse error, PAN-OS' « Unknown command »."""
        mode = 'user' if self.syntax == 'vrp' else self.catalogue_mode()  # VRP's display commands work in every view
        status, position = command_catalogue.check(self.catalogue_node, mode, command, abbreviated=self.syntax != 'panos')
        if self.syntax == 'vrp':
            kind = {'incomplete': 'Incomplete', 'ambiguous': 'Ambiguous'}.get(status, 'Unrecognized')
            return self.vrp_caret(command, position, f'{kind} command')
        typed = getattr(self, 'as_typed', '')
        if typed and len(typed.split()) == len(command.split()):  # the same words as typed: « dis  foo », « [R1]dis foo »
            index = len(command[:position].split())
            starts = [found.start() for found in re.finditer(r'\S+', typed)]
            position, command = starts[index] if index < len(starts) else len(typed.rstrip()), typed
        word = (command[position:].split() or [''])[0]
        if self.syntax == 'routeros':
            return self.routeros_refused(command, position)
        if self.syntax == 'fortios':
            if status != 'incomplete' and position == 0:
                return 'Unknown action 0'
            word = command.split()[-1] if status == 'incomplete' else word
            return f"command parse error before '{word}'\nCommand fail. Return code -61"
        return 'Invalid syntax.' if status == 'incomplete' else f'Unknown command: {word}'

    def routeros_refused(self, command, position):
        """RouterOS' « bad command name foo (line 1 column N) »: N counts from 1 on the line as typed, with or without
        its « / » (COMMAND has one either way; POSITION is the word's index in it)."""
        word = (command[position:].split() or [''])[0]
        column = position - self.shift + 1
        if word.startswith('/'):
            word, column = word[1:], column + 1
        return f'bad command name {word} (line 1 column {column})'

    def routeros_column(self, command, position):
        """The column (from 1, on the line as typed) of the word at POSITION in COMMAND (its menu words in full)."""
        index = len(command[:position].split())
        starts = [found.start() for found in re.finditer(r'\S+', self.as_typed)]
        return (starts[index] if index < len(starts) else len(self.as_typed)) - self.shift + 1

    def routeros_line(self, typed):
        """TYPED read from the menu the prompt is in, as RouterOS reads it (« print » in /ip address is « /ip address
        print », « .. route print » the menu above's): (the reply, None) when the line only moves to a menu (« /ip
        address », « ip ad », « .. », « / ») or is refused (« bad command name »), else (None, the line from the root,
        its menu words in full)."""
        if typed.startswith('#'):
            return '', None  # a comment, as in a pasted « /export »
        menu, start = self.ros_menu.split(), 0
        while typed[start:start + 2] == '..' and typed[start + 2:start + 3] in ('', ' '):  # « .. »: the menu above
            menu, start = menu[:-1], len(typed) - len(typed[start + 2:].lstrip())
        prefix = '' if typed[start:].startswith('/') else '/' + ''.join(word + ' ' for word in menu)
        self.as_typed, self.shift = prefix + typed[start:], len(prefix) - start
        if typed.endswith('?'):
            return None, ' '.join(self.as_typed.split())
        full, wrong = vendor_routeros.full_menu(self.as_typed)  # « /ip ad pr », or « /ip ad foo » refused
        if wrong is not None:
            return self.routeros_refused(self.as_typed, wrong), None
        moved = vendor_routeros.menu_named(full)
        if moved is not None:  # the prompt goes there, and nothing is printed, as on RouterOS
            self.ros_menu = moved
            return '', None
        return None, ' '.join(full.split())

    def routeros_client(self, command):
        """« /system telnet A » and « /system ssh A [user=NOM] » (« address=A » too): the session they open, as the
        IOS client's (remote_open); SSH logs in as the user of this terminal unless « user= » names another."""
        kind, words = command.split()[1].lower(), command.split()[2:]
        values = dict(word.split('=', 1) for word in words if '=' in word)
        address = values.get('address') or next((word for word in words if '=' not in word), '')
        if not address or set(values) - ({'address', 'user'} if kind == 'ssh' else {'address'}):
            return 'Network LABS : /system telnet A.B.C.D ou /system ssh A.B.C.D user=NOM'
        if kind == 'telnet':
            return self.remote_open(f'telnet {address}')
        user = values.get('user') or (self.vty or {}).get('user') or 'admin'
        return self.remote_open(f'ssh -l {user} {address}')

    def routeros_export(self, menu):
        """« /ip address export »: what « /export » prints for that menu, after its header."""
        with self.manager().locked() as manager:
            text = vendor_config.render(manager.read()['spec'], self.name)
        section, kept = None, []
        for line in text.splitlines():
            section = line[1:] if line.startswith('/') else section
            if line.startswith('#') and section is None or section is not None and (section + ' ').startswith(menu + ' '):
                kept.append(line)
        return '\n'.join(kept)

    def entering(self, low):
        """True when LOW starts configuration (and switches mode), for the dialects that have a configuration mode."""
        starts = {'ios': ('configure terminal', 'conf t', 'configure', 'config t'), 'eos': ('configure terminal', 'conf t', 'configure'),
                  'vrp': ('system-view', 'sys'), 'junos': ('configure', 'edit', 'configure private', 'configure exclusive'),
                  'panos': ('configure',)}
        if low in starts.get(self.syntax, ()):
            if self.syntax in ('ios', 'eos') and self.mode == 'exec':
                raise ValueError('% Commande réservée au mode privilégié : taper enable d’abord.')
            if self.syntax == 'junos':
                return self.junos_enter(low)
            self.mode, self.pending = 'config', []
            return True
        if self.syntax == 'fortios' and low.startswith('config '):
            self.mode, self.pending, self.depth = 'config', [], 0
            return True
        if self.syntax == 'routeros' and low.startswith('/') and \
                not low.startswith(('/ping', '/tool traceroute', '/export', '/system telnet', '/system ssh')) \
                and not any(len(word) > 1 and 'print'.startswith(word) or word == 'export' for word in low.split()[1:]):
            self.mode, self.pending = 'config', []
            return True
        return False

    def configure(self, command, low):
        if self.syntax == 'junos':
            return self.junos_configure(command, low)
        if low in ('configure terminal', 'conf t', 'configure', 'config t', 'system-view', 'sys', 'edit') and not self.pending:
            return self.banner()
        ends = {'ios': ('end',), 'eos': ('end',), 'vrp': ('return',), 'junos': ('commit', 'commit and-quit'),
                'panos': ('commit',)}
        if self.syntax in ('junos', 'panos') and low in ('exit', 'quit') and not self.pending:
            self.mode = 'exec'
            return ''
        if self.syntax in ('junos', 'panos') and low in ('exit', 'quit'):
            self.mode, self.pending = 'exec', []
            return 'Modifications non validées (commit) abandonnées.'
        leaving = (self.syntax in ('ios', 'eos') and low == 'exit') or (self.syntax == 'vrp' and low == 'quit')
        if leaving and self.context is not None:
            self.pending.append(command)  # the parser leaves its sub-mode too
            self.up()
            # The block just closed (an interface, a routing process…) takes effect now, as each line does on IOS.
            return self.apply(quiet=True) if self.context is None else ''
        if low in ends.get(self.syntax, ()) or leaving:
            reply = self.apply()
            self.context, self.label = None, ''
            if low != 'commit':
                self.mode = 'enable' if self.syntax in ('ios', 'eos') else 'exec'
            return reply
        if self.syntax == 'vrp':
            refusal = self.vrp_refusal(command)
            if refusal is not None:
                return refusal  # not kept: VRP took the view's other lines, and stays in the same view
        if self.syntax == 'routeros':
            wrong = vendor_routeros.bad_argument(command)
            if wrong is not None:  # a property the menu does not take: refused before anything is read
                self.mode = 'exec'
                return f'expected end of command (line 1 column {self.routeros_column(command, wrong)})'
        self.pending.append(command)
        self.enter(command, low)
        if self.syntax == 'fortios':
            self.depth += 1 if low.startswith('config ') else -1 if low == 'end' else 0
            if self.depth == 0:
                self.mode = 'exec'
                return self.apply()
        if self.syntax == 'routeros':
            self.mode = 'exec'
            return self.apply()
        return ''

    def vrp_refusal(self, command):
        """VRP checks each line as it is typed: a line it refuses is said at once and not kept, and the view's other lines
        still are. A wrong or missing word gets VRP's caret, a refused value or state its « Error: … » (or the lab's reason).
        None: the line is taken (a block refused as a whole is said when its view is left)."""
        with self.manager().locked() as manager:
            spec = manager.read()['spec']
        try:
            changed = vendor_config.apply(spec, self.name, '\n'.join(self.pending + [command]))
        except ValueError as error:
            head, _, message = str(error).partition('\n')
        else:
            from . import ios_store
            self.hostname = ios_store.hostname(next(n for n in changed['nodes'] if n['name'] == self.name))  # « sysname » at once
            return None
        if not head.startswith(f'Ligne {len(self.pending) + 1} :'):
            return None
        status, position = command_catalogue.check(self.catalogue_node, self.catalogue_mode(), command, abbreviated=True)
        if message.startswith(('Sous-ensemble VRP', 'Error: Unrecognized command')):
            kind = {'incomplete': 'Incomplete', 'ambiguous': 'Ambiguous'}.get(status, 'Unrecognized')
            return self.vrp_caret(command, 0 if status == 'ok' else position, f'{kind} command')
        if message == 'list index out of range' or message.startswith('Error: Incomplete command'):
            return self.vrp_caret(command, len(command), 'Incomplete command')  # a value missing at the end
        if VRP_WRONG_VALUE.search(message) or re.fullmatch(r"'[^']*'", message):
            value = re.search(r"'([^']*)'", message)
            starts = [(found.start(), found[0]) for found in re.finditer(r'\S+', command)]
            at = next((start for start, word in starts if value and value[1] and value[1] in word), len(command))
            return self.vrp_caret(command, at, 'Wrong parameter')
        return message

    def vrp_caret(self, command, position, kind):
        """VRP's refusal of a line: a ^ under the word at POSITION of COMMAND (as it was typed, abbreviations and spaces
        included), then « Error: KIND found at '^' position. »."""
        typed = getattr(self, 'as_typed', '')
        if typed and len(typed.split()) >= len(command.split()):  # its words as typed: « dis  foo », « dis foo | i x »
            index = len(command[:position].split())
            starts = [found.start() for found in re.finditer(r'\S+', typed)]
            position = starts[index] if index < len(starts) else len(typed.rstrip())
        return ' ' * (len(self.prompt()) + position) + f"^\nError: {kind} found at '^' position."

    def vrp_display(self, command, low):
        """A display (or ping, tracert) command typed in a VRP view runs at once. At the top of system view the lines typed
        so far take effect first (each does on VRP); inside a view its block still waits for quit. « display this »: the
        view's configuration, with what was typed in it."""
        if low == 'display this':
            return self.vrp_this()
        applied = self.apply(quiet=True) if self.context is None else ''
        shown = self.execute(command)
        return '\n'.join(part for part in (applied, shown) if part)

    def vrp_this(self):
        with self.manager().locked() as manager:
            spec = manager.read()['spec']
        try:
            spec = vendor_config.apply(spec, self.name, '\n'.join(self.pending)) if self.pending else spec
        except ValueError:
            pass  # a line not readable yet: the configuration as it stands
        blocks = vrp_blocks(vendor_config.render(spec, self.name))
        node = self.node(spec)

        def here(first):
            if self.context == 'interface':
                return first.startswith('interface ') and vrp_view_name(node, first.split(None, 1)[1]) == self.label
            routing = {'ospf': 'ospf ', 'ospf-area': 'ospf ', 'bgp': 'bgp ', 'bgp-af-ipv4': 'bgp '}.get(self.context)
            if routing:
                return first.startswith(routing)
            header = vrp_view_header(self.context, self.label)
            return first == header.rstrip() or header.endswith(' ') and first.startswith(header)
        header = vrp_view_header(self.context, self.label) if self.context in VRP_BLOCK_VIEWS else None
        alone = ['#', header] if header and not header.endswith(' ') else []  # an empty view's block (vlan 20): its header
        shown = [line for found in blocks for line in ['#'] + found] if self.context is None else \
            next((['#'] + found for found in blocks if here(found[0])), alone)
        return '\n'.join(shown + ['#', 'return'])

    def enter(self, command, low):
        """Follow the configuration sub-mode a line enters (or leaves, for a global IOS command typed in a sub-mode)."""
        mode = command_catalogue.context(self.syntax, low)
        if mode is None:
            if self.syntax in ('ios', 'eos') and self.context and command_catalogue.global_command(self.catalogue_node, low):
                self.context = None  # IOS leaves the sub-mode for a global command
            if self.syntax == 'vrp' and self.context and command_catalogue.system_command(self.catalogue_node, self.context, low):
                self.context, self.label = None, ''  # VRP runs it in the system view, and the prompt goes there
            return
        self.context = mode
        if self.syntax == 'vrp':  # the view in the prompt, as VRP names it: [R1-GigabitEthernet0/0/1], [R1-ospf-1-area-0.0.0.1]
            words = command.split()
            if mode == 'interface':
                self.label = vrp_view_name(self.catalogue_node, ''.join(words[1:]))
            elif mode == 'ospf-area':
                area = words[-1]
                self.label = f'{self.label}-area-{ipaddress.IPv4Address(int(area)) if area.isdigit() else area}'
            else:
                self.label = vrp_view_label(mode, words)

    def up(self):
        """One sub-mode up: IOS exit returns to config, VRP quit to the parent view."""
        if self.syntax == 'vrp':
            parent = command_catalogue.VRP_PARENT.get(self.context)
            if parent in ('ospf', 'bgp'):
                self.context = parent
                self.label = self.label.rsplit('-area-', 1)[0] if parent == 'ospf' else 'bgp'
                return
        self.context, self.label = None, ''

    def catalogue_mode(self):
        """The command catalogue's name for where the terminal is."""
        if self.syntax is None:
            return 'shell'
        if self.syntax in ('ios', 'eos'):
            context = 'config-if' if self.context == 'config-if-range' else self.context
            return (context or 'config') if self.mode == 'config' else 'exec'
        if self.syntax == 'vrp':
            return (self.context or 'system') if self.mode == 'config' else 'user'
        if self.syntax in ('junos', 'panos'):
            return 'configuration' if self.mode == 'config' else 'operational'
        return 'config' if self.mode == 'config' else 'exec'

    def banner(self):
        if self.syntax in ('ios', 'eos'):
            return 'Enter configuration commands, one per line.  End with end.'
        if self.syntax == 'vrp':
            return 'Enter system view, return user view with return command.'
        return '[edit]'

    def apply(self, quiet=False):
        """The collected lines, read in this vendor's syntax and applied to the running node (QUIET: say nothing when
        nothing changed)."""
        lines, self.pending = self.pending, []
        if not lines:
            return ''
        with self.manager().locked() as manager:
            manager.state = None
            spec = manager.read()['spec']
            try:
                changed = vendor_config.apply(spec, self.name, '\n'.join(lines))
            except ValueError as error:
                if self.syntax == 'routeros':
                    return routeros_error(str(error))
                return '% ' + str(error).replace('\n', '\n% ')
            reply = self.change(manager, spec, next(n for n in changed['nodes'] if n['name'] == self.name))
            return '' if quiet and reply == 'Aucun changement.' else reply

    def change(self, manager, spec, wanted):
        """Bring the running node to WANTED (lock held): firewall policy, then addresses, routes and protocols."""
        current = self.node(spec)
        if wanted == current:
            return 'Aucun changement.'
        from .spec import validate
        try:  # a change the project itself refuses is said as it is: saving and restarting would not take it either
            validate(dict(spec, nodes=[wanted if n['name'] == self.name else n for n in spec['nodes']]))
        except ValueError as error:
            return '% ' + str(error).replace('\n', '\n% ')
        stopped = hasattr(manager, 'query_node')  # the lab is stopped: the CLI writes into the project
        if wanted.get('firewall') != current.get('firewall'):
            manager.configure_firewall(self.name, wanted['firewall'])
            current = dict(current, firewall=wanted['firewall'])
        if wanted != current:
            manager.state = None
            try:
                manager.configure_routing(self.name, wanted)
            except ValueError as error:
                if stopped:
                    return '% ' + str(error)
                return '% Pas applicable à chaud : ' + str(error) + ' (l’atelier : Enregistrer puis redémarrer).'
        if stopped:
            return 'Enregistré dans le projet (appliqué au ▶ Démarrer).'
        return 'Appliqué au nœud en marche (relu dans la micro-VM).'

    # ---- host shell ----

    def host(self, command, low):
        if self.windows and low.split()[0] in ('traceroute', 'wget', 'ip', 'ifconfig'):  # Linux's commands: cmd.exe knows none
            return windows_unknown(command)
        from .service_commands import host as service_command
        served = service_command(self, command)  # nslookup, ping NAME, curl, wget -qO-, logread
        if served is not None:
            return served
        from . import pc_net
        from .service_commands import windows
        answered = pc_net.command(self, command, windows(self.node()))  # netstat, route, pathping, netsh, ipconfig /renew…
        if answered is not None:
            return answered
        words = low.split()
        if words[:3] in (['ip', 'addr', 'add'], ['ip', 'address', 'add'], ['ip', 'addr', 'del'], ['ip', 'address', 'del'],
                         ['ip', 'route', 'add'], ['ip', 'route', 'del']):
            return self.host_change(words)
        if words[0] == 'ping' and len(words) >= 2:
            address = words[-1]
            ipaddress.IPv4Address(address)
            count = words[words.index('-c') + 1] if '-c' in words[1:-1] else '4'  # « ping -c 2 », as Linux's ping
            result = self.ping(address, count=int(count) if count.isdigit() and 1 <= int(count) <= 20 else 4)
            return busybox_ping(address, result['replies'])
        traced = self.traceroute('host', command)
        if traced is not None:
            return traced
        from .remote_login import parse as remote_command
        if remote_command(command):
            return self.remote_open(command)
        if words[0] == 'ipconfig' and words[1:] in ([], ['/all']):  # Windows-style, as Packet Tracer's PCs (French on a Windows PC)
            from .pc_commands import ipconfig
            return ipconfig(self.name, self.query('addresses'), self.query('routes'), self.node().get('dhcp_clients') or [],
                            full=words[1:] == ['/all'], french=self.windows)
        if words in (['arp', '-a'], ['arp']):
            from .pc_commands import arp
            return arp(self.query('neighbors'), self.query('addresses'), french=self.windows)
        if words in (['cls'], ['clear']):
            return CLEAR  # the terminal window empties its screen
        if self.windows and words == ['ver']:
            return f'\nMicrosoft Windows [version {WINDOWS_VERSIONS.get(self.node().get("model"), WINDOWS_VERSIONS["windows-11"])}]'
        from . import linux_ip
        asked = None if self.windows else linux_ip.parse(words)  # cmd.exe knows neither « ip » nor « ifconfig »
        if asked is not None:
            what, family, device = asked
            if what in ('neigh', 'route'):
                return self.query('neighbors' if what == 'neigh' else 'routes').rstrip()
            return linux_ip.view(self.query('addresses'), family, device, link=what == 'link')
        if not self.windows and words[0] == 'ifconfig' and len(words) <= 2:
            return linux_ip.ifconfig(self.query('addresses'), self.counters(), words[1:])
        if words == ['route']:  # BusyBox's table with names; Windows' own needs « print »
            from .pc_net import route_linux
            return route_linux(self.query('routes'), numeric=False) if not self.windows else \
                'route : « route print » affiche la table de routage de ce PC.'
        if self.windows and words[0] == 'route':  # Windows knows route add / delete: not taken by the lab (yet)
            return ('Network LABS : « route ' + ' '.join(words[1:2]) + ' » n’est pas pris en charge sur ce PC ; « route print » '
                    'affiche la table, la passerelle se règle avec « netsh interface ip set address "Ethernet" static A.B.C.D '
                    'MASQUE PASSERELLE ».')
        if words == ['hostname']:
            return self.name
        if words[0] in TARGETED and all(w.startswith(('-', '/')) or w.isdigit() for w in words[1:]):
            raise ValueError(f'{words[0]} : la destination manque (par exemple : {TARGETED[words[0]]}).')  # not « unknown command »
        if self.windows:
            return windows_unknown(command)
        raise ValueError(f'{words[0]}: commande non disponible (ping, traceroute, tracert, nslookup, ip addr, ip route, ip link, '
                         'ip neigh, ifconfig, route [-n], netstat, ipconfig [/all], arp -a, telnet, ssh, curl, wget -qO-, logread, '
                         'hostname, clear, exit · « help » : la liste).')

    def host_change(self, words):
        """ip addr add|del A.B.C.D/N dev ethX, ip route add|del default|NET/N via A.B.C.D: applied to the running host."""
        from .vendor_config import _delete_route, _network, _upsert_route, routes
        import copy
        with self.manager().locked() as manager:
            manager.state = None
            spec = manager.read()['spec']
            wanted = copy.deepcopy(self.node(spec))
            verb = words[2]
            if words[1] in ('addr', 'address'):
                if len(words) != 6 or words[4] != 'dev' or words[5] not in wanted['interfaces'] or '/' not in words[3]:
                    raise ValueError(f'ip addr {verb} A.B.C.D/N dev eth0')
                cidr, port = str(ipaddress.IPv4Interface(words[3])), words[5]
                if port in wanted.get('dhcp_clients', []):
                    raise ValueError(f'{port} prend son adresse par DHCP.')
                if verb == 'add':
                    if wanted['interfaces'][port]:
                        raise ValueError(f'{port} a déjà {wanted["interfaces"][port]} : « ip addr del » d’abord.')
                    wanted['interfaces'][port] = cidr
                else:
                    if wanted['interfaces'][port] != cidr:
                        raise ValueError(f'{cidr} n’est pas l’adresse de {port}.')
                    # As on Linux: the routes through that network go with the address.
                    lost = ipaddress.IPv4Interface(cidr).network
                    for network, gateway in routes(wanted):
                        if ipaddress.IPv4Address(gateway) in lost:
                            _delete_route(wanted, network)
                    wanted['interfaces'][port] = ''
            else:
                if len(words) != 6 or words[4] != 'via':
                    raise ValueError(f'ip route {verb} default|RÉSEAU/N via A.B.C.D')
                network = '0.0.0.0/0' if words[3] == 'default' else _network(words[3])
                if verb == 'add':
                    _upsert_route(wanted, network, str(ipaddress.IPv4Address(words[5])))
                else:
                    _delete_route(wanted, network)
            reply = self.change(manager, spec, wanted)
            return reply if reply.startswith('%') else ''  # as on Linux: ip addr / ip route say nothing when they work

    def help(self):
        """The commands of the current mode, one per line, then how to get more."""
        mode = self.catalogue_mode()
        found = command_catalogue.help_for(self.catalogue_node, mode, '')
        syntax = command_catalogue.syntax_of(self.catalogue_node)
        lines = [f'Mode {mode} — {self.mode_hint(syntax, mode)}'] if mode in command_catalogue.MODES[syntax] else []
        width = min(46, max((len(e['syntax']) for e in found), default=0))
        name = self.hostname if self.syntax in ('ios', 'eos', 'vrp') else self.name
        lines += [f'  {e["syntax"]:<{width}}  {command_catalogue.own_prompts(e["help"], name)}' for e in found]
        topics = ', '.join(command_catalogue.topics(self.catalogue_node))
        lines += ['', f'« MOT ? » : les commandes qui commencent par MOT · « help SUJET » : un sujet avec exemples ({topics}) · '
                      'Tab complète les mots.']
        return '\n'.join(lines)

    def mode_hint(self, syntax, mode):
        """How MODE is reached, with this device's own prompt (its hostname as typed, on IOS)."""
        return command_catalogue.mode_hint(self.catalogue_node, mode, self.hostname if self.syntax in ('ios', 'eos', 'vrp') else self.name)

    def topic_help(self, text):
        """Every command of a topic (or matching words), with its mode and example."""
        wanted = text.strip().lower()
        found = [e for e in command_catalogue.entries(self.catalogue_node) if e['topic'].lower().startswith(wanted)]
        found = found or command_catalogue.search(self.catalogue_node, text)
        if not found:
            return '% Aucun sujet ni commande pour « ' + text.strip() + ' » ; sujets : ' + \
                ', '.join(command_catalogue.topics(self.catalogue_node))
        lines = []
        name = self.hostname if self.syntax in ('ios', 'eos', 'vrp') else self.name
        for entry in found:
            lines += [f'{entry["syntax"]}   [{entry["mode"]}]', f'    {command_catalogue.own_prompts(entry["help"], name)}']
            lines += ['    ex. ' + ' ; '.join(entry['example'])]
        return '\n'.join(lines)

    def context_help(self, typed):
        """IOS-style « ? » after some words: the commands of this mode that start with them (on VRP the words typed in
        full first: « dis ip ? » is « display ip ? »)."""
        if self.syntax == 'vrp' and typed.split():
            words, partial = typed.split(), not typed.endswith(' ')
            head = command_catalogue.expand(self.catalogue_node, ' '.join(words[:-1] if partial else words))
            typed = (head + ' ' if head else '') + (words[-1] if partial else '')
        found = command_catalogue.help_for(self.catalogue_node, self.catalogue_mode(), typed)
        if not found:
            return '% Commande inconnue ici : « help » liste les commandes de ce mode.'
        width = min(46, max(len(e['syntax']) for e in found))
        name = self.hostname if self.syntax in ('ios', 'eos', 'vrp') else self.name
        return '\n'.join(f'  {e["syntax"]:<{width}}  {command_catalogue.own_prompts(e["help"], name)}' for e in found)

    def complete(self, buffer):
        """Tab completion: the words that can follow BUFFER in this mode."""
        if self.remote is not None:
            return self.remote.complete(buffer)
        if self.syntax == 'routeros' and not buffer.lstrip().startswith('/'):  # read from the menu the prompt is in
            menu = ''.join(word + ' ' for word in self.ros_menu.split())
            found = command_catalogue.completions(self.catalogue_node, self.catalogue_mode(), '/' + menu + buffer.lstrip())
            return [word.lstrip('/') for word in found]
        return command_catalogue.completions(self.catalogue_node, self.catalogue_mode(), buffer)


def busybox_ping(address, replies):
    """« ping » as the guest's BusyBox prints it: each echo's real TTL and time, nothing for a lost one, then the loss and
    the round trips."""
    lines = [f'PING {address} ({address}): 56 data bytes']
    times = [reply.get('time_ms') or 1.0 for reply in replies if reply['ok']]
    for index, reply in enumerate(replies):
        if reply['ok']:
            lines.append(f'64 bytes from {address}: seq={index} ttl={reply.get("ttl") or 64} time={reply.get("time_ms") or 1.0:.3f} ms')
    lines += ['', f'--- {address} ping statistics ---',
              f'{len(replies)} packets transmitted, {len(times)} packets received, '
              f'{round(100 * (1 - len(times) / max(1, len(replies))))}% packet loss']
    if times:
        lines.append(f'round-trip min/avg/max = {min(times):.3f}/{sum(times) / len(times):.3f}/{max(times):.3f} ms')
    return '\n'.join(lines)


def run(lab, node, read=input, write=print, manager_factory=None):
    console = Console(lab, node, manager_factory)
    if read is input:
        _readline(console)
    title = vendor_config.TITLES.get(console.syntax, 'shell BusyBox de la micro-VM')
    write(f'Terminal de {node} · lab {lab} · {title}. « ? » : les commandes du mode · « help BGP » : un sujet · '
          'Tab : compléter · « exit » : fermer.')
    while True:
        try:
            text = read(console.prompt())
        except (EOFError, KeyboardInterrupt):
            write('')
            return 0
        try:
            reply = console.line(text)
        except EOFError:
            return 0
        except (ValueError, KeyError) as error:
            reply = '% ' + str(error)
        except Exception as error:  # the running lab can change under the terminal: say why, keep the prompt
            reply = f'% {type(error).__name__} : {error}'
        if reply:
            write(reply)


def _readline(console):
    """Tab completion from the command catalogue, where the terminal has readline (Linux)."""
    try:
        import readline
    except ImportError:
        return
    matches = []

    def complete(text, state):
        if state == 0:
            buffer = readline.get_line_buffer()[:readline.get_endidx()]
            matches[:] = [word + ' ' for word in console.complete(buffer)]
        return matches[state] if state < len(matches) else None

    readline.set_completer_delims(' ')
    readline.set_completer(complete)
    readline.parse_and_bind('tab: complete')


def _filter(text, kind, pattern):
    """IOS output modifiers: include (i), exclude (e), begin (b), section (s); PATTERN is a regular expression."""
    try:
        wanted = re.compile(pattern)
    except re.error:
        return "% Invalid input detected at '^' marker."
    lines = text.splitlines()
    if kind == 'i':
        return '\n'.join(l for l in lines if wanted.search(l))
    if kind == 'e':
        return '\n'.join(l for l in lines if not wanted.search(l))
    if kind == 'b':
        start = next((i for i, l in enumerate(lines) if wanted.search(l)), len(lines))
        return '\n'.join(lines[start:])
    found, keep = [], False
    for line in lines:  # section: a matching top-level line and the indented lines under it
        if not line.startswith(' '):
            keep = bool(wanted.search(line))
        if keep:
            found.append(line)
    return '\n'.join(found)
