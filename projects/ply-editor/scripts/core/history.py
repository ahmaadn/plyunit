"""Undo/redo stack with gesture coalescing for continuous drag interactions."""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from scripts.core.command import Command
from scripts.core.engine_port import SceneAccess
from scripts.core.limits import DEFAULT_UNDO_LIMIT

__all__ = ("History", "HistoryEvent", "HistoryListener")

HistoryEvent = Literal["execute", "undo", "redo"]
HistoryListener = Callable[[Command, HistoryEvent], None]


class History:
    """Bounded undo/redo command stack supporting gesture coalescing."""

    def __init__(
        self,
        scene: SceneAccess,
        listener: HistoryListener | None = None,
        *,
        limit: int = DEFAULT_UNDO_LIMIT,
    ) -> None:
        self._scene = scene
        self._listener = listener
        self._limit = max(1, limit)
        self._undo: list[Command] = []
        self._redo: list[Command] = []
        self._in_gesture = False
        self._gesture_head: Command | None = None

    def execute(self, command: Command) -> None:
        """Execute ``command``, record it for undo, and clear redo."""
        command.execute(self._scene)
        self._redo.clear()
        if self._try_merge_into_gesture(command):
            self._notify(command, "execute")
            return
        self._push(command)
        if self._in_gesture:
            self._gesture_head = command
        self._notify(command, "execute")

    def undo(self) -> Command | None:
        """Undo the most recent command and return it, or ``None`` if empty."""
        if not self._undo:
            return None
        command = self._undo.pop()
        command.undo(self._scene)
        self._redo.append(command)
        self._notify(command, "undo")
        return command

    def redo(self) -> Command | None:
        """Redo the most recently undone command and return it, or ``None``."""
        if not self._redo:
            return None
        command = self._redo.pop()
        command.execute(self._scene)
        self._undo.append(command)
        self._notify(command, "redo")
        return command

    def begin_gesture(self) -> None:
        """Start coalescing subsequent compatible commands into one undo step."""
        self._in_gesture = True
        self._gesture_head = None

    def end_gesture(self) -> None:
        """End the active gesture."""
        self._in_gesture = False
        self._gesture_head = None

    def clear(self) -> None:
        """Discard all undo/redo entries and end any active gesture."""
        self._undo.clear()
        self._redo.clear()
        self._in_gesture = False
        self._gesture_head = None

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    @property
    def undo_count(self) -> int:
        return len(self._undo)

    @property
    def redo_count(self) -> int:
        return len(self._redo)

    @property
    def in_gesture(self) -> bool:
        return self._in_gesture

    def peek_undo_label(self) -> str | None:
        """Label of the next command to undo, or ``None``."""
        return self._undo[-1].label if self._undo else None

    def peek_redo_label(self) -> str | None:
        """Label of the next command to redo, or ``None``."""
        return self._redo[-1].label if self._redo else None

    def _try_merge_into_gesture(self, command: Command) -> bool:
        head = self._gesture_head
        return self._in_gesture and head is not None and head.merge(command)

    def _push(self, command: Command) -> None:
        self._undo.append(command)
        if len(self._undo) > self._limit:
            del self._undo[0]

    def _notify(self, command: Command, event: HistoryEvent) -> None:
        if self._listener is not None:
            self._listener(command, event)
