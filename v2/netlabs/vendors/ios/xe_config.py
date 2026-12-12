"""The parts of the running-config an IOS XE router (the CSR1000V, IOS XE 17.3) writes its
own way: bridge domains, its ports' lines and service instances, and nve interfaces. The
layouts are a CSR1000V's (docs/FIDELITY.md)."""

from __future__ import annotations

PORT_LINES = [' negotiation auto', ' no mop enabled', ' no mop sysid']


def bridge_domains(device) -> list[str]:
    """`bridge-domain 10 ` (IOS XE 17.3 ends the line with a space), its VNI, then its
    service instances."""
    bridging = device.bridging
    if bridging is None:
        return []
    lines = []
    for number in sorted(bridging.domains):
        domain = bridging.domains[number]
        lines.append(f'bridge-domain {number} ')
        if domain.vni is not None:
            lines.append(f' member vni {domain.vni}')
        lines += [f' member {port} service-instance {service}'
                  for port, service in domain.members]
        lines.append('!')
    return lines


def services(device, port: str) -> list[str]:
    """The service instances of PORT, last in its block, each closed by ` !`."""
    found = [s for s in device.bridging.services.values() if s.port == port]
    lines = []
    for service in sorted(found, key=lambda s: s.number):
        lines.append(f' service instance {service.number} ethernet')
        if service.encapsulation == 'untagged':
            lines.append('  encapsulation untagged')
        elif service.encapsulation == 'dot1q':
            lines.append(f'  encapsulation dot1q {service.vlan}')
        if service.pop:
            lines.append('  rewrite ingress tag pop 1 symmetric')
        lines.append(' !')
    return lines


def nves(system) -> list[list[str]]:
    """One block per nve interface: its VNIs, each with its VTEPs, then the MOP lines."""
    bridging = system.device.bridging
    blocks = []
    for name in sorted(bridging.nves, key=lambda n: int(n[3:])):
        nve = bridging.nves[name]
        lines = [f'interface {name}']
        description = system.settings.descriptions.get(name)
        if description is not None:
            lines.append(f' description {description}')
        lines.append(' no ip address')
        if nve.shutdown:
            lines.append(' shutdown')
        if nve.source is not None:
            lines.append(f' source-interface {nve.source}')
        for vni, peers in nve.members.items():
            lines.append(f' member vni {vni}')
            if peers:
                lines += [f'  ingress-replication {peer}' for peer in peers] + [' !']
        blocks.append(lines + PORT_LINES[1:])
    return blocks
