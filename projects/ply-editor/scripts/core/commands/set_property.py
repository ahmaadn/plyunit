"""Command to change one field on a component of a scene node."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from scripts.core.command import Command
from scripts.core.engine_port import SceneAccess
from scripts.core.errors import NodeNotFoundError
from scripts.core.node_ref import NodeRef

__all__ = ("SetPropertyCommand",)


@dataclass
class SetPropertyCommand(Command):
    """Set a single component field on a node, coalescing within a gesture."""

    ref: NodeRef
    component: type
    field: str
    old: Any
    new: Any
    label: str = "Set Property"

    def execute(self, scene: SceneAccess) -> None:
        self._apply(scene, self.new)

    def undo(self, scene: SceneAccess) -> None:
        self._apply(scene, self.old)

    def merge(self, newer: Command) -> bool:
        if not isinstance(newer, SetPropertyCommand):
            return False
        same_target = (
            newer.ref == self.ref
            and newer.component is self.component
            and newer.field == self.field
        )
        if not same_target:
            return False
        self.new = newer.new
        return True

    def _apply(self, scene: SceneAccess, value: Any) -> None:
        node = scene.find(self.ref.uid)
        if node is None:
            raise NodeNotFoundError(self.ref)
        comp = node.get_component(self.component)
        if comp is None:
            raise NodeNotFoundError(self.ref, detail=self.component.__name__)
        setattr(comp, self.field, value)
