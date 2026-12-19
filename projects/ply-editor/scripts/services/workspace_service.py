"""Workspace service owning open tabs and active document state."""

from __future__ import annotations

import plyunit
from scripts.core.models.workspace import WorkspaceState

__all__ = ("WorkspaceService",)


class WorkspaceService(plyunit.ServiceUnit):
    """Owns the active ``WorkspaceState`` (tabs, active tab, scanning flag)."""

    def __init__(self, state: WorkspaceState | None = None) -> None:
        super().__init__("WorkspaceService", tags={"service", "workspace"})
        self.state: WorkspaceState = state if state is not None else WorkspaceState()
