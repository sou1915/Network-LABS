"""What the fabric reports to its listeners: frames on cables and device decisions."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ..net.packets import Frame
    from .port import Port


@dataclass
class Hop:
    """A frame on a cable, from one port to the other."""

    frame: Frame
    sender: Port
    receiver: Port
    sent: int
    arrives: int
    lost: bool = False


@dataclass(frozen=True)
class Note:
    """A decision a device made, as a code and values (the interface words it)."""

    time: int
    device: Any
    code: str
    data: dict = field(default_factory=dict)
