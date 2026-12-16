"""How IOS writes a time span: 00:00:38, 00:02:14.528, or an age that grows to 6d01h and
1w2d."""

from __future__ import annotations

from ...engine.scheduler import MILLISECOND, SECOND

DAY, WEEK = 86400, 7 * 86400  # seconds


def clock(micro: int) -> str:
    """hh:mm:ss, from microseconds."""
    seconds = max(0, micro) // SECOND
    return f'{seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}'


def precise(micro: int) -> str:
    """hh:mm:ss.mmm, from microseconds."""
    return f'{clock(micro)}.{max(0, micro) // MILLISECOND % 1000:03d}'


def age(seconds: int) -> str:
    """An age as `show ip route` prints it: 00:25:49 under a day, 6d01h under a week, then
    1w2d."""
    if seconds < DAY:
        return clock(seconds * SECOND)
    if seconds < WEEK:
        return f'{seconds // DAY}d{seconds // 3600 % 24:02d}h'
    return f'{seconds // WEEK}w{seconds % WEEK // DAY}d'
