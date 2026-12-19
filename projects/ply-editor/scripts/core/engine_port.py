"""Engine boundary protocols matching the real plyunit API surface.

All core code depends on these protocols rather than concrete engine types,
so core and services remain testable without a window or GPU context.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Protocol, TypeVar

from scripts.core.node_ref import NodeUid

__all__ = (
    "EditorNodePort",
    "EditorSceneAccess",
    "NodePort",
    "SceneAccess",
    "ServiceLocator",
)

T = TypeVar("T")


class ServiceLocator(Protocol):
    """Minimal query surface matching ``plyunit.Unit`` lookup methods."""

    def one(self, target: str) -> object: ...
    def one_or_none(self, target: str) -> object | None: ...
    def group(self, tag: str) -> Iterable[object]: ...


class NodePort(Protocol):
    """Read/write view of a scene node exposed to core commands."""

    uid: NodeUid

    @property
    def name(self) -> str: ...

    @name.setter
    def name(self, value: str) -> None: ...

    def components(self) -> Iterable[object]: ...
    def get_component(self, kind: type[T]) -> T | None: ...


class EditorNodePort(NodePort, Protocol):
    """Extended scene node view supporting hierarchy and component edits."""

    kind: str
    parent_uid: NodeUid | None

    def children_uids(self) -> tuple[NodeUid, ...]: ...
    def attach_component(self, component: object) -> None: ...
    def detach_component(self, component: object) -> None: ...
    def rename(self, name: str) -> None: ...
    def sync_transform(self) -> None: ...


class SceneAccess(Protocol):
    """Single gateway through which core commands mutate the active scene."""

    def find(self, uid: NodeUid) -> NodePort | None: ...
    def create(
        self, kind: str, parent: NodeUid | None, index: int | None = None
    ) -> NodeUid: ...
    def remove(self, uid: NodeUid) -> None: ...
    def reparent(
        self, uid: NodeUid, parent: NodeUid | None, index: int | None = None
    ) -> None: ...


class EditorSceneAccess(SceneAccess, Protocol):
    """Full editor scene gateway supporting tree traversal and snapshots."""

    def find_editor(self, uid: NodeUid) -> EditorNodePort | None: ...
    def create_node(
        self,
        kind: str,
        parent: NodeUid | None,
        index: int | None = None,
        *,
        name: str | None = None,
        components: list[object] | None = None,
        uid: NodeUid | None = None,
    ) -> NodeUid: ...
    def roots(self) -> list[EditorNodePort]: ...
    def children(self, uid: NodeUid) -> list[EditorNodePort]: ...
    def iter_all(self) -> list[EditorNodePort]: ...
    def export_nodes(self) -> list[dict[str, Any]]: ...
    def export_subtree(self, uid: NodeUid) -> list[dict[str, Any]]: ...
    def restore_subtree(self, nodes: list[dict[str, Any]]) -> list[NodeUid]: ...
    def load_nodes(self, nodes: list[dict[str, Any]]) -> None: ...
    def clear(self) -> None: ...
