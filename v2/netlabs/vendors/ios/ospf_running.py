"""OSPF in the running-config: the `ip ospf` lines of an interface, and a `router ospf`
block for each process, after the interfaces."""

from __future__ import annotations

from ...devices.ospf.config import DEFAULT_REFERENCE
from ...devices.ospf.manager import POINT_TO_POINT_TEXT
from .states import interface_order

# The order of the `ip ospf` lines: IOS 15.1, then IOS XE 17.
ORDERS = {False: ('network', 'dead', 'hello', 'priority', 'cost', 'mtu-ignore', 'area'),
          True: ('network', 'dead', 'hello', 'priority', 'mtu-ignore', 'area', 'cost')}


def interface_lines(system, name: str) -> list[str]:
    """` ip ospf network point-to-point`, ` ip ospf 1 area 0`... for interface NAME."""
    ospf = getattr(system.device, 'ospf', None)
    settings = None if ospf is None else ospf.interfaces.get(name)
    if settings is None:
        return []
    found = {}
    if settings.network is not None:
        found['network'] = f' ip ospf network {settings.network}'
    if settings.dead is not None:
        found['dead'] = f' ip ospf dead-interval {settings.dead}'
    if settings.hello is not None:
        found['hello'] = f' ip ospf hello-interval {settings.hello}'
    if settings.priority is not None and settings.network != POINT_TO_POINT_TEXT:
        found['priority'] = f' ip ospf priority {settings.priority}'
    if settings.cost is not None:
        found['cost'] = f' ip ospf cost {settings.cost}'
    if settings.mtu_ignore:
        found['mtu-ignore'] = ' ip ospf mtu-ignore'
    if settings.process is not None:
        area = ospf.settings[settings.process].area_text(settings.area)
        found['area'] = f' ip ospf {settings.process} area {area}'
    return [found[field] for field in ORDERS[system.xe] if field in found]


def router_blocks(system) -> list[str]:
    """Each `router ospf` block, then its `!`."""
    ospf = getattr(system.device, 'ospf', None)
    lines = []
    for pid in sorted(ospf.settings if ospf is not None else ()):
        lines += _router(system.device, ospf.settings[pid]) + ['!']
    return lines


def _router(device, config) -> list[str]:
    lines = [f'router ospf {config.pid}']
    if config.router_id is not None:
        lines.append(f' router-id {config.router_id}')
    if config.log_detail:
        lines.append(' log-adjacency-changes detail')
    elif not config.log_changes:
        lines.append(' no log-adjacency-changes')
    if config.reference != DEFAULT_REFERENCE:
        lines.append(f' auto-cost reference-bandwidth {config.reference}')
    names = interface_order(device)
    if config.passive_default:
        lines.append(' passive-interface default')
        lines += [f' no passive-interface {name}' for name in names if name in config.active]
    else:
        lines += [f' passive-interface {name}' for name in names if name in config.passive]
    for network in sorted(config.networks, key=lambda n: (int(n.address), int(n.wildcard))):
        lines.append(f' network {network.address} {network.wildcard} area '
                     f'{config.area_text(network.area)}')
    default = config.default_route
    if default is not None:
        words = ['default-information originate'] + (['always'] if default.always else [])
        words += [f'metric {default.metric}'] if default.metric is not None else []
        words += ['metric-type 1'] if default.metric_type == 1 else []
        lines.append(' ' + ' '.join(words))
    return lines

