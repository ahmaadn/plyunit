"""``ShapeCast2D`` — Godot-style swept shape-casting ``NodeUnit`` (backend-agnostic).

Attach as many ``ShapeCast2D`` child nodes as needed to any parent ``NodeUnit``;
each carries its own local transform offset and rotation.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any, cast

from plyunit.core.units.node_unit import NodeUnit
from plyunit.services.physics._types import (
    BoxShape,
    CircleShape,
    CollisionFilter,
    ShapeCastHit,
)

if TYPE_CHECKING:
    from plyunit.backends.ports.physics import IPhysics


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

        self._physics_service: IPhysics | None = None
        self._hits: list[ShapeCastHit] = []
        self._last_start: tuple[float, float] = (0.0, 0.0)
        self._last_end: tuple[float, float] = (0.0, 0.0)

    def on_ready(self) -> None:
        self._physics_service = cast("IPhysics", self.one("@Physics", scope="global"))
        self.force_shapecast_update()

    def update(self, dt: float) -> None:
        _ = dt
        if self.enabled:
            self.force_shapecast_update()
        else:
            self._hits.clear()

    def _world_endpoints(
        self,
    ) -> tuple[tuple[float, float], tuple[float, float], float]:
        if self.transform.dirty:
            parent_world = self.parent.transform.world if self.parent else None
            self.transform.recalc_world(parent_world)
        wx, wy = self.transform.world.position
        wrot = self.transform.world.rotation
        rot = math.radians(wrot)
        cos_r, sin_r = math.cos(rot), math.sin(rot)
        tx, ty = self.target_position
        ox, oy = self.shape.offset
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
            self._physics_service = cast("IPhysics", svc)

        start, end, wrot = self._world_endpoints()
        self._last_start = start
        self._last_end = end

        exclude_handle = None
        if self.exclude_parent and self.parent is not None:
            for comp in self.parent.components.values():
                h = getattr(comp, "_physics_handle", None)
                if h is not None:
                    exclude_handle = h
                    break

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
