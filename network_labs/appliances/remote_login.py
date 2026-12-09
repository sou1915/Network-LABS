"""Telnet and SSH into a lab device, as IOS lets them in: what « line vty 0 4 » (or 0 15), the usernames, the RSA key and
« access-class » allow, with IOS's own answers. A Huawei device reads VRP's own lines instead: « user-interface vty 0 4 »
(authentication-mode, set authentication password, protocol inbound), the « aaa » view's local users and their
service-type, « stelnet server enable ». A MikroTik device reads « /ip service » (which services answer, from where) and
« /user » (admin with an empty password until changed), routeros_store.

The session itself is the target's CLI (guest_console), entered once the login succeeds; the address must answer for
real (a ping from where the command was typed, through the running guests) and no access list on the way may drop the
TCP connection (23 for Telnet, 22 for SSH, through the network model).
"""
import ipaddress
import re

from . import ios_store

REFUSED = '% Connection refused by remote host'
TIMED_OUT = '% Connection timed out; remote host not responding'
DEFAULT_VTY = {'header': 'line vty 0 4', 'lines': ['login']}  # what a Cisco device starts with


def huawei(node):
    """A Huawei device: VRP's « user-interface vty », « aaa » and « stelnet server enable » say who logs in."""
    from .vendor_config import dialect
    return dialect(node) == 'vrp'


def mikrotik(node):
    """A MikroTik device: RouterOS always asks a user and a password (« Login: »)."""
    from .vendor_config import dialect
    return dialect(node) == 'routeros'


def _blocks(node):
    return ios_store.config(node)['blocks'] if node.get('cli_config') else []


def _global(node):
    return ios_store.config(node)['global'] if node.get('cli_config') else []


def vty(node):
    """The lines of the device's vty block (0 4, else 0 15; IOS's default when none was typed; VRP's user-interface vty)."""
    if huawei(node):
        return next((b['lines'] for b in _blocks(node) if b['header'].startswith('user-interface vty 0')), [])
    return next((b for b in _blocks(node) if b['header'] == 'line vty 0 4'),
                next((b for b in _blocks(node) if b['header'] == 'line vty 0 15'), DEFAULT_VTY))['lines']


def _value(lines, prefix):
    return next((l for l in lines if l.lower().startswith(prefix)), None)


def transports(node):
    if huawei(node):  # « protocol inbound telnet|ssh|all »; Telnet unless « undo telnet server enable », SSH once enabled
        line = _value(vty(node), 'protocol inbound ')
        words = {'telnet', 'ssh'} if line is None or line.lower().endswith(' all') else {line.lower().split()[-1]}
        servers = {'telnet'} - ({'telnet'} if 'undo telnet server enable' in _global(node) else set())
        return words & (servers | ({'ssh'} if 'stelnet server enable' in _global(node) else set()))
    line = _value(vty(node), 'transport input ')
    if line is None:
        return {'telnet', 'ssh'}
    words = set(line.lower().split()[2:])
    return {'telnet', 'ssh'} if 'all' in words else set() if 'none' in words else words


def login(node):
    """'local' (usernames), 'line' (the line password) or None (no login asked)."""
    if mikrotik(node):
        return 'local'
    if huawei(node):  # VRP asks the vty password unless « authentication-mode aaa » (users) or « none »
        mode = (_value(vty(node), 'authentication-mode ') or 'authentication-mode password').split()[-1].lower()
        return {'aaa': 'local', 'none': None}.get(mode, 'line')
    line = _value(vty(node), 'login')
    return None if line is None else 'local' if line.lower() == 'login local' else 'line'


def line_password(node):
    if huawei(node):
        line = _value(vty(node), 'set authentication password ')
        return line.split()[-1] if line else None
    line = _value(vty(node), 'password ')
    return ios_store.password_of(line) if line else None


def _aaa(node):
    return next((b['lines'] for b in _blocks(node) if b['header'] == 'aaa'), [])


def user_ok(node, user, typed, kind='telnet'):
    """Whether USER (a « username … secret|password … » line; on VRP a « local-user » whose service-type has KIND) logs
    in with TYPED."""
    if mikrotik(node):
        from .routeros_store import user_ok as routeros_user
        return routeros_user(node, user, typed, kind)
    if huawei(node):
        lines = _aaa(node)
        word = re.escape(user)
        password = next((l for l in lines if re.fullmatch(rf'local-user {word} password (cipher|irreversible-cipher) \S+', l)), None)
        service = next((l for l in lines if re.fullmatch(rf'local-user {word} service-type .+', l)), '')
        return password is not None and password.split()[-1] == typed and kind in service.split()[3:]
    for line in _global(node):
        words = line.split()
        if words[:2] == ['username', user]:
            low = [w.lower() for w in words]
            if 'secret' in low:
                return ios_store.secret_hash(typed) == ios_store.stored_secret(line)
            if 'password' in low:
                return typed == ios_store.password_of(line)
    return False


def has_users(node):
    if huawei(node):
        return any(l.startswith('local-user ') for l in _aaa(node))
    return any(l.lower().startswith('username ') for l in _global(node))


def ssh_ready(node):
    """IOS answers SSH once RSA keys exist (« crypto key generate rsa », which needs « ip domain-name »); VRP once
    « stelnet server enable » is set."""
    if huawei(node):
        return 'stelnet server enable' in _global(node)
    lines = [l.lower() for l in _global(node)]
    return any(l.startswith('crypto key generate rsa') for l in lines) and any(l.startswith('ip domain-name ') for l in lines)


def access_class_allows(node, source):
    """« access-class N in » on the vty lines: the source must be permitted by list N (its first matching entry)."""
    line = _value(vty(node), 'access-class ')
    if line is None:
        return True
    from .acl import evaluate
    name = line.split()[1]
    if name not in (node.get('acls') or {}):
        return True  # IOS lets everything in when the list does not exist
    probe = dict(node, acl_ports={'vty': name})
    return evaluate(probe, 'vty', {'source': str(source), 'destination': '0.0.0.0', 'protocol': 'tcp'}) == 'permit'


def owner(spec, address):
    """The device holding ADDRESS (a port, subinterface or management SVI), or None."""
    from .network_model import addresses
    address = ipaddress.IPv4Address(address)
    for node in spec['nodes']:
        if any(a.ip == address for a in addresses(node).values()):
            return node
    return None


def opening(kind, target, source):
    """Why a TELNET/SSH session to TARGET from SOURCE stops before the login, as IOS says it; None when the login starts."""
    if target is None or target.get('role') == 'host' or target.get('runtime') != 'firecracker':
        return REFUSED
    if mikrotik(target):  # the service enabled on its usual port, the source in its « address » list
        from .routeros_store import service_open
        return None if service_open(target, kind, source) else REFUSED
    if kind not in transports(target) or (kind == 'ssh' and not ssh_ready(target)):
        return REFUSED
    if source is not None and not access_class_allows(target, source):
        return REFUSED
    if kind == 'ssh' and login(target) != 'local':
        return REFUSED  # SSH asks a username: login local (or AAA, not in the lab)
    if login(target) == 'line' and not line_password(target):
        return 'Password required, but none set'
    return None


def parse(command):
    """('telnet', None, address) / ('ssh', user, address) for « telnet A » / « ssh -l USER A », else None."""
    words = command.split()
    if len(words) == 2 and words[0].lower() == 'telnet':
        return 'telnet', None, words[1]
    if len(words) == 2 and words[0].lower() == 'stelnet':  # VRP's SSH client: it asks the username
        return 'ssh', None, words[1]
    if len(words) == 4 and words[0].lower() == 'ssh' and words[1] == '-l':
        return 'ssh', words[2], words[3]
    if len(words) == 2 and words[0].lower() == 'ssh' and re.fullmatch(r'[^@\s]+@\S+', words[1]):
        user, _, address = words[1].partition('@')
        return 'ssh', user, address
    return None
