"""Translate gizmo skeleton matching REFACTOR.md."""

from __future__ import annotations

from scripts.editor_nodes.gizmos.base import Gizmo

__all__ = ("TranslateGizmo",)


class TranslateGizmo(Gizmo):
    """Skeleton gizmo for future node translation handles."""

    def update(self, dt: float) -> None:
        _ = dt
