"""The interfaces of a device in the order IOS lists them, each with its status and line
protocol, as `show ip interface brief` prints them."""

from __future__ import annotations


def interface_states(device):
    """(interface, status, protocol) in the order IOS lists them."""
    if device.kind == 'switch':
        for vlan in sorted(device.svi_shutdown):
            name = f'Vlan{vlan}'
            up = device.stack.interfaces[name].is_up
            yield name, *_status(device.svi_shutdown[vlan], up)
    for name, port in device.ports.items():
        yield name, *_status(port.shutdown, port.is_up)
        for sub in sorted(getattr(device, 'subinterfaces', {}).values(), key=_sub_number):
            if sub.port is port:
                yield sub.name, *_status(sub.shutdown, port.is_up)
    loopbacks = getattr(device, 'loopbacks', {})
    for name in sorted(loopbacks, key=lambda n: int(n[8:])):
        yield name, *_status(loopbacks[name].shutdown, True)
    bridging = getattr(device, 'bridging', None)
    for name in sorted(bridging.nves if bridging else (), key=lambda n: int(n[3:])):
        nve = bridging.nves[name]  # up with an address to send from, as in show nve interface
        yield name, *_status(nve.shutdown, nve.address is not None)


def interface_status(device) -> dict[str, tuple[str, str]]:
    """{interface: (status, protocol)}, in the order IOS lists the interfaces."""
    return {name: (status, protocol) for name, status, protocol in interface_states(device)}


def interface_order(device) -> list[str]:
    """The interfaces of DEVICE that can route, in the order IOS lists them."""
    return [name for name in interface_status(device) if not name.startswith('nve')]


def _status(shutdown: bool, up: bool) -> tuple[str, str]:
    if shutdown:
        return 'administratively down', 'down'
    return ('up', 'up') if up else ('down', 'down')


def _sub_number(sub) -> int:
    return int(sub.name.rpartition('.')[2])
