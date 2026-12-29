"""Interactive plyunit + Rapier2D physics examples.

Every example is a full ``SceneUnit`` using ``NodeUnit``, ``PhysicsBody``,
``PhysicsArea``, ``PhysicsDebugDraw``, ``RayCast2D`` / ``ShapeCast2D``, and
the optional ``ImGui`` service for menus and controls.

Run via CLI:

    uv run plyunit-example --physics
    uv run plyunit-example --physics <name>
    uv run plyunit-example --physics --list
"""

from __future__ import annotations

__all__ = ("CATEGORIES", "EXAMPLES")


def __getattr__(name: str) -> object:
    if name in ("EXAMPLES", "CATEGORIES"):
        from examples.physics import _registry

        return getattr(_registry, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
