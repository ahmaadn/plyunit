"""TransformStore: per-scene C SoA storage for hierarchical 2D transforms."""

from __future__ import annotations

import importlib
from collections.abc import Buffer, Iterator
from typing import TYPE_CHECKING, Protocol, cast, overload

if TYPE_CHECKING:
    from plyunit.core.units.node_unit import NodeUnit

_NONE = -1
"""Sentinel index meaning "no node" in the SoA link arrays."""

_INITIAL_CAPACITY = 64
"""Default initial slot capacity of a TransformStore."""


class _ArrayView[T](Buffer, Protocol):
    """Read-only sequence and buffer-protocol view over a C SoA column."""

    def __len__(self) -> int: ...

    @overload
    def __getitem__(self, index: int) -> T: ...

    @overload
    def __getitem__(self, index: slice) -> list[T]: ...

    def __getitem__(self, index: int | slice) -> T | list[T]: ...

    def __iter__(self) -> Iterator[T]: ...


class _NativeTransformStore(Protocol):
    """Typed surface of the C ``NativeTransformStore`` class."""

    @property
    def count(self) -> int: ...

    @property
    def capacity(self) -> int: ...

    @property
    def nodes(self) -> list[NodeUnit | None]: ...

    @property
    def local_x(self) -> _ArrayView[float]: ...

    @property
    def local_y(self) -> _ArrayView[float]: ...

    @property
    def local_rot(self) -> _ArrayView[float]: ...

    @property
    def local_sx(self) -> _ArrayView[float]: ...

    @property
    def local_sy(self) -> _ArrayView[float]: ...

    @property
    def world_x(self) -> _ArrayView[float]: ...

    @property
    def world_y(self) -> _ArrayView[float]: ...

    @property
    def world_rot(self) -> _ArrayView[float]: ...

    @property
    def world_sx(self) -> _ArrayView[float]: ...

    @property
    def world_sy(self) -> _ArrayView[float]: ...

    @property
    def prev_world_x(self) -> _ArrayView[float]: ...

    @property
    def prev_world_y(self) -> _ArrayView[float]: ...

    @property
    def prev_world_rot(self) -> _ArrayView[float]: ...

    @property
    def prev_world_sx(self) -> _ArrayView[float]: ...

    @property
    def prev_world_sy(self) -> _ArrayView[float]: ...

    @property
    def parent(self) -> _ArrayView[int]: ...

    @property
    def first_child(self) -> _ArrayView[int]: ...

    @property
    def next_sibling(self) -> _ArrayView[int]: ...

    @property
    def dirty(self) -> _ArrayView[bool]: ...

    @property
    def fresh(self) -> _ArrayView[bool]: ...

    def bind(self, py_store: TransformStore, node: NodeUnit, /) -> int: ...
    def unbind(self, py_store: TransformStore, node: NodeUnit, /) -> None: ...
    def reparent(
        self, py_store: TransformStore, node: NodeUnit, new_parent: NodeUnit | None, /
    ) -> None: ...
    def begin_suppress_topo(self) -> None: ...
    def end_suppress_topo(self) -> None: ...
    def write_local(
        self,
        index: int,
        x: float | None,
        y: float | None,
        rot: float | None,
        sx: float | None,
        sy: float | None,
        /,
    ) -> None: ...
    def mark_dirty_subtree(self, index: int, /) -> None: ...
    def apply_physics_state(
        self,
        index: int,
        local_pos: tuple[float, float],
        local_rot: float,
        world_pos: tuple[float, float],
        world_rot: float,
        previous_world_pos: tuple[float, float],
        previous_world_rot: float,
        previous_world_scale: tuple[float, float] | None,
        world_scale: tuple[float, float] | None,
        /,
    ) -> None: ...
    def reset_interpolation(self, index: int, /) -> None: ...
    def sync(self) -> list[int]: ...
    def lerp_world(
        self, index: int, alpha: float, /
    ) -> tuple[tuple[float, float], float, tuple[float, float]]: ...
    def get_slot_transform(
        self, index: int, kind: int, /
    ) -> tuple[tuple[float, float], float, tuple[float, float]]: ...
    def get_slot_pos(self, index: int, kind: int, /) -> tuple[float, float]: ...
    def get_slot_rot(self, index: int, kind: int, /) -> float: ...
    def get_slot_scale(self, index: int, kind: int, /) -> tuple[float, float]: ...
    def set_slot_transform(
        self,
        index: int,
        kind: int,
        x: float,
        y: float,
        rot: float,
        sx: float,
        sy: float,
        /,
    ) -> None: ...
    def set_slot_pos(self, index: int, kind: int, x: float, y: float, /) -> None: ...
    def set_slot_rot(self, index: int, kind: int, rot: float, /) -> None: ...
    def set_slot_scale(
        self, index: int, kind: int, sx: float, sy: float, /
    ) -> None: ...
    def get_dirty(self, index: int, /) -> bool: ...
    def set_dirty(self, index: int, value: bool, /) -> None: ...


class _NativeTransformModule(Protocol):
    """Typed surface of the mandatory ``plyunit._transform_fast`` C extension."""

    def NativeTransformStore(
        self, capacity: int = _INITIAL_CAPACITY
    ) -> _NativeTransformStore: ...
    def version(self) -> str: ...


def _load_native() -> _NativeTransformModule:
    """Import ``plyunit._transform_fast`` or fail fast without fallback."""
    try:
        module = importlib.import_module("plyunit._transform_fast")
    except Exception as exc:
        raise RuntimeError(
            "C-extension plyunit._transform_fast is required for TransformStore "
            "(no NumPy/Python fallback). Reinstall with a C compiler available:\n"
            "  uv sync --reinstall-package plyunit-native\n"
            "  cd packages/plyunit-native && "
            "python setup.py build_ext --inplace --compiler=mingw32\n"
            "See also: ./init.sh and ./verify.sh in the repository root."
        ) from exc
    return cast("_NativeTransformModule", module)


class TransformStore:
    """Per-SceneUnit C SoA for local/world/previous_world transforms and links.

    Topo invariant: parent index < child index. Sync scans linearly by index.
    Live slots are dense in ``[0, _count)`` via swap-with-last unbind.
    """

    __slots__ = ("_native",)

    def __init__(self, capacity: int = _INITIAL_CAPACITY) -> None:
        """Initialize an empty native store with the given initial capacity.

        Args:
            capacity: Initial capacity (minimum 1).
        """
        ext = _load_native()
        self._native: _NativeTransformStore = ext.NativeTransformStore(max(1, capacity))

    def bind(self, node: NodeUnit) -> int:
        """Allocate a slot, copy transforms from TransformState, link hierarchy."""
        return self._native.bind(self, node)

    def unbind(self, node: NodeUnit) -> None:
        """Swap-with-last free; keep live slots dense in ``[0, _count)``."""
        self._native.unbind(self, node)

    def reparent(self, node: NodeUnit, new_parent: NodeUnit | None) -> None:
        """Update parent links and restore parent_index < child topo."""
        self._native.reparent(self, node, new_parent)

    def begin_suppress_topo(self) -> None:
        """Temporarily disable topology (parent < child) maintenance."""
        self._native.begin_suppress_topo()

    def end_suppress_topo(self) -> None:
        """Re-enable topology maintenance (pair of begin_*)."""
        self._native.end_suppress_topo()

    def write_local(
        self,
        index: int,
        *,
        x: float | None = None,
        y: float | None = None,
        rot: float | None = None,
        sx: float | None = None,
        sy: float | None = None,
    ) -> None:
        """Rewrite local transform fields for slot ``index`` and mark dirty."""
        self._native.write_local(index, x, y, rot, sx, sy)

    def mark_dirty_subtree(self, index: int) -> None:
        """Mark the entire subtree of ``index`` as dirty (world recompute needed)."""
        self._native.mark_dirty_subtree(index)

    def apply_physics_state(
        self,
        index: int,
        local_pos: tuple[float, float],
        local_rot: float,
        world_pos: tuple[float, float],
        world_rot: float,
        previous_world_pos: tuple[float, float],
        previous_world_rot: float,
        *,
        previous_world_scale: tuple[float, float] | None = None,
        world_scale: tuple[float, float] | None = None,
    ) -> None:
        """Write local+world+previous_world without dirty cascade (dynamic physics)."""
        self._native.apply_physics_state(
            index,
            local_pos,
            local_rot,
            world_pos,
            world_rot,
            previous_world_pos,
            previous_world_rot,
            previous_world_scale,
            world_scale,
        )

    def reset_interpolation(self, index: int) -> None:
        """Align previous_world with world for slot ``index``."""
        self._native.reset_interpolation(index)

    def sync(self) -> list[int]:
        """Linear dirty scan by index (``parent < child``) in native C SoA.

        Returns:
            list[int]: Indices whose world transforms were recomputed.
        """
        return self._native.sync()

    @property
    def count(self) -> int:
        """Number of live slots (dense ``[0, _count)``)."""
        return self._native.count

    @property
    def capacity(self) -> int:
        """Current allocated slot capacity of the native store."""
        return self._native.capacity

    @property
    def _count(self) -> int:
        return self._native.count

    @property
    def _capacity(self) -> int:
        return self._native.capacity

    @property
    def _nodes(self) -> list[NodeUnit | None]:
        return self._native.nodes

    @property
    def _parent(self) -> _ArrayView[int]:
        return self._native.parent

    @property
    def _first_child(self) -> _ArrayView[int]:
        return self._native.first_child

    @property
    def _next_sibling(self) -> _ArrayView[int]:
        return self._native.next_sibling

    @property
    def _dirty(self) -> _ArrayView[bool]:
        return self._native.dirty

    @property
    def _fresh(self) -> _ArrayView[bool]:
        return self._native.fresh

    @property
    def _local_x(self) -> _ArrayView[float]:
        return self._native.local_x

    @property
    def _local_y(self) -> _ArrayView[float]:
        return self._native.local_y

    @property
    def _local_rot(self) -> _ArrayView[float]:
        return self._native.local_rot

    @property
    def _local_sx(self) -> _ArrayView[float]:
        return self._native.local_sx

    @property
    def _local_sy(self) -> _ArrayView[float]:
        return self._native.local_sy

    @property
    def _world_x(self) -> _ArrayView[float]:
        return self._native.world_x

    @property
    def _world_y(self) -> _ArrayView[float]:
        return self._native.world_y

    @property
    def _world_rot(self) -> _ArrayView[float]:
        return self._native.world_rot

    @property
    def _world_sx(self) -> _ArrayView[float]:
        return self._native.world_sx

    @property
    def _world_sy(self) -> _ArrayView[float]:
        return self._native.world_sy

    @property
    def _prev_world_x(self) -> _ArrayView[float]:
        return self._native.prev_world_x

    @property
    def _prev_world_y(self) -> _ArrayView[float]:
        return self._native.prev_world_y

    @property
    def _prev_world_rot(self) -> _ArrayView[float]:
        return self._native.prev_world_rot

    @property
    def _prev_world_sx(self) -> _ArrayView[float]:
        return self._native.prev_world_sx

    @property
    def _prev_world_sy(self) -> _ArrayView[float]:
        return self._native.prev_world_sy
