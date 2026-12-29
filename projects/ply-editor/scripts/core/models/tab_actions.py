"""Tab bar action models shared between UI and DocumentService."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto

__all__ = ("TabAction", "TabActionKind")


class TabActionKind(Enum):
    """Types of actions the user can request through the tab bar."""

    ACTIVATE = auto()
    CLOSE = auto()
    CLOSE_OTHERS = auto()
    CLOSE_ALL = auto()
    SAVE = auto()
    NEW_MAP = auto()


@dataclass(slots=True)
class TabAction:
    """An action request on a tab."""

    kind: TabActionKind
    index: int = -1
    force: bool = False
