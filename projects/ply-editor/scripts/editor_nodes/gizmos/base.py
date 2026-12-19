"""Base contract for editor-only transform gizmos."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from scripts.core.engine_port import EditorNodePort
    from scripts.services.history_service import HistoryService

__all__ = ("Gizmo", "SnapFn")

SnapFn = Callable[[float, float], tuple[float, float]]


class Gizmo(ABC):
    """Non-serialized interactive handle drawn inside an editor viewport."""

    visible: bool = True

    @property
    def is_dragging(self) -> bool:
        return False

    @abstractmethod
    def update(self, dt: float) -> None:
        """Process per-frame state updates."""

    @abstractmethod
    def draw(self, node: EditorNodePort, camera_zoom: float) -> None:
        """Render gizmo handles for ``node`` in world space."""

    @abstractmethod
    def handle_pointer(
        self,
        world_pos: tuple[float, float],
        *,
        pressed: bool,
        down: bool,
        released: bool,
        node: EditorNodePort,
        history: HistoryService,
        snap_fn: SnapFn | None = None,
    ) -> bool:
        """Process pointer interaction. Returns ``True`` when the gizmo consumed it."""

    def cancel(self) -> None:  # noqa: B027
        """Cancel any active drag gesture."""
