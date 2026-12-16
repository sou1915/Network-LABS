"""What the OSPF commands share: the processes and interfaces a command names, the role of a
router, and the lines several `show ip ospf` commands print alike."""

from __future__ import annotations

from ipaddress import IPv4Address

from ...cli.reply import fail
from ...net.ospf import OPTION_DC

NOT_RUNNING = '%OSPF: Router process {pid} is not running, please configure a router-id'
TITLE = '            OSPF Router with ID ({rid}) (Process ID {pid})'


def processes(session, parsed) -> list:
    """The processes a command names: PID alone, else all of them, the newest first."""
    pid = parsed.args.get('pid')
    found = reversed(list(session.device.ospf.processes.values()))
    return [process for process in found if pid is None or process.pid == pid]


def interfaces(process) -> list:
    """The OSPF interfaces of PROCESS as IOS lists them: by area, loopbacks first in each,
    then by address."""
    return [iface for area_id in sorted(process.areas, key=int)
            for iface in process.areas[area_id].ordered()]


def area_ids(process) -> list[IPv4Address]:
    """The areas of PROCESS: those with interfaces, and those its configuration names."""
    config = process.config
    found = set(process.areas) | {network.area for network in config.networks}
    found |= {settings.area for settings in process.manager.interfaces.values()
              if settings.process == process.pid and settings.area is not None}
    return sorted(found, key=int)


def role(process) -> str | None:
    abr, asbr = process.is_abr(), process.is_asbr()
    if abr and asbr:
        return 'It is an area border and autonomous system boundary router'
    if abr:
        return 'It is an area border router'
    if asbr:
        return 'It is an autonomous system boundary router'
    return None


def dc_bitless(lsas) -> int:
    return sum(1 for lsa in lsas if not lsa.options & OPTION_DC)


def missing_interface(session, parsed, index: int = -1):
    """The interface typed (word INDEX) does not exist: IOS marks its number."""
    typed, start = parsed.words[index], parsed.starts[index]
    digits = next((at for at, char in enumerate(typed) if char.isdigit()), 0)
    return fail(session.marker(start + digits))
