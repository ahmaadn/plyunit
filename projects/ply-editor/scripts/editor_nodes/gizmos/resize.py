"""Resize gizmo skeleton matching REFACTOR.md."""

from __future__ import annotations

from scripts.editor_nodes.gizmos.base import Gizmo

__all__ = ("ResizeGizmo",)


class ResizeGizmo(Gizmo):
    """Skeleton gizmo for future bounds resizing handles."""

    def update(self, dt: float) -> None:
        _ = dt
