"""Windows on a PC: its language, its clock and its Command Prompt windows."""

from __future__ import annotations

from datetime import datetime, timedelta

LANGUAGES = ('fr', 'en')


class WindowsSystem:
    """The Windows a PC runs. Its network settings live on the PC itself (address, gateway,
    DNS server); Windows only adds how they are shown."""

    def __init__(self, device, language: str = 'fr') -> None:
        if language not in LANGUAGES:
            raise ValueError(f'unknown Windows language: {language!r}')
        self.device = device
        self.language = language
        self.sessions: list = []
        self.dns_cache: dict = {}  # names.Cached, by lower-case name (ipconfig /displaydns)
        # The PC's clock shows the computer's own date and time, then follows the lab's.
        self.epoch = datetime.now() - timedelta(microseconds=device.clock.now)

    def now(self, when: int) -> datetime:
        """The PC's date and time at lab time WHEN (a lease obtained, a lease's end)."""
        return self.epoch + timedelta(microseconds=when)

    def session(self):
        """A new Command Prompt window."""
        from .session import WindowsSession
        return WindowsSession(self)

    def close(self) -> None:
        for session in list(self.sessions):
            session.close()
