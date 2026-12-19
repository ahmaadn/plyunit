"""Commands to attach or detach a component on a scene node."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from scripts.core.command import Command
from scripts.core.engine_port import SceneAccess
from scripts.core.errors import NodeNotFoundError
from scripts.core.node_ref import NodeRef

__all__ = ("AddComponentCommand", "RemoveComponentCommand")


def _default_attach(node: Any, component: Any) -> None:
    attach = getattr(node, "attach_component", None)
    if callable(attach):
        attach(component)
        return
    raise TypeError(f"Node {type(node).__name__} does not support attach_component")


def _default_detach(node: Any, component: Any) -> None:
    detach = getattr(node, "detach_component", None)
    if callable(detach):
        detach(component)
        return
    raise TypeError(f"Node {type(node).__name__} does not support detach_component")


@dataclass
class AddComponentCommand(Command):
    """Attach a component instance to a node (uses ``EditorNodePort`` by default)."""

    ref: NodeRef
    component: Any
    on_attach: Callable[[Any, Any], None] | None = None
    on_detach: Callable[[Any, Any], None] | None = None
    label: str = "Add Component"

    def execute(self, scene: SceneAccess) -> None:
        node = scene.find(self.ref.uid)
        if node is None:
            raise NodeNotFoundError(self.ref)
        hook = self.on_attach if self.on_attach is not None else _default_attach
        hook(node, self.component)

    def undo(self, scene: SceneAccess) -> None:
        node = scene.find(self.ref.uid)
        if node is None:
            raise NodeNotFoundError(self.ref)
        hook = self.on_detach if self.on_detach is not None else _default_detach
        hook(node, self.component)


@dataclass
class RemoveComponentCommand(Command):
    """Detach a component instance from a node and restore it on undo."""

    ref: NodeRef
    component: Any
    on_attach: Callable[[Any, Any], None] | None = None
    on_detach: Callable[[Any, Any], None] | None = None
    label: str = "Remove Component"

    def execute(self, scene: SceneAccess) -> None:
        node = scene.find(self.ref.uid)
        if node is None:
            raise NodeNotFoundError(self.ref)
        hook = self.on_detach if self.on_detach is not None else _default_detach
        hook(node, self.component)

    def undo(self, scene: SceneAccess) -> None:
        node = scene.find(self.ref.uid)
        if node is None:
            raise NodeNotFoundError(self.ref)
        hook = self.on_attach if self.on_attach is not None else _default_attach
        hook(node, self.component)
