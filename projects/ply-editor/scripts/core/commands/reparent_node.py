"""Command to reparent a scene node."""

from __future__ import annotations

from dataclasses import dataclass

from scripts.core.command import Command
from scripts.core.engine_port import SceneAccess
from scripts.core.node_ref import NodeRef

__all__ = ("ReparentNodeCommand",)


@dataclass
class ReparentNodeCommand(Command):
    """Move a node from ``old_parent`` to ``new_parent``."""

    ref: NodeRef
    old_parent: NodeRef | None
    new_parent: NodeRef | None
    old_index: int | None = None
    new_index: int | None = None
    label: str = "Reparent Node"

    def execute(self, scene: SceneAccess) -> None:
        parent_uid = self.new_parent.uid if self.new_parent is not None else None
        scene.reparent(self.ref.uid, parent_uid, self.new_index)

    def undo(self, scene: SceneAccess) -> None:
        parent_uid = self.old_parent.uid if self.old_parent is not None else None
        scene.reparent(self.ref.uid, parent_uid, self.old_index)
