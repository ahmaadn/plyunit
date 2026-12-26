"""``RayCast2D`` — Godot-style ray-casting ``NodeUnit`` (backend-agnostic).

Because ``RayCast2D`` is a ``NodeUnit`` subclass, you can attach as many
independent raycasts as needed to any parent node (each with its own local
transform offset and rotation).
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

from plyunit.core.units.node_unit import NodeUnit
from plyunit.services.physics._types import CollisionFilter

if TYPE_CHECKING:
    from plyunit.services.physics.service import Physics


class RayCast2D(NodeUnit):
    """Casts a ray from this node's world position toward ``target_position``."""

    def __init__(
        self,
        *,
        target_position: tuple[float, float],
        name: str = "RayCast2D",
        filter: CollisionFilter | None = None,
        radius: float = 0.0,
        collide_with_bodies: bool = True,
        collide_with_areas: bool = False,
        exclude_parent: bool = True,
        enabled: bool = True,
    ) -> None:
        super().__init__(name=name)
        self.target_position = (float(target_position[0]), float(target_position[1]))
        self.filter = filter if filter is not None else CollisionFilter()
        self.radius = max(0.0, float(radius))
        self.collide_with_bodies = collide_with_bodies
        self.collide_with_areas = collide_with_areas
        self.exclude_parent = exclude_parent
        self.enabled = enabled

        self._physics_service: Physics | None = None
        self._colliding = False
        self._collider: Any = None
        self._collision_point: tuple[float, float] | None = None
        self._collision_normal: tuple[float, float] | None = None
        self._collision_fraction: float | None = None
        self._last_start: tuple[float, float] = (0.0, 0.0)
        self._last_end: tuple[float, float] = (0.0, 0.0)

    def on_ready(self) -> None:
        self._physics_service = self.one("@Physics", scope="global")
        self.force_raycast_update()

    def update(self, dt: float) -> None:
        _ = dt
        if self.enabled:
            self.force_raycast_update()
        else:
            self._clear_hit()

    def _clear_hit(self) -> None:
        self._colliding = False
        self._collider = None
        self._collision_point = None
        self._collision_normal = None
        self._collision_fraction = None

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

    def _world_endpoints(self) -> tuple[tuple[float, float], tuple[float, float]]:
        (wx, wy), wrot, (wsx, wsy) = self._read_world_pose()
        rot = math.radians(wrot)
        cos_r, sin_r = math.cos(rot), math.sin(rot)
        tx = self.target_position[0] * wsx
        ty = self.target_position[1] * wsy
        end_x = wx + tx * cos_r - ty * sin_r
        end_y = wy + tx * sin_r + ty * cos_r
        return ((wx, wy), (end_x, end_y))

    def _is_parent_collider(self, collider: Any) -> bool:
        if not self.exclude_parent or self.parent is None:
            return False
        return getattr(collider, "unit", None) is self.parent

    def force_raycast_update(self) -> None:
        """Immediately execute the raycast and refresh hit state."""
        self._clear_hit()
        if not self.enabled:
            return
        if self._physics_service is None:
            svc = self.one_or_none("@Physics", scope="global")
            if svc is None:
                return
            self._physics_service = svc

        start, end = self._world_endpoints()
        self._last_start = start
        self._last_end = end

        hits = self._physics_service.ray_cast_detailed(
            start,
            end,
            radius=self.radius,
            filter=self.filter,
        )
        for obj, alpha, hit_pt, normal in hits:
            if self._is_parent_collider(obj):
                continue
            is_area = hasattr(obj, "monitoring") and hasattr(obj, "on_body_entered")
            if is_area and not self.collide_with_areas:
                continue
            if not is_area and not self.collide_with_bodies:
                continue
            self._colliding = True
            self._collider = obj
            self._collision_fraction = float(alpha)
            self._collision_point = (float(hit_pt[0]), float(hit_pt[1]))
            self._collision_normal = (float(normal[0]), float(normal[1]))
            return

    def is_colliding(self) -> bool:
        """Return ``True`` if the ray currently intersects a collider."""
        return self._colliding

    def get_collider(self) -> Any:
        """Return the first collided object, or ``None``."""
        return self._collider

    def get_collision_point(self) -> tuple[float, float] | None:
        """Return the world-space intersection point, or ``None``."""
        return self._collision_point

    def get_collision_normal(self) -> tuple[float, float] | None:
        """Return the surface normal at the hit point, or ``None``."""
        return self._collision_normal

    def get_collision_fraction(self) -> float | None:
        """Return the normalized hit distance in ``[0.0, 1.0]``, or ``None``."""
        return self._collision_fraction
