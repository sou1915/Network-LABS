"""What the workbench remembers from one session to the next, in a small JSON file of the
user's: for now, the theme. NETLABS_SETTINGS names another file (the tests use it)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def path() -> Path:
    """The file: where each system keeps an application's settings."""
    chosen = os.environ.get('NETLABS_SETTINGS')
    if chosen:
        return Path(chosen)
    home = Path.home()
    if sys.platform == 'win32':
        folder = Path(os.environ.get('APPDATA') or home / 'AppData' / 'Roaming')
    elif sys.platform == 'darwin':
        folder = home / 'Library' / 'Application Support'
    else:
        folder = Path(os.environ.get('XDG_CONFIG_HOME') or home / '.config')
    return folder / 'Network LABS' / 'settings.json'


def load() -> dict:
    """The settings; none if the file is missing or unreadable."""
    try:
        settings = json.loads(path().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return settings if isinstance(settings, dict) else {}


def save(**changes) -> None:
    """Remember CHANGES with the other settings. A file that cannot be written is not an
    error: the workbench works the same, it forgets."""
    settings = load() | changes
    try:
        target = path()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(settings, indent=2, sort_keys=True) + '\n',
                          encoding='utf-8')
    except OSError:
        pass
