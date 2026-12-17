"""What IOS adds to a router or a switch: the settings the engine does not use, the
startup-config, the console log, and the terminal sessions."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from ...engine.events import Note
from ...engine.scheduler import MILLISECOND, SECOND
from .names import IosNames

LINEPROTO_DELAY = SECOND  # IOS reports the line protocol about a second after the link
LINEPROTO = '%LINEPROTO-5-UPDOWN: Line protocol on Interface '
DEFAULT_TIMEOUT = (10, 0)  # exec-timeout 10 0, which IOS does not write in the configuration
CLOCK_START = datetime(1993, 3, 1)  # an IOS clock that was never set starts here
_DAYS = ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')
_MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')


@dataclass
class LineSettings:
    """One terminal line (`line con 0`, `line vty 3`): shown in the running-config."""

    password: str | None = None  # as typed, or its type 7 text once encrypted
    encrypted: bool = False
    login: bool = False
    exec_timeout: tuple[int, int] | None = None  # None: the default, 10 minutes
    logging_synchronous: bool = False
    transport_input: str | None = None


@dataclass
class IosSettings:
    """IOS settings that change what the device prints, not what it forwards."""

    descriptions: dict = field(default_factory=dict)
    duplex: dict = field(default_factory=dict)
    speed: dict = field(default_factory=dict)
    methods: dict = field(default_factory=dict)  # how each address was set: manual or NVRAM
    reassembly: set = field(default_factory=set)  # interfaces with ip virtual-reassembly in
    password_encryption: bool = False
    enable_secret: str | None = None  # the type 5 text
    enable_password: str | None = None
    enable_password_encrypted: bool = False
    banner_motd: str | None = None  # the text between the delimiters
    domain_lookup: bool = True
    domain_name: str | None = None  # ip domain name
    name_servers: list = field(default_factory=list)  # IPv4Address, in order (at most 6)
    hosts: dict = field(default_factory=dict)  # ip host: the name as typed, its addresses
    lines: dict = field(default_factory=dict)  # ('con', 0) or ('vty', n): LineSettings


class IosSystem:
    """IOS running on one device."""

    def __init__(self, device) -> None:
        self.device = device
        self.names = IosNames(device)
        self.version = device.model.version  # 15.1, 15.0, 17.3
        self.xe = device.model.xe  # IOS XE: its own commands and layouts
        self.settings = new_settings(device.kind)
        self.learnt: dict = {}  # names DNS answered (dns_lookup.Learnt), by lower-case name
        self.startup: str | None = None
        self.sessions: list = []
        self.rng = random.Random(device.name)
        self.booted = device.clock.now
        self.last_change: int | None = None  # lab time
        self.saved_at: str | None = None  # the clock when it was saved, as NVRAM keeps it
        self.dirty = False  # changed since the last save
        self._states: dict[str, str] | None = self._interface_states()
        device.fabric.listeners.append(self._event)

    def close(self) -> None:
        """The device left the lab: stop listening."""
        if self._event in self.device.fabric.listeners:
            self.device.fabric.listeners.remove(self._event)

    # ---- time ----

    def now(self, when: int | None = None) -> datetime:
        """The device's clock (at lab time WHEN): 1 March 1993 when the device booted."""
        elapsed = (self.device.clock.now if when is None else when) - self.booted
        return CLOCK_START + timedelta(microseconds=elapsed)

    def timestamp(self) -> str:
        """*Mar  1 00:02:13.441, as `service timestamps log datetime msec` stamps a message."""
        now = self.now()
        milli = now.microsecond // MILLISECOND
        return f'*{_MONTHS[now.month - 1]} {now.day:>2} {now:%H:%M:%S}.{milli:03d}'

    def clock_text(self, when: int | None = None, precise: bool = False) -> str:
        """00:05:12 UTC Mon Mar 1 1993; with PRECISE, as `show clock` prints it:
        *00:05:12.345 UTC Mon Mar 1 1993 (the * of a clock that was never set)."""
        now = self.now(when)
        day = f'{_DAYS[now.weekday()]} {_MONTHS[now.month - 1]} {now.day} {now.year}'
        if precise:
            return f'*{now:%H:%M:%S}.{now.microsecond // MILLISECOND:03d} UTC {day}'
        return f'{now:%H:%M:%S} UTC {day}'

    # ---- console log ----

    def log(self, message: str) -> None:
        """A message for every open console."""
        line = f'{self.timestamp()}: {message}'
        for session in self.sessions:
            if not session.quiet:
                session.pending_log.append(line)

    def _event(self, event) -> None:
        if isinstance(event, Note) and event.device is self.device:
            if event.code in ('port.up', 'port.down'):
                self.refresh()
            elif event.code == 'dhcp.conflict':
                ip = event.data['ip']
                self.log(f'%DHCPD-4-PING_CONFLICT: DHCP address conflict:  server pinged {ip}.')
            elif event.code in OSPF_LOGS:
                message = _ospf_log(event.code, event.data)
                if message is not None:
                    self.log(message)

    def _interface_states(self) -> dict[str, str]:
        """'admin', 'down' or 'up' for each port, loopback and VLAN interface."""
        device = self.device
        states = {}
        for name, port in device.ports.items():
            states[name] = 'admin' if port.shutdown else 'up' if port.is_up else 'down'
        for name, loopback in getattr(device, 'loopbacks', {}).items():
            states[name] = 'admin' if loopback.shutdown else 'up'
        for vlan, shut in getattr(device, 'svi_shutdown', {}).items():
            name = f'Vlan{vlan}'
            up = device.stack.interfaces[name].is_up
            states[name] = 'admin' if shut else 'up' if up else 'down'
        return states

    def refresh(self) -> None:
        """Log each port or VLAN interface whose state changed since the last look."""
        if self._states is None:
            return  # booting
        states = self._interface_states()
        for name, state in states.items():
            before = self._states.get(name)
            if before is None and name.startswith('Loopback'):  # a new loopback
                if state == 'up':
                    self.log(f'{LINEPROTO}{name}, changed state to up')
                continue
            before = before or 'down'  # a new VLAN interface starts down
            if before != state:
                self._report(name, before, state)
        self._states = states

    def _report(self, name: str, before: str, state: str) -> None:
        if state == 'admin':
            self.log(f'%LINK-5-CHANGED: Interface {name}, changed state to administratively down')
        else:
            self.log(f'%LINK-3-UPDOWN: Interface {name}, changed state to {state}')
        if 'up' in (before, state):
            protocol = 'up' if state == 'up' else 'down'
            message = f'{LINEPROTO}{name}, changed state to '
            self.device.clock.call_later(LINEPROTO_DELAY, self.log, message + protocol)

    # ---- sessions and configuration ----

    def session(self):
        from .session import IosSession
        return IosSession(self)

    def running_config(self) -> str:
        from .running import running_config
        return running_config(self)

    def changed(self) -> None:
        """A configuration command changed the running-config."""
        self.last_change = self.device.clock.now
        self.dirty = True

    def save(self) -> None:
        """copy running-config startup-config."""
        from .running import config_text
        self.saved_at = self.clock_text()
        self.startup = config_text(self)
        self.dirty = False

    def boot(self, startup: str | None = None) -> list[str]:
        """Start as after a reload: factory settings, then STARTUP (the configuration NVRAM
        holds, or None). Returns the lines IOS refused."""
        self._states = None
        self.device.factory_reset(shut=startup is None)
        self.settings = new_settings(self.device.kind)
        self.learnt = {}
        self.booted = self.device.clock.now
        refused = self.apply(startup, method='NVRAM') if startup else []
        self.last_change = None
        self.dirty = False
        self._states = self._interface_states()
        return refused

    def apply(self, text: str, method: str = 'manual') -> list[str]:
        """Read configuration TEXT as IOS reads a file; returns the lines it refused."""
        from .session import IosSession
        session = IosSession(self, quiet=True)
        session.method = method
        session.mode = 'config'
        refused = []
        for line in text.splitlines():
            stripped = line.strip()
            if session.question is None:
                if not stripped or stripped.startswith('!') or stripped == 'end':
                    continue
            if session.execute(line.rstrip()).failed:
                refused.append(stripped)
        session.enter('config')  # what config-vlan mode holds is applied when it is left
        session.close()
        return refused


OSPF_LOGS = {
    'ospf.adjacency': '%OSPF-5-ADJCHG: Process {process}, Nbr {neighbor} on {interface} '
                      'from {old} to {new}, {reason}',
    'ospf.no-router-id': '%OSPF-4-NORTRID: OSPF process {process} failed to allocate unique '
                         'router-id and cannot start',
    'ospf.duplicate-id': '%OSPF-4-DUP_RTRID_NBR: OSPF detected duplicate router-id {router} '
                         'from {source} on interface {interface}',
    'ospf.wrong-area': '%OSPF-4-ERRRCV: Received invalid packet: mismatch area ID, from '
                       'backbone area must be virtual-link but not found from {source}, '
                       '{interface}',
}


def _ospf_log(code: str, data: dict) -> str | None:
    """What IOS logs for an OSPF event; None when it logs nothing (a change of state that
    log-adjacency-changes leaves out, a packet of another area that is not the backbone)."""
    if code == 'ospf.adjacency':
        if not data['logged']:
            return None
        if data['new'] == 'DOWN':  # Neighbor Down: Dead timer expired
            data = {**data, 'reason': f'Neighbor Down: {data["reason"]}'}
    if code == 'ospf.wrong-area' and int(data['area']):
        return None
    return OSPF_LOGS[code].format(**data)


def new_settings(kind: str) -> IosSettings:
    """IOS settings as the device leaves the factory: vty lines ask for a password."""
    settings = IosSettings()
    settings.lines[('con', 0)] = LineSettings()
    for number in range(16 if kind == 'switch' else 5):
        settings.lines[('vty', number)] = LineSettings(login=True)
    return settings
