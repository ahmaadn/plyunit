"""Command to create a scene node."""

from __future__ import annotations

from dataclasses import dataclass, field

from scripts.core.command import Command
from scripts.core.engine_port import SceneAccess
from scripts.core.node_ref import NodeRef, NodeUid

__all__ = ("CreateNodeCommand",)


@dataclass
class CreateNodeCommand(Command):
    """Create a node under ``parent`` and remove it on undo."""

    kind: str
    parent: NodeRef | None = None
    index: int | None = None
    label: str = "Create Node"
    created_uid: NodeUid | None = field(default=None, init=False)

    def execute(self, scene: SceneAccess) -> None:
        parent_uid = self.parent.uid if self.parent is not None else None
        self.created_uid = scene.create(self.kind, parent_uid, self.index)

    def undo(self, scene: SceneAccess) -> None:
        if self.created_uid is not None:
            scene.remove(self.created_uid)
            self.created_uid = None
