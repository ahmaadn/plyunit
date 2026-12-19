"""Base contract for editor-only transform gizmos (skeleton matching REFACTOR.md)."""

from __future__ import annotations

from abc import ABC, abstractmethod

__all__ = ("Gizmo",)


class Gizmo(ABC):
    """Non-serialized interactive handle drawn inside an editor viewport."""

    visible: bool = True

    @abstractmethod
    def update(self, dt: float) -> None:
        """Process pointer interaction for the current frame."""
