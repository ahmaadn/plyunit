"""Stable node identity types safe to store in commands and selection."""

from __future__ import annotations

from dataclasses import dataclass
from typing import NewType

__all__ = ("NodeRef", "NodeUid")

NodeUid = NewType("NodeUid", int)


@dataclass(frozen=True, slots=True)
class NodeRef:
    """Stable reference to a scene node. Safe to hold across frames and undo."""

    uid: NodeUid
