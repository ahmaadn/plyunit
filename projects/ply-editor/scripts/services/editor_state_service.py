"""Ephemeral editor state service (active tool, snap, physics target, status bar)."""

from __future__ import annotations

import plyunit
from scripts.core.models.map_document import MapTool
from scripts.core.models.ui import StatusType, UIState

__all__ = ("EditorStateService",)


class EditorStateService(plyunit.ServiceUnit):
    """Holds non-persisted editor UI and map tool state."""

    def __init__(self) -> None:
        super().__init__("EditorStateService", tags={"service", "editor_state"})
        self.active_tool: MapTool = "paint"
        self.snap_enabled: bool = True
        self.editing_physics_gid: int | None = None
        self.physics_snap_px: int = 1
        self.ui: UIState = UIState()

    def set_status(self, message: str, status: StatusType | None = None) -> None:
        self.ui.set_status(message, status)
