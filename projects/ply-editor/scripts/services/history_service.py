"""History service wrapping core ``History`` and marking documents/project dirty."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

import plyunit
from scripts.core.command import Command
from scripts.core.history import History, HistoryEvent
from scripts.core.limits import DEFAULT_UNDO_LIMIT
from scripts.core.models.document import Document

if TYPE_CHECKING:
    from scripts.core.engine_port import SceneAccess
    from scripts.services.project_service import ProjectService

__all__ = ("HistoryService",)


class HistoryService(plyunit.ServiceUnit):
    """Engine service owning the undo/redo command stack and dirty notifications."""

    def __init__(
        self,
        scene: SceneAccess,
        *,
        project: ProjectService | None = None,
        limit: int = DEFAULT_UNDO_LIMIT,
        on_change: Callable[[Command, HistoryEvent], None] | None = None,
    ) -> None:
        super().__init__("HistoryService", tags={"service", "history"})
        self._project = project
        self._on_change = on_change
        self._history = History(scene, listener=self._on_history, limit=limit)

    def bind_project(self, project: ProjectService) -> None:
        """Attach the owning ``ProjectService`` for dirty-flag propagation."""
        self._project = project

    def execute(self, command: Command) -> None:
        self._history.execute(command)

    def undo(self) -> Command | None:
        return self._history.undo()

    def redo(self) -> Command | None:
        return self._history.redo()

    def begin_gesture(self) -> None:
        self._history.begin_gesture()

    def end_gesture(self) -> None:
        self._history.end_gesture()

    def clear(self) -> None:
        self._history.clear()

    @property
    def can_undo(self) -> bool:
        return self._history.can_undo

    @property
    def can_redo(self) -> bool:
        return self._history.can_redo

    @property
    def undo_count(self) -> int:
        return self._history.undo_count

    @property
    def redo_count(self) -> int:
        return self._history.redo_count

    @property
    def in_gesture(self) -> bool:
        return self._history.in_gesture

    def peek_undo_label(self) -> str | None:
        return self._history.peek_undo_label()

    def peek_redo_label(self) -> str | None:
        return self._history.peek_redo_label()

    def _on_history(self, command: Command, event: HistoryEvent) -> None:
        doc = getattr(command, "doc", None)
        if isinstance(doc, Document):
            doc.mark_dirty()
        elif self._project is not None and self._project.workspace.active is not None:
            self._project.workspace.active.mark_dirty()
        if self._project is not None:
            self._project.mark_dirty()
        if self._on_change is not None:
            self._on_change(command, event)
