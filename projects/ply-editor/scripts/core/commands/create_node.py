"""Command to create a scene node."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from scripts.core.command import Command
from scripts.core.engine_port import SceneAccess
from scripts.core.models.scene_components import decode_component
from scripts.core.node_ref import NodeRef, NodeUid

__all__ = ("CreateNodeCommand",)


@dataclass
class CreateNodeCommand(Command):
    """Create a node under ``parent`` and remove it on undo."""

    kind: str
    parent: NodeRef | None = None
    index: int | None = None
    name: str | None = None
    initial_components: list[dict[str, Any]] | None = None
    label: str = "Create Node"
    created_uid: NodeUid | None = field(default=None, init=False)
    _preferred_uid: NodeUid | None = field(default=None, init=False)

    def execute(self, scene: SceneAccess) -> None:
        parent_uid = self.parent.uid if self.parent is not None else None
        create_node_fn = getattr(scene, "create_node", None)
        if callable(create_node_fn):
            components: list[object] | None = None
            if self.initial_components is not None:
                components = []
                for raw in self.initial_components:
                    decoded = decode_component(raw)
                    if decoded is not None:
                        components.append(decoded)
            self.created_uid = create_node_fn(
                self.kind,
                parent_uid,
                self.index,
                name=self.name,
                components=components,
                uid=self._preferred_uid,
            )
        else:
            self.created_uid = scene.create(self.kind, parent_uid, self.index)
        self._preferred_uid = self.created_uid

    def undo(self, scene: SceneAccess) -> None:
        if self.created_uid is not None:
            scene.remove(self.created_uid)
            self.created_uid = None
