"""Adapter implementing ``SceneAccess`` over ``plyunit.SceneManager``."""

from __future__ import annotations

from typing import TYPE_CHECKING

import plyunit
from scripts.core.node_ref import NodeUid

if TYPE_CHECKING:
    from scripts.core.engine_port import NodePort

__all__ = ("SceneGateway",)


class SceneGateway(plyunit.ServiceUnit):
    """Thin adapter exposing the active plyunit scene through ``SceneAccess``.

    Note: ``plyunit.SceneManager.current`` is a property and ``NodeUnit`` does
    not yet carry a persistent ``uid``; lookups return ``None`` until scene
    node IDs are wired by the editor.
    """

    def __init__(self, scene_manager: plyunit.SceneManager | None = None) -> None:
        super().__init__("SceneGateway", tags={"service", "scene_gateway"})
        self._scene_manager: plyunit.SceneManager | None = scene_manager
        self._nodes: dict[NodeUid, NodePort] = {}

    def bind_scene_manager(self, scene_manager: plyunit.SceneManager) -> None:
        """Bind the engine ``SceneManager`` explicitly."""
        self._scene_manager = scene_manager

    @property
    def current_scene(self) -> object | None:
        """Return the active engine scene via the ``current`` property."""
        if self._scene_manager is None:
            return None
        return self._scene_manager.current

    def register_node(self, node: NodePort) -> None:
        """Register a node port by its ``NodeUid``."""
        self._nodes[node.uid] = node

    def find(self, uid: NodeUid) -> NodePort | None:
        return self._nodes.get(uid)

    def create(
        self, kind: str, parent: NodeUid | None, index: int | None = None
    ) -> NodeUid:
        _ = (kind, parent, index)
        raise NotImplementedError("Scene node creation is not wired yet.")

    def remove(self, uid: NodeUid) -> None:
        self._nodes.pop(uid, None)

    def reparent(
        self, uid: NodeUid, parent: NodeUid | None, index: int | None = None
    ) -> None:
        _ = (uid, parent, index)
        raise NotImplementedError("Scene node reparenting is not wired yet.")
