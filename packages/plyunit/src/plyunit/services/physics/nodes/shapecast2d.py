"""``ShapeCast2D`` — Godot-style swept shape-casting ``NodeUnit`` (backend-agnostic).

Attach as many ``ShapeCast2D`` child nodes as needed to any parent ``NodeUnit``;
each carries its own local transform offset and rotation.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

from plyunit.core.units.node_unit import NodeUnit
from plyunit.services.physics._types import (
    BoxShape,
    CircleShape,
    CollisionFilter,
    ShapeCastHit,
)

if TYPE_CHECKING:
    from plyunit.services.physics.service import Physics


class ShapeCast2D(NodeUnit):
    """Sweeps a ``CircleShape`` or ``BoxShape`` toward ``target_position``."""

    def __init__(
        self,
        *,
        shape: CircleShape | BoxShape,
        target_position: tuple[float, float],
        name: str = "ShapeCast2D",
        filter: CollisionFilter | None = None,
        collide_with_bodies: bool = True,
        collide_with_areas: bool = False,
        exclude_parent: bool = True,
        max_results: int = 8,
        enabled: bool = True,
    ) -> None:
        super().__init__(name=name)
        self.shape = shape
        self.target_position = (float(target_position[0]), float(target_position[1]))
        self.filter = filter if filter is not None else CollisionFilter()
        self.collide_with_bodies = collide_with_bodies
        self.collide_with_areas = collide_with_areas
        self.exclude_parent = exclude_parent
        self.max_results = max(1, int(max_results))
        self.enabled = enabled

        self._physics_service: Physics | None = None
        self._hits: list[ShapeCastHit] = []
        self._last_start: tuple[float, float] = (0.0, 0.0)
        self._last_end: tuple[float, float] = (0.0, 0.0)

    def on_ready(self) -> None:
        self._physics_service = self.one("@Physics", scope="global")
        self.force_shapecast_update()

    def update(self, dt: float) -> None:
        _ = dt
        if self.enabled:
            self.force_shapecast_update()
        else:
            self._hits.clear()

    def _read_world_pose(
        self,
    ) -> tuple[tuple[float, float], float, tuple[float, float]]:
        chain: list[Any] = []
        node: Any = self
        while node is not None:
            chain.append(node)
            node = getattr(node, "parent", None)
        wx, wy, wrot, wsx, wsy = 0.0, 0.0, 0.0, 1.0, 1.0
        for item in reversed(chain):
            local = item.transform.local
            lx, ly = local.position
            sx = lx * wsx
            sy = ly * wsy
            rad = math.radians(wrot)
            cos_r, sin_r = math.cos(rad), math.sin(rad)
            wx += sx * cos_r - sy * sin_r
            wy += sx * sin_r + sy * cos_r
            wrot += local.rotation
            wsx *= local.scale[0]
            wsy *= local.scale[1]
        return ((wx, wy), wrot, (wsx, wsy))

    def _world_endpoints(
        self,
    ) -> tuple[tuple[float, float], tuple[float, float], float]:
        (wx, wy), wrot, (wsx, wsy) = self._read_world_pose()
        rot = math.radians(wrot)
        cos_r, sin_r = math.cos(rot), math.sin(rot)
        tx = self.target_position[0] * wsx
        ty = self.target_position[1] * wsy
        ox = self.shape.offset[0] * wsx
        oy = self.shape.offset[1] * wsy
        sx = wx + ox * cos_r - oy * sin_r
        sy = wy + ox * sin_r + oy * cos_r
        ex = sx + tx * cos_r - ty * sin_r
        ey = sy + tx * sin_r + ty * cos_r
        return ((sx, sy), (ex, ey), wrot)

    def _is_parent_collider(self, collider: Any) -> bool:
        if not self.exclude_parent or self.parent is None:
            return False
        return getattr(collider, "unit", None) is self.parent

    def force_shapecast_update(self) -> None:
        """Immediately execute the shape cast and refresh results."""
        self._hits.clear()
        if not self.enabled:
            return
        if self._physics_service is None:
            svc = self.one_or_none("@Physics", scope="global")
            if svc is None:
                return
            self._physics_service = svc

        start, end, wrot = self._world_endpoints()
        self._last_start = start
        self._last_end = end

        exclude_handle = None
        if self.exclude_parent and self.parent is not None:
            parent_handles = [
                h
                for comp in self.parent.components.values()
                if (h := getattr(comp, "_physics_handle", None)) is not None
            ]
            # Fast-path single handle exclusion in Rust; multi-component parents are
            # filtered cleanly below via _is_parent_collider().
            if len(parent_handles) == 1:
                exclude_handle = parent_handles[0]

        raw_hits = self._physics_service.shape_cast(
            self.shape,
            start,
            end,
            rotation=wrot,
            filter=self.filter,
            exclude=exclude_handle,
        )
        for hit in raw_hits:
            if self._is_parent_collider(hit.collider):
                continue
            is_area = hasattr(hit.collider, "monitoring") and hasattr(
                hit.collider, "on_body_entered"
            )
            if is_area and not self.collide_with_areas:
                continue
            if not is_area and not self.collide_with_bodies:
                continue
            self._hits.append(hit)
            if len(self._hits) >= self.max_results:
                break

    def is_colliding(self) -> bool:
        return len(self._hits) > 0

    def get_collision_count(self) -> int:
        return len(self._hits)

    def get_collider(self, index: int = 0) -> Any:
        if 0 <= index < len(self._hits):
            return self._hits[index].collider
        return None

    def get_collision_point(self, index: int = 0) -> tuple[float, float] | None:
        if 0 <= index < len(self._hits):
            return self._hits[index].point
        return None

    def get_collision_normal(self, index: int = 0) -> tuple[float, float] | None:
        if 0 <= index < len(self._hits):
            return self._hits[index].normal
        return None

    def get_collision_fraction(self, index: int = 0) -> float | None:
        if 0 <= index < len(self._hits):
            return self._hits[index].fraction
        return None
