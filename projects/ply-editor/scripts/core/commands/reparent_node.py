"""Command to reparent a scene node with cycle validation."""

from __future__ import annotations

from dataclasses import dataclass

from scripts.core.command import Command
from scripts.core.engine_port import SceneAccess
from scripts.core.errors import NodeNotFoundError
from scripts.core.node_ref import NodeRef, NodeUid

__all__ = ("ReparentNodeCommand",)


def _is_descendant(
    scene: SceneAccess, candidate_uid: NodeUid, ancestor_uid: NodeUid
) -> bool:
    find_editor = getattr(scene, "find_editor", None)
    if not callable(find_editor):
        return False
    current_uid: NodeUid | None = candidate_uid
    visited: set[NodeUid] = set()
    while current_uid is not None and current_uid not in visited:
        if current_uid == ancestor_uid:
            return True
        visited.add(current_uid)
        node = find_editor(current_uid)
        if node is None:
            return False
        current_uid = node.parent_uid
    return False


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
        if scene.find(self.ref.uid) is None:
            raise NodeNotFoundError(self.ref)
        parent_uid = self.new_parent.uid if self.new_parent is not None else None
        if self.new_parent is not None and parent_uid is not None:
            if scene.find(parent_uid) is None:
                raise NodeNotFoundError(self.new_parent)
            if parent_uid == self.ref.uid or _is_descendant(
                scene, parent_uid, self.ref.uid
            ):
                raise ValueError(
                    "Cannot reparent a node onto itself or its descendant."
                )
        scene.reparent(self.ref.uid, parent_uid, self.new_index)

    def undo(self, scene: SceneAccess) -> None:
        parent_uid = self.old_parent.uid if self.old_parent is not None else None
        scene.reparent(self.ref.uid, parent_uid, self.old_index)
