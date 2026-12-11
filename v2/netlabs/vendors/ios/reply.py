"""What a typed line gives back."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass
class Reply:
    """What a typed line printed. `job` brings more output over time (a ping); `closed`: the
    session ended; `failed`: IOS refused the command."""

    text: str = ''
    job: Any = None
    closed: bool = False
    failed: bool = False


@dataclass
class Question:
    """IOS asks something (a password, a file name, a confirmation); the next line answers."""

    prompt: str
    answer: Callable[[str], Any]
    hidden: bool = False


def fail(text: str) -> Reply:
    """A command IOS refused, with what it printed."""
    return Reply(text, failed=True)
