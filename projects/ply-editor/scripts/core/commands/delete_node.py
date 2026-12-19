"""Command to delete a scene node with full subtree snapshot undo."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from scripts.core.command import Command
from scripts.core.engine_port import SceneAccess
from scripts.core.errors import NodeNotFoundError
from scripts.core.node_ref import NodeRef

__all__ = ("DeleteNodeCommand",)


@dataclass
class DeleteNodeCommand(Command):
    """Remove a node (and its subtree) from the scene and restore it on undo."""

    ref: NodeRef
    kind: str = "node"
    parent: NodeRef | None = None
    index: int | None = None
    label: str = "Delete Node"
    _deleted: bool = field(default=False, init=False)
    _snapshot: list[dict[str, Any]] | None = field(default=None, init=False)

    def execute(self, scene: SceneAccess) -> None:
        if scene.find(self.ref.uid) is None:
            raise NodeNotFoundError(self.ref)
        export_subtree = getattr(scene, "export_subtree", None)
        if callable(export_subtree):
            self._snapshot = list(export_subtree(self.ref.uid))
        else:
            self._snapshot = None
        scene.remove(self.ref.uid)
        self._deleted = True

    def undo(self, scene: SceneAccess) -> None:
        if not self._deleted:
            return
        restore_subtree = getattr(scene, "restore_subtree", None)
        if self._snapshot and callable(restore_subtree):
            restored = restore_subtree(self._snapshot)
            if restored:
                self.ref = NodeRef(restored[0])
            self._deleted = False
            return
        parent_uid = self.parent.uid if self.parent is not None else None
        new_uid = scene.create(self.kind, parent_uid, self.index)
        self.ref = NodeRef(new_uid)
        self._deleted = False
