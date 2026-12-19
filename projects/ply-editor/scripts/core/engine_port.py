"""Engine boundary protocols matching the real plyunit API surface.

All core code depends on these protocols rather than concrete engine types,
so core and services remain testable without a window or GPU context.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol, TypeVar

from scripts.core.node_ref import NodeUid

__all__ = ("NodePort", "SceneAccess", "ServiceLocator")

T = TypeVar("T")


class ServiceLocator(Protocol):
    """Minimal query surface matching ``plyunit.Unit`` lookup methods."""

    def one(self, target: str) -> object: ...
    def one_or_none(self, target: str) -> object | None: ...
    def group(self, tag: str) -> Iterable[object]: ...


class NodePort(Protocol):
    """Read/write view of a scene node exposed to core commands."""

    uid: NodeUid
    name: str

    def components(self) -> Iterable[object]: ...
    def get_component(self, kind: type[T]) -> T | None: ...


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
