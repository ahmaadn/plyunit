"""Command to attach a component to a scene node (skeleton matching REFACTOR.md)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from scripts.core.command import Command
from scripts.core.engine_port import SceneAccess
from scripts.core.errors import NodeNotFoundError
from scripts.core.node_ref import NodeRef

__all__ = ("AddComponentCommand",)


@dataclass
class AddComponentCommand(Command):
    """Attach a component instance to a node via explicit attach/detach hooks."""

    ref: NodeRef
    component: Any
    on_attach: Callable[[Any, Any], None]
    on_detach: Callable[[Any, Any], None]
    label: str = "Add Component"

    def execute(self, scene: SceneAccess) -> None:
        node = scene.find(self.ref.uid)
        if node is None:
            raise NodeNotFoundError(self.ref)
        self.on_attach(node, self.component)

    def undo(self, scene: SceneAccess) -> None:
        node = scene.find(self.ref.uid)
        if node is None:
            raise NodeNotFoundError(self.ref)
        self.on_detach(node, self.component)
