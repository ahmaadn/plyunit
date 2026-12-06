"""Internal and shared protocol types for the particles service."""

from __future__ import annotations

from typing import Protocol


class TileCollider(Protocol):
    """Protocol for world-space solid tile queries used by particle collisions."""

    def query_solid_rect(
        self, x: float, y: float
    ) -> tuple[float, float, float, float] | None:
        """Return ``(left, top, right, bottom)`` for a solid tile at ``(x, y)``."""
        ...


