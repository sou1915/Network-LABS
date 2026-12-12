"""Global configuration commands."""

from __future__ import annotations

from dataclasses import dataclass
from ipaddress import IPv4Network

from ...cli.reply import fail
from ...devices.routing import StaticRoute
from ...devices.switch import RESERVED_VLANS
from .handlers import command
from .passwords import is_type5, is_type7, type5, type7
from .system import LineSettings
from .vlans import parse_vlans

SECRET_REFUSED = '\n'.join([
    'ERROR: The secret you entered is not a valid encrypted secret.',
    'To enter an UNENCRYPTED secret, do not specify type 5 encryption.',
    'When you properly enter an UNENCRYPTED secret, it will be encrypted.',
])


@command
def end(session, parsed=None):
    session.enter('enable')
    if not session.quiet:
        session.system.log('%SYS-5-CONFIG_I: Configured from console by console')


@command
def exit_mode(session, parsed):
    session.enter('config')


@command
def do(session, parsed):
    return session.run_exec(parsed.args['command'], offset=parsed.starts[-1])


@command
def version(session, parsed):
    """Written at the top of a saved configuration; IOS takes it and changes nothing."""


@command
def service_timestamps(session, parsed):
    """Log messages are always stamped with the date and milliseconds here."""


# ---- names and passwords ----

@command
def hostname(session, parsed):
    name = parsed.args['name']
    if not all(c.isascii() and (c.isalnum() or c == '-') for c in name):
        return fail('% Hostname contains one or more illegal characters.')
    session.device.hostname = name


@command
def no_hostname(session, parsed):
    session.device.hostname = session.device.model.hostname


@command
def enable_secret(session, parsed):
    if 'hashed' in parsed.args:
        if not is_type5(parsed.args['hashed']):
            return fail(SECRET_REFUSED)
        session.settings.enable_secret = parsed.args['hashed']
    else:
        session.settings.enable_secret = type5(parsed.args['secret'], session.system.rng)


@command
def no_enable_secret(session, parsed):
    session.settings.enable_secret = None


@command
def enable_password(session, parsed):
    settings = session.settings
    if 'hidden' in parsed.args:
        if not is_type7(parsed.args['hidden']):
            return fail(session.marker(parsed.starts[-1]))
        settings.enable_password, settings.enable_password_encrypted = parsed.args['hidden'], True
    elif settings.password_encryption:
        settings.enable_password = type7(parsed.args['password'], _seed(session))
        settings.enable_password_encrypted = True
    else:
        settings.enable_password = parsed.args['password']
        settings.enable_password_encrypted = False


@command
def no_enable_password(session, parsed):
    session.settings.enable_password = None


def _seed(session) -> int:
    return session.system.rng.randrange(16)


@command
def service_password_encryption(session, parsed):
    """Encrypts the passwords already set, and every one set from now on."""
    settings = session.settings
    settings.password_encryption = True
    hidden: dict[str, str] = {}  # one text per password, as IOS writes lines in groups
    if settings.enable_password is not None and not settings.enable_password_encrypted:
        settings.enable_password = type7(settings.enable_password, _seed(session))
        settings.enable_password_encrypted = True
    for line in settings.lines.values():
        if line.password is not None and not line.encrypted:
            if line.password not in hidden:
                hidden[line.password] = type7(line.password, _seed(session))
            line.password, line.encrypted = hidden[line.password], True


@command
def no_service_password_encryption(session, parsed):
    session.settings.password_encryption = False  # what is encrypted stays encrypted


@command
def ip_domain_lookup(session, parsed):
    session.settings.domain_lookup = True


@command
def no_ip_domain_lookup(session, parsed):
    session.settings.domain_lookup = False


# ---- banner ----

@command
def banner_motd(session, parsed):
    """banner motd #text#: the first character (or ^C) delimits the text, which may span
    lines."""
    text = parsed.args['text']
    delimiter = '^C' if text.startswith('^C') else text[0]
    body = text[len(delimiter):]
    end_at = body.find(delimiter)
    if end_at >= 0:
        session.settings.banner_motd = body[:end_at]
        return ''
    _banner_lines(session, delimiter, body + '\n')
    return f"Enter TEXT message.  End with the character '{delimiter}'."


def _banner_lines(session, delimiter: str, text: str) -> None:
    def answer(line: str):
        end_at = line.find(delimiter)
        if end_at >= 0:
            session.settings.banner_motd = text + line[:end_at]
            return ''
        _banner_lines(session, delimiter, text + line + '\n')
        return ''
    session.ask('', answer)


@command
def no_banner_motd(session, parsed):
    session.settings.banner_motd = None


# ---- interfaces and lines ----

@command
def interface(session, parsed):
    name = parsed.args['name']
    device = session.device
    if device.kind == 'router':
        if name.startswith('Loopback'):
            device.add_loopback(name)
            session.enter('if-loopback', name)
        elif name.startswith('nve'):
            device.bridging.nve(name)
            session.enter('if-nve', name)
        elif '.' in name:
            device.add_subinterface(name)
            session.enter('subif', name)
        else:
            session.enter('if-router', name)
    elif name.startswith('Vlan'):
        device.add_svi(int(name[4:]))
        session.enter('if-svi', name)
    else:
        session.enter('if-switch', name)


@command
def no_interface(session, parsed):
    name = parsed.args['name']
    device = session.device
    if device.kind == 'router' and '.' in name:
        if name in device.subinterfaces:
            device.remove_subinterface(name)
            _forget(session, name)
        return ''
    if device.kind == 'router' and name.startswith(('Loopback', 'nve')):
        if name in device.loopbacks:
            device.remove_loopback(name)
        elif device.bridging is not None and name in device.bridging.nves:
            device.bridging.remove_nve(name)
        _forget(session, name)
        return ''
    if device.kind == 'switch' and name.startswith('Vlan'):
        vlan = int(name[4:])
        if vlan == 1:  # Vlan1 stays, back to how it left the factory
            device.set_svi_address(1, None)
            device.svi_shutdown[1] = True
            device.stack.changed()
        elif vlan in device.svi_shutdown:
            device.remove_svi(vlan)
        _forget(session, name)
        return ''
    return fail(session.marker(parsed.starts[-1]))  # a port cannot be removed


def _forget(session, name: str) -> None:
    for table in (session.settings.descriptions, session.settings.methods):
        table.pop(name, None)
    session.settings.reassembly.discard(name)


@command
def line(session, parsed):
    if 'console' in parsed.keywords:
        session.enter('line', ('con', [0]))
        return ''
    first = parsed.args['first']
    last = parsed.args.get('last', first)
    if last < first:
        return fail(session.marker(parsed.starts[-1]))
    numbers = list(range(first, last + 1))
    for number in numbers:  # new vty lines ask for a password, as the first five do
        session.settings.lines.setdefault(('vty', number), LineSettings(login=True))
    session.enter('line', ('vty', numbers))


# ---- routes (router) and default gateway (switch) ----

def _network(parsed) -> IPv4Network | None:
    try:
        return IPv4Network(f'{parsed.args["network"]}/{parsed.args["mask"]}')
    except ValueError:
        return None


@command
def ip_route(session, parsed):
    network = _network(parsed)
    if network is None:
        return fail('%Inconsistent address and mask')
    stack = session.device.stack
    next_hop = parsed.args.get('next_hop')
    port = parsed.args.get('interface')
    if next_hop is not None:
        own = [i for i in stack.interfaces.values() if i.address and i.address.ip == next_hop]
        if own:
            return fail("%Invalid next hop address (it's this router)")
    if port is not None and port not in stack.interfaces:
        return fail(session.marker(parsed.starts[4]))
    route = StaticRoute(network, next_hop, port, parsed.args.get('distance', 1))
    stack.statics = [s for s in stack.statics if (s.network, s.next_hop, s.interface)
                     != (network, next_hop, port)] + [route]
    stack.changed()


@command
def no_ip_route(session, parsed):
    network = _network(parsed)
    if network is None:
        return fail('%Inconsistent address and mask')
    stack = session.device.stack
    next_hop = parsed.args.get('next_hop')
    port = parsed.args.get('interface')
    gone = [s for s in stack.statics if s.network == network
            and next_hop in (None, s.next_hop) and port in (None, s.interface)]
    if not gone:
        return fail('%No matching route to delete')
    stack.statics = [s for s in stack.statics if s not in gone]
    stack.changed()


@command
def ip_default_gateway(session, parsed):
    session.device.stack.gateway = parsed.args['gateway']
    session.device.stack.changed()


@command
def no_ip_default_gateway(session, parsed):
    session.device.stack.gateway = None
    session.device.stack.changed()


# ---- VLANs (switch) ----

@dataclass
class VlanEdit:
    """What config-vlan mode holds; IOS applies it when the mode is left."""

    vlans: list[int]
    name: str | None = None
    default_name: bool = False

    def commit(self, session) -> None:
        switch = session.device
        for vlan in self.vlans:
            if vlan in RESERVED_VLANS:
                continue
            if self.default_name:
                switch.vlans.pop(vlan, None)
            switch.add_vlan(vlan, self.name)


@command
def vlan(session, parsed):
    vlans = parse_vlans(parsed.args['vlans'])
    if vlans is None:
        return fail(session.marker(parsed.starts[-1]))
    session.enter('vlan', VlanEdit(vlans))


@command
def no_vlan(session, parsed):
    vlans = parse_vlans(parsed.args['vlans'])
    if vlans is None:
        return fail(session.marker(parsed.starts[-1]))
    refused = []
    for number in vlans:
        if number == 1 or number in RESERVED_VLANS:
            refused.append(f'% Default VLAN {number} may not be deleted.')
        else:
            session.device.remove_vlan(number)
    if refused and len(refused) == len(vlans):
        return fail('\n'.join(refused))
    return '\n'.join(refused)


@command
def vlan_name(session, parsed):
    edit = session.target
    for number in edit.vlans:
        if number == 1 or number in RESERVED_VLANS:
            return fail(f'Default VLAN {number} may not have its name changed.')
    edit.name, edit.default_name = parsed.args['name'], False


@command
def no_vlan_name(session, parsed):
    edit = session.target
    edit.name, edit.default_name = None, True
