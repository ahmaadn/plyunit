"""Ephemeral editor state service (active tool, snap, zoom, status bar)."""

from __future__ import annotations

import plyunit
from scripts.core.models.ui import StatusType, UIState

__all__ = ("EditorStateService",)


class EditorStateService(plyunit.ServiceUnit):
    """Holds non-persisted editor UI and tool state."""

    def __init__(self) -> None:
        super().__init__("EditorStateService", tags={"service", "editor_state"})
        self.active_tool: str = "select"
        self.snap_enabled: bool = True
        self.mode: str = "edit"
        self.ui: UIState = UIState()

    def set_status(self, message: str, status: StatusType | None = None) -> None:
        self.ui.set_status(message, status)
