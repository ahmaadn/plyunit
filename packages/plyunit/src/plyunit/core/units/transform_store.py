"""TransformStore: per-scene native Rust SoA storage for hierarchical 2D transforms."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit.native import (
    NativeArrayView,
    NativeBuffer,
    NativeTransformStore,
    load_transform,
)

if TYPE_CHECKING:
    from plyunit.core.units.node_unit import NodeUnit

_NONE = -1
"""Sentinel index meaning "no node" in the SoA link arrays."""

_INITIAL_CAPACITY = 64
"""Default initial slot capacity of a TransformStore."""


class TransformStore:
    """Per-SceneUnit Rust SoA for local/world/previous_world transforms and links.

    Topo invariant: parent index < child index. Sync scans linearly by index.
    Live slots are dense in ``[0, _count)`` via swap-with-last unbind.
    """

    __slots__ = ("_native",)

    def __init__(self, capacity: int = _INITIAL_CAPACITY) -> None:
        """Initialize an empty native store with the given initial capacity.

        Args:
            capacity: Initial capacity (minimum 1).
        """
        ext = load_transform()
        self._native: NativeTransformStore = ext.NativeTransformStore(max(1, capacity))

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

    def snapshot_previous_world(self) -> None:
        """Align previous_world with world for every live slot before a fixed step."""
        reset = self._native.reset_interpolation
        for i in range(self._native.count):
            reset(i)

    def sync(self) -> NativeBuffer:
        """Linear dirty scan by index (``parent < child``) in native Rust SoA.

        Returns:
            NativeBuffer: ``i32`` buffer of indices whose world transforms were
            recomputed (zero Python list allocation).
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
    def _parent(self) -> NativeArrayView[int]:
        return self._native.parent

    @property
    def _first_child(self) -> NativeArrayView[int]:
        return self._native.first_child

    @property
    def _next_sibling(self) -> NativeArrayView[int]:
        return self._native.next_sibling

    @property
    def _dirty(self) -> NativeArrayView[bool]:
        return self._native.dirty

    @property
    def _fresh(self) -> NativeArrayView[bool]:
        return self._native.fresh

    @property
    def _local_x(self) -> NativeArrayView[float]:
        return self._native.local_x

    @property
    def _local_y(self) -> NativeArrayView[float]:
        return self._native.local_y

    @property
    def _local_rot(self) -> NativeArrayView[float]:
        return self._native.local_rot

    @property
    def _local_sx(self) -> NativeArrayView[float]:
        return self._native.local_sx

    @property
    def _local_sy(self) -> NativeArrayView[float]:
        return self._native.local_sy

    @property
    def _world_x(self) -> NativeArrayView[float]:
        return self._native.world_x

    @property
    def _world_y(self) -> NativeArrayView[float]:
        return self._native.world_y

    @property
    def _world_rot(self) -> NativeArrayView[float]:
        return self._native.world_rot

    @property
    def _world_sx(self) -> NativeArrayView[float]:
        return self._native.world_sx

    @property
    def _world_sy(self) -> NativeArrayView[float]:
        return self._native.world_sy

    @property
    def _prev_world_x(self) -> NativeArrayView[float]:
        return self._native.prev_world_x

    @property
    def _prev_world_y(self) -> NativeArrayView[float]:
        return self._native.prev_world_y

    @property
    def _prev_world_rot(self) -> NativeArrayView[float]:
        return self._native.prev_world_rot

    @property
    def _prev_world_sx(self) -> NativeArrayView[float]:
        return self._native.prev_world_sx

    @property
    def _prev_world_sy(self) -> NativeArrayView[float]:
        return self._native.prev_world_sy
