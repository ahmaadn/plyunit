"""Transient node selection service (never persisted to scene files)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import plyunit
from scripts.core.node_ref import NodeRef

if TYPE_CHECKING:
    from scripts.core.engine_port import NodePort, SceneAccess

__all__ = ("SelectionService",)


class SelectionService(plyunit.ServiceUnit):
    """Stores selected ``NodeRef`` handles and resolves them lazily."""

    def __init__(self, gateway: SceneAccess) -> None:
        super().__init__("SelectionService", tags={"service", "selection"})
        self._gateway = gateway
        self._refs: list[NodeRef] = []

    def set(self, refs: list[NodeRef]) -> None:
        self._refs = list(refs)

    def clear(self) -> None:
        self._refs.clear()

    def refs(self) -> tuple[NodeRef, ...]:
        return tuple(self._refs)

    def contains(self, ref: NodeRef) -> bool:
        return ref in self._refs

    def prune(self) -> None:
        """Drop any selected references whose nodes no longer exist in the scene."""
        self._refs = [
            ref for ref in self._refs if self._gateway.find(ref.uid) is not None
        ]

    def primary(self) -> NodePort | None:
        """Return the first selected node that still exists, or ``None``."""
        for ref in self._refs:
            node = self._gateway.find(ref.uid)
            if node is not None:
                return node
        return None
