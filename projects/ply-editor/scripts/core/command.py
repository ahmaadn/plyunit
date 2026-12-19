"""Command base class and composite command for undoable editor actions."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence

from scripts.core.engine_port import SceneAccess

__all__ = ("Command", "CompositeCommand")


class Command(ABC):
    """A single reversible action executed through ``History``."""

    label: str = "Command"

    @abstractmethod
    def execute(self, scene: SceneAccess) -> None:
        """Apply the mutation."""

    @abstractmethod
    def undo(self, scene: SceneAccess) -> None:
        """Revert the mutation."""

    def merge(self, newer: Command) -> bool:
        """Absorb ``newer`` into this command during a gesture.

        Returns:
            ``True`` when ``newer`` was merged into ``self``.
        """
        return False


class CompositeCommand(Command):
    """Multiple commands grouped into a single undo/redo step."""

    def __init__(self, label: str, children: Sequence[Command]) -> None:
        self.label = label
        self._children: list[Command] = list(children)

    @property
    def children(self) -> tuple[Command, ...]:
        """Child commands executed in order."""
        return tuple(self._children)

    def execute(self, scene: SceneAccess) -> None:
        for child in self._children:
            child.execute(scene)

    def undo(self, scene: SceneAccess) -> None:
        for child in reversed(self._children):
            child.undo(scene)
