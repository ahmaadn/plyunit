"""Ephemeral editor state service (active tool, snap, physics target, status bar)."""

from __future__ import annotations

from dataclasses import dataclass, field

from scripts.core.models.map_document import MapTool
from scripts.core.models.ui import StatusType, UIState

__all__ = ("EditorStateService",)


@dataclass
class EditorStateService:
    """Holds non-persisted editor UI and map tool state."""

    active_tool: MapTool = "paint"
    snap_enabled: bool = True
    editing_physics_gid: int | None = None
    physics_snap_px: int = 1
    ui: UIState = field(default_factory=UIState)

    def set_status(self, message: str, status: StatusType | None = None) -> None:
        self.ui.set_status(message, status)
