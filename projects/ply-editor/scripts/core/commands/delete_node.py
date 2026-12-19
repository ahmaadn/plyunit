"""Command to delete a scene node."""

from __future__ import annotations

from dataclasses import dataclass, field

from scripts.core.command import Command
from scripts.core.engine_port import SceneAccess
from scripts.core.errors import NodeNotFoundError
from scripts.core.node_ref import NodeRef

__all__ = ("DeleteNodeCommand",)


@dataclass
class DeleteNodeCommand(Command):
    """Remove a node from the scene and recreate it on undo."""

    ref: NodeRef
    kind: str = "node"
    parent: NodeRef | None = None
    index: int | None = None
    label: str = "Delete Node"
    _deleted: bool = field(default=False, init=False)

    def execute(self, scene: SceneAccess) -> None:
        if scene.find(self.ref.uid) is None:
            raise NodeNotFoundError(self.ref)
        scene.remove(self.ref.uid)
        self._deleted = True

    def undo(self, scene: SceneAccess) -> None:
        if not self._deleted:
            return
        parent_uid = self.parent.uid if self.parent is not None else None
        new_uid = scene.create(self.kind, parent_uid, self.index)
        self.ref = NodeRef(new_uid)
        self._deleted = False
