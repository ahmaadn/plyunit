"""Shared backend-agnostic physics components."""

from __future__ import annotations

from .debug_draw import PhysicsDebugDraw
from .physics_area import PhysicsArea
from .physics_body import PhysicsBody

__all__ = ("PhysicsArea", "PhysicsBody", "PhysicsDebugDraw")
