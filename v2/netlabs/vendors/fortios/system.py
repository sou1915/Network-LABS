"""What FortiOS adds to a FortiGate: its configuration, the admin's password, the console
sessions, and what they started (ping options, sniffers, debug flow)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from ...engine.scheduler import SECOND
from .cmdb import Cmdb
from .session import FortiosSession
from .show import everything


@dataclass
class PingOptions:
    """execute ping-options: what the next execute ping uses."""

    repeat_count: int = 5
    data_size: int = 56
    timeout: int = 2  # seconds (see docs/FIDELITY.md)
    interval: int = 1
    ttl: int | None = None
    source: str = 'auto'


@dataclass
class Flow:
    """diagnose debug flow: the filter, and how many packets are still to be traced."""

    filters: dict = field(default_factory=dict)  # addr, saddr, daddr, proto
    remaining: int = 0
    trace_id: int = 0


class FortiosSystem:
    """FortiOS running on one FortiGate."""

    def __init__(self, device) -> None:
        self.device = device
        self.version = device.model.version
        self.cmdb = Cmdb(device)
        self.sessions: list[FortiosSession] = []
        self.password: str | None = None  # its SHA-256; None: empty, as from the factory
        self.ping_options = PingOptions()
        self.flow = Flow()
        self.debug = False  # diagnose debug enable
        self.jobs: list = []  # sniffers still running
        self.dirty = False
        self.booted_at = datetime.now().replace(microsecond=0)
        self.booted = device.clock.now
        device.firewall.tracer = self._tracer

    def close(self) -> None:
        for job in list(self.jobs):
            job.abort()
        self.device.firewall.tracer = None

    def session(self, quiet: bool = False) -> FortiosSession:
        return FortiosSession(self, quiet)

    def session_closed(self, session) -> None:
        for job in list(self.jobs):
            if job.session is session:
                job.abort()

    def changed(self) -> None:
        self.dirty = True

    def now(self) -> datetime:
        elapsed = self.device.clock.now - self.booted
        return self.booted_at + timedelta(microseconds=elapsed)

    def uptime(self) -> int:
        return (self.device.clock.now - self.booted) // SECOND

    # ---- the admin's password ----

    def password_matches(self, typed: str) -> bool:
        if self.password is None:
            return typed == ''
        return hashlib.sha256(typed.encode()).hexdigest() == self.password

    def set_password(self, typed: str) -> None:
        self.password = hashlib.sha256(typed.encode()).hexdigest()
        self.changed()

    # ---- the configuration ----

    def config_lines(self) -> list[str]:
        return everything(self.cmdb)

    def boot(self, lines: list[str]) -> list[str]:
        """Start on a saved configuration: each line typed again; those refused."""
        self.cmdb.reset()
        session = FortiosSession(self, quiet=True)
        refused = []
        for line in lines:
            if line.strip() and session.execute(line).failed:
                refused.append(line.strip())
        session.close()
        self.dirty = False
        return refused

    # ---- console messages: debug flow ----

    def log(self, line: str) -> None:
        for session in self.sessions:
            if not session.quiet and session.stage == 'cli':
                session.pending_log.append(line)

    def _tracer(self, packet):
        """What diagnose debug flow writes about PACKET (None: nothing)."""
        flow = self.flow
        if not self.debug or flow.remaining <= 0 or not _matches(flow.filters, packet):
            return None
        flow.remaining -= 1
        flow.trace_id += 1
        trace_id = flow.trace_id

        def say(message: str) -> None:
            self.log(f'id=20085 trace_id={trace_id} msg="{message}"')
        return say


def _matches(filters: dict, packet) -> bool:
    if 'addr' in filters and filters['addr'] not in (packet.src, packet.dst):
        return False
    if 'saddr' in filters and filters['saddr'] != packet.src:
        return False
    if 'daddr' in filters and filters['daddr'] != packet.dst:
        return False
    return 'proto' not in filters or filters['proto'] == packet.proto
