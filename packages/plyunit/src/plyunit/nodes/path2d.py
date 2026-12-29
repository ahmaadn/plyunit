"""``Path2D``: scene-tree node wrapping a :class:`Curve2D` in local space."""

from __future__ import annotations

import math

from plyunit.components.transform import Transform2D
from plyunit.core.types import Vec2Type
from plyunit.core.units.node_unit import NodeUnit
from plyunit.utils.math.curve2d import Curve2D

__all__ = ("Path2D",)


class Path2D(NodeUnit):
    """Non-rendering node providing world-space queries over a :class:`Curve2D`."""

    def __init__(
        self,
        name: str | None = None,
        *,
        curve: Curve2D | None = None,
        tags: set[str] | None = None,
    ) -> None:
        super().__init__(name=name, tags=tags)
        self.curve: Curve2D = curve if curve is not None else Curve2D()

    def _world_transform(self):
        if self._scene_tree is None and self.transform.dirty:
            self.transform.recalc_world(Transform2D())
        return self.transform.world

    def _local_to_world(self, local_x: float, local_y: float) -> Vec2Type:
        tf = self._world_transform()
        sx, sy = tf.scale
        px, py = tf.position
        lx = local_x * sx
        ly = local_y * sy
        if tf.rotation != 0.0:
            rad = math.radians(tf.rotation)
            cos_r = math.cos(rad)
            sin_r = math.sin(rad)
            return (lx * cos_r - ly * sin_r + px, lx * sin_r + ly * cos_r + py)
        return (lx + px, ly + py)

    def _world_to_local(self, world_x: float, world_y: float) -> Vec2Type:
        tf = self._world_transform()
        sx, sy = tf.scale
        if sx == 0.0 or sy == 0.0:
            raise ValueError("Path2D scale cannot be zero for world-to-local query")
        dx = world_x - tf.position[0]
        dy = world_y - tf.position[1]
        if tf.rotation != 0.0:
            rad = math.radians(tf.rotation)
            cos_r = math.cos(rad)
            sin_r = math.sin(rad)
            ux = dx * cos_r + dy * sin_r
            uy = -dx * sin_r + dy * cos_r
        else:
            ux, uy = dx, dy
        return (ux / sx, uy / sy)

    def sample_world_position(self, distance: float, *, cubic: bool = True) -> Vec2Type:
        """Sample a point at arc-length ``distance`` transformed into world space."""
        lx, ly = self.curve.sample_distance(distance, cubic=cubic)
        return self._local_to_world(lx, ly)

    def sample_world_tangent(self, distance: float) -> Vec2Type:
        """Sample the unit tangent at arc-length ``distance`` in world space."""
        tf = self._world_transform()
        tx, ty = self.curve.sample_tangent(distance)
        sx, sy = tf.scale
        vx = tx * sx
        vy = ty * sy
        if tf.rotation != 0.0:
            rad = math.radians(tf.rotation)
            cos_r = math.cos(rad)
            sin_r = math.sin(rad)
            rx = vx * cos_r - vy * sin_r
            ry = vx * sin_r + vy * cos_r
        else:
            rx, ry = vx, vy
        mag = math.hypot(rx, ry)
        if mag <= 1e-9:
            return (1.0, 0.0)
        return (rx / mag, ry / mag)

    def closest_world_distance(self, world_point: Vec2Type) -> float:
        """Return curve arc-length distance closest to ``world_point``."""
        lx, ly = self._world_to_local(float(world_point[0]), float(world_point[1]))
        return self.curve.closest_distance((lx, ly))

    def closest_world_point(self, world_point: Vec2Type) -> Vec2Type:
        """Return closest point on the curve in world coordinates."""
        dist = self.closest_world_distance(world_point)
        return self.sample_world_position(dist, cubic=False)
