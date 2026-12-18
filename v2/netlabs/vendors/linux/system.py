"""Ubuntu Server 24.04 on a server: its user, what sudo remembers, its terminal sessions.

The installer makes one user, in the sudo group, uid 1000; the lab's terminal opens already
logged in as that user, on the console (a login shell). The network settings live on the
server itself (devices/linux.py): netplan's file, the kernel's tables.
"""

from __future__ import annotations

import hashlib
import re

USER_NAME = re.compile(r'[a-z][-a-z0-9_]{0,31}')  # adduser's NAME_REGEX (/etc/adduser.conf)
DEFAULT_USER = 'ubuntu'
DEFAULT_PASSWORD = 'ubuntu'
UID = 1000  # the first user the installer makes


def digest(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()


def check_user(name: str) -> None:
    if not USER_NAME.fullmatch(name) or name == 'root':
        raise ValueError(f'bad user name: {name!r}')


class LinuxSystem:
    """The Ubuntu a server runs."""

    def __init__(self, device, user: str = DEFAULT_USER,
                 password: str = DEFAULT_PASSWORD) -> None:
        check_user(user)
        self.device = device
        self.user = user
        self.password = digest(password)  # its SHA-256: the lab's /etc/shadow
        self.uid = UID
        self.sessions: list = []
        # ~/.sudo_as_admin_successful: once a sudo worked, bash stops showing its hint
        self.admin_successful = False
        # each user's ~/.bash_history (root's too): what their shells added when they ended
        self.history_files: dict[str, list[str]] = {}

    def password_matches(self, typed: str) -> bool:
        return digest(typed) == self.password

    def set_account(self, user: str, password: str | None) -> None:
        """A new user name (its histories start again), and a new password unless None."""
        check_user(user)
        if user != self.user:
            self.close()  # its terminals end first, keeping their history
            self.history_files.pop(self.user, None)
        self.user = user
        if password is not None:
            self.password = digest(password)

    def session(self):
        """A new terminal, logged in as the user."""
        from .session import LinuxSession
        return LinuxSession(self)

    def close(self) -> None:
        for session in list(self.sessions):
            session.close()
