"""What an IOS XE router (the CSR1000V) adds: its ports' own lines, service instances
(config-if-srv), bridge domains (config-bdomain) and nve interfaces (config-if,
config-if-nve-vni). The bridging itself is in devices/bridging.py and devices/vxlan.py."""

from __future__ import annotations

from ...cli.reply import fail
from .handlers import command
from .text import lab_line


@command
def negotiation_auto(session, parsed):
    """Every port negotiates: the running-config always writes ` negotiation auto`."""


@command
def mop_default(session, parsed):
    """MOP is off: the running-config always writes ` no mop enabled`, ` no mop sysid`."""


@command
def exit_up(session, parsed):
    """`exit` in a sub-mode of a sub-mode: back to the mode it is in."""
    session.enter(*session.parent)


# ---- service instances (on a port) ----

@command
def service_instance(session, parsed):
    port = session.target
    service = session.device.bridging.service(port, parsed.args['number'])
    session.enter('srv', service, parent=('if-router', port))


@command
def no_service_instance(session, parsed):
    session.device.bridging.remove_service(session.target, parsed.args['number'])


@command
def efp_encapsulation(session, parsed):
    service = session.target
    kind = 'dot1q' if 'dot1q' in parsed.keywords else 'untagged'
    vlan = parsed.args.get('vlan')
    if service.pop and (kind, vlan) != (service.encapsulation, service.vlan):
        return fail(lab_line('efp_rewrite_first'))
    other = session.device.bridging.clash(service, kind, vlan)
    if other is not None:
        return fail(lab_line('efp_clash', other=other.number))
    service.encapsulation, service.vlan = kind, vlan


@command
def no_efp_encapsulation(session, parsed):
    service = session.target
    if service.pop:
        return fail(lab_line('efp_rewrite_first'))
    service.encapsulation, service.vlan = None, None


@command
def rewrite_pop(session, parsed):
    service = session.target
    if service.encapsulation != 'dot1q':
        return fail(lab_line('efp_rewrite'))
    service.pop = True


@command
def no_rewrite(session, parsed):
    session.target.pop = False


# ---- bridge domains ----

@command
def bridge_domain(session, parsed):
    session.enter('bdomain', session.device.bridging.domain(parsed.args['domain']))


@command
def no_bridge_domain(session, parsed):
    session.device.bridging.domains.pop(parsed.args['domain'], None)


@command
def bd_member_vni(session, parsed):
    domain, vni = session.target, parsed.args['vni']
    other = session.device.bridging.domain_of_vni(vni)
    if other is not None and other is not domain:
        return fail(lab_line('bd_vni_taken', vni=vni, domain=other.number))
    if domain.vni not in (None, vni):
        return fail(lab_line('bd_one_vni', vni=domain.vni))
    domain.vni = vni


@command
def no_bd_member_vni(session, parsed):
    if session.target.vni == parsed.args['vni']:
        session.device.bridging.forget_vni(session.target.vni)
        session.target.vni = None


@command
def bd_member_service(session, parsed):
    """A service instance of a port; it may be configured after, as the running-config
    writes the bridge domains before the interfaces."""
    domain, port = session.target, parsed.args['port']
    if port not in session.device.ports:
        return fail(lab_line('bd_member'))
    key = (port, parsed.args['number'])
    other = session.device.bridging.domain_of(key)
    if other is not None and other is not domain:
        return fail(lab_line('bd_service_taken', port=port, number=key[1], domain=other.number))
    if key not in domain.members:
        domain.members.append(key)


@command
def no_bd_member_service(session, parsed):
    key = (parsed.args['port'], parsed.args['number'])
    session.device.bridging.detach_service(session.target, key)


# ---- nve interfaces ----

def _nve(session):
    return session.device.bridging.nves[session.target]


@command
def nve_no_ip_address(session, parsed):
    """An nve interface has no address of its own: it takes its source interface's."""


@command
def source_interface(session, parsed):
    _nve(session).source = parsed.args['source']


@command
def no_source_interface(session, parsed):
    _nve(session).source = None


@command
def nve_member_vni(session, parsed):
    nve, vni = _nve(session), parsed.args['vni']
    other = session.device.bridging.nve_of_vni(vni)
    if other is not None and other is not nve:
        return fail(lab_line('nve_vni_taken', vni=vni, nve=other.name))
    nve.members.setdefault(vni, [])
    session.enter('nve-vni', (nve, vni), parent=('if-nve', nve.name))


@command
def no_nve_member_vni(session, parsed):
    vni = parsed.args['vni']
    if _nve(session).members.pop(vni, None) is not None:
        session.device.bridging.forget_vni(vni)


@command
def ingress_replication(session, parsed):
    (nve, vni), peer = session.target, parsed.args['peer']
    if peer.is_multicast or peer.is_unspecified or peer.is_loopback or \
            str(peer) == '255.255.255.255':
        return fail(lab_line('nve_peer', peer=peer))
    if peer not in nve.members[vni]:
        nve.members[vni].append(peer)


@command
def no_ingress_replication(session, parsed):
    (nve, vni), peer = session.target, parsed.args['peer']
    if peer in nve.members[vni]:
        nve.members[vni].remove(peer)
