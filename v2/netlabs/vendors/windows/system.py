"""Windows on a PC: its language and its Command Prompt windows."""

from __future__ import annotations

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

    def session(self):
        """A new Command Prompt window."""
        from .session import WindowsSession
        return WindowsSession(self)

    def close(self) -> None:
        for session in list(self.sessions):
            session.close()
