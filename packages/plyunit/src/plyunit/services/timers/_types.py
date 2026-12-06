"""Internal and shared handle types for the timers service."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    pass

TimeBase = Literal["fixed", "wall", "scaled"]
Callback = Callable[[], None]


