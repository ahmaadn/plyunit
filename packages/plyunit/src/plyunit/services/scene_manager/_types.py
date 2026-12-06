"""Internal and shared types for the scene_manager service."""

from __future__ import annotations

from enum import Enum, auto
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    pass


class TransitionKind(Enum):
    """Kinds of scene transition supported by :class:`SceneManager`."""

    PUSH = auto()
    """Push a new scene on top of the stack."""
    POP = auto()
    """Pop the top scene from the stack."""
    CHANGE = auto()
    """Replace the top scene (pop + push in one operation)."""
    REPLACE_ALL = auto()
    """Clear the whole stack, then push the new scene as root."""


