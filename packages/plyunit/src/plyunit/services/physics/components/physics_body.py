"""PhysicsBody — backend-agnostic dynamic/kinematic physics body component."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from plyunit.events.signal import Signal
from plyunit.services.physics._types import (
    BodyType,
    BoxShape,
    CircleShape,
    CollisionFilter,
    KinematicCollision,
    PhysicsHandle,
    PhysicsShape,
)
from plyunit.services.physics.exceptions import PhysicsValidationError

from ._node_component import _PhysicsNodeComponent

if TYPE_CHECKING:
    from plyunit.services.physics.service import Physics


class PhysicsBody(_PhysicsNodeComponent):
    """Physics body with collision response.

    Automatically registers with ``@Physics`` when attached to the scene tree
    and unregisters when destroyed.
    """

    def __init__(
        self,
        body_type: BodyType = BodyType.DYNAMIC,
        mass: float = 1.0,
        name: str | None = None,
        is_one_way: bool = False,
    ) -> None:
        """Initialize a body with its type, mass, default filter, and signals."""
        super().__init__(name=name)

        mass_f = float(mass)
        if (
            not math.isfinite(mass_f)
            or (body_type == BodyType.DYNAMIC and mass_f <= 0.0)
            or mass_f < 0.0
        ):
            raise PhysicsValidationError(f"PhysicsBody mass is invalid: {mass!r}")

        self.body_type = body_type
        self.mass = mass_f

        self.shapes: list[PhysicsShape] = []
        self.filter = CollisionFilter()

        self.gravity_scale: float = 1.0
        self.linear_damping: float = 0.0
        self.angular_damping: float = 0.0
        self.fixed_rotation: bool = False
        self.is_one_way: bool = bool(is_one_way)

        # --- Signals ---
        self.on_collision_enter = Signal("on_collision_enter")
        self.on_collision_exit = Signal("on_collision_exit")

        # Internal backend references — managed by the active Physics service
        self._physics_service: Physics | None = None
        self._physics_handle: PhysicsHandle | None = None
        self._registered = False

        # Kinematic slide state (updated by move_and_slide)
        self._on_floor = False
        self._on_wall = False
        self._on_ceiling = False
        self._last_slide_collision: KinematicCollision | None = None

    @property
    def name(self) -> str:
        """Return the component name."""
        return self._name

    def _sync_shapes(self, service: Physics) -> None:
        service.sync_body_shapes(self)

    def _register_with_physics(self, service: Physics) -> None:
        service.register_body(self)

    def _unregister_from_physics(self, service: Physics) -> None:
        service.unregister_body(self)

    def add_shape(self, shape: PhysicsShape) -> PhysicsShape:
        """Add a collision shape to the body and sync immediately if registered."""
        self.shapes.append(shape)
        if self._registered and self._physics_service is not None:
            self._physics_service.sync_body_shapes(self)
        return shape

    def apply_force(self, fx: float, fy: float) -> None:
        """Apply a continuous force to the body's center."""
        if self._physics_service is not None and self._physics_handle is not None:
            self._physics_service.apply_force(self._physics_handle, fx, fy)

    def apply_force_at_point(self, fx: float, fy: float, px: float, py: float) -> None:
        """Apply a force at a specific world point."""
        if self._physics_service is not None and self._physics_handle is not None:
            self._physics_service.apply_force_at_point(
                self._physics_handle, fx, fy, px, py
            )

    def apply_impulse(self, ix: float, iy: float) -> None:
        """Apply an impulse (instant push) to the body's center."""
        if self._physics_service is not None and self._physics_handle is not None:
            self._physics_service.apply_impulse(self._physics_handle, ix, iy)

    def apply_impulse_at_point(
        self, ix: float, iy: float, px: float, py: float
    ) -> None:
        """Apply an impulse at a specific world point."""
        if self._physics_service is not None and self._physics_handle is not None:
            self._physics_service.apply_impulse_at_point(
                self._physics_handle, ix, iy, px, py
            )

    @property
    def velocity(self) -> tuple[float, float]:
        """The current linear velocity."""
        if self._physics_service is not None and self._physics_handle is not None:
            return self._physics_service.get_velocity(self._physics_handle)
        return (0.0, 0.0)

    @velocity.setter
    def velocity(self, value: tuple[float, float]) -> None:
        if self._physics_service is not None and self._physics_handle is not None:
            self._physics_service.set_velocity(self._physics_handle, value)

    @property
    def angular_velocity(self) -> float:
        """The current angular velocity (degrees/second)."""
        if self._physics_service is not None and self._physics_handle is not None:
            return self._physics_service.get_angular_velocity(self._physics_handle)
        return 0.0

    @angular_velocity.setter
    def angular_velocity(self, value: float) -> None:
        if self._physics_service is not None and self._physics_handle is not None:
            self._physics_service.set_angular_velocity(self._physics_handle, value)

    @property
    def is_sleeping(self) -> bool:
        """Check whether the body is currently sleeping."""
        if self._physics_service is not None and self._physics_handle is not None:
            return self._physics_service.is_body_sleeping(self._physics_handle)
        return False

    def wake(self) -> None:
        """Wake the body from sleep."""
        if self._physics_service is not None and self._physics_handle is not None:
            self._physics_service.wake_body(self._physics_handle)

    def sleep(self) -> None:
        """Force the body to sleep."""
        if self._physics_service is not None and self._physics_handle is not None:
            self._physics_service.sleep_body(self._physics_handle)

    # ------------------------------------------------------------------
    # Kinematic movement helpers (Godot-style move_and_collide / slide)
    # ------------------------------------------------------------------

    def _primary_cast_shape(self) -> CircleShape | BoxShape:
        for shape in self.shapes:
            if not shape.is_sensor and isinstance(shape, (CircleShape, BoxShape)):
                return shape
        raise RuntimeError(
            "move_and_collide/move_and_slide requires at least one non-sensor "
            "CircleShape or BoxShape on PhysicsBody"
        )

    def _apply_world_delta(self, dx: float, dy: float) -> None:
        if self.unit is None:
            return
        parent_world = self.parent.transform.world if self.parent else None
        wx, wy = self.transform.world.position
        target_wx = wx + dx
        target_wy = wy + dy
        if parent_world is None:
            lx, ly = target_wx, target_wy
        else:
            rx = target_wx - parent_world.position[0]
            ry = target_wy - parent_world.position[1]
            parent_rad = math.radians(-parent_world.rotation)
            cos_r = math.cos(parent_rad)
            sin_r = math.sin(parent_rad)
            sx = parent_world.scale[0] if parent_world.scale[0] != 0.0 else 1e-6
            sy = parent_world.scale[1] if parent_world.scale[1] != 0.0 else 1e-6
            lx = (rx * cos_r - ry * sin_r) / sx
            ly = (rx * sin_r + ry * cos_r) / sy
        self.transform.set_position(lx, ly)
        self.transform.recalc_world(parent_world)
        if self._physics_service is not None and self._physics_handle is not None:
            new_wx, new_wy = self.transform.world.position
            self._physics_service.set_body_state(
                self._physics_handle,
                position=(new_wx, new_wy),
            )

    def move_and_collide(
        self,
        dx: float,
        dy: float,
        *,
        test_only: bool = False,
        safe_margin: float = 0.08,
    ) -> KinematicCollision | None:
        """Move the body by ``(dx, dy)`` stopping at the first solid collision."""
        if self._physics_service is None or self.unit is None:
            return None
        shape = self._primary_cast_shape()
        wx, wy = self.transform.world.position
        wrot = self.transform.world.rotation
        ox, oy = shape.offset
        rad = math.radians(wrot)
        cos_r, sin_r = math.cos(rad), math.sin(rad)
        start = (wx + ox * cos_r - oy * sin_r, wy + ox * sin_r + oy * cos_r)
        end = (start[0] + dx, start[1] + dy)

        hits = self._physics_service.shape_cast(
            shape,
            start,
            end,
            rotation=wrot,
            filter=shape.filter if shape.filter is not None else self.filter,
            exclude=self._physics_handle,
            stop_at_penetration=False,
            exclude_sensors=True,
        )
        # Ignore sensors and separating/tangential contacts (no parallel stalls).
        dist = math.hypot(dx, dy)
        dir_x = (dx / dist) if dist > 1e-9 else 0.0
        dir_y = (dy / dist) if dist > 1e-9 else 0.0
        solid_hit = None
        for hit in hits:
            if getattr(hit.collider, "monitoring", None) is not None:
                continue
            nx, ny = hit.normal
            if dir_x * nx + dir_y * ny >= -1e-5:
                continue
            solid_hit = hit
            break

        if solid_hit is None:
            if not test_only:
                self._apply_world_delta(dx, dy)
            return None

        margin_frac = (safe_margin / dist) if dist > 1e-6 else 0.0
        travel_frac = max(0.0, solid_hit.fraction - margin_frac)
        tx = dx * travel_frac
        ty = dy * travel_frac
        rx = dx - tx
        ry = dy - ty
        if not test_only and (abs(tx) > 1e-6 or abs(ty) > 1e-6):
            self._apply_world_delta(tx, ty)

        return KinematicCollision(
            collider=solid_hit.collider,
            position=solid_hit.point,
            normal=solid_hit.normal,
            travel=(tx, ty),
            remainder=(rx, ry),
        )

    def move_and_slide(
        self,
        velocity: tuple[float, float],
        dt: float,
        *,
        up_direction: tuple[float, float] = (0.0, -1.0),
        floor_max_angle_deg: float = 45.0,
        max_slides: int = 4,
        safe_margin: float = 0.08,
    ) -> tuple[float, float]:
        """Move with ``velocity * dt``, sliding along collided surfaces.

        Updates :meth:`is_on_floor`, :meth:`is_on_wall`, :meth:`is_on_ceiling`,
        and :meth:`get_last_slide_collision`. Returns the post-slide velocity.
        """
        self._on_floor = False
        self._on_wall = False
        self._on_ceiling = False
        self._last_slide_collision = None

        vx, vy = float(velocity[0]), float(velocity[1])
        if dt <= 0.0 or (abs(vx) < 1e-9 and abs(vy) < 1e-9):
            return (vx, vy)

        ux, uy = up_direction
        ulen = math.hypot(ux, uy)
        has_up = ulen > 1e-6
        if has_up:
            ux /= ulen
            uy /= ulen
        clamped_angle = max(0.0, min(90.0, float(floor_max_angle_deg)))
        floor_cos = math.cos(math.radians(clamped_angle))

        rem_x = vx * dt
        rem_y = vy * dt

        for _ in range(max(1, max_slides)):
            if abs(rem_x) < 1e-6 and abs(rem_y) < 1e-6:
                break
            col = self.move_and_collide(rem_x, rem_y, safe_margin=safe_margin)
            if col is None:
                break
            self._last_slide_collision = col
            nx, ny = col.normal
            nlen = math.hypot(nx, ny)
            if nlen > 1e-6:
                nx /= nlen
                ny /= nlen
                if has_up:
                    dot_up = nx * ux + ny * uy
                    if dot_up >= floor_cos:
                        self._on_floor = True
                    elif dot_up <= -floor_cos:
                        self._on_ceiling = True
                    else:
                        self._on_wall = True
                else:
                    self._on_wall = True

                # Project remaining motion and velocity onto surface tangent
                dot_rem = col.remainder[0] * nx + col.remainder[1] * ny
                if dot_rem < 0.0:
                    rem_x = col.remainder[0] - dot_rem * nx
                    rem_y = col.remainder[1] - dot_rem * ny
                else:
                    rem_x, rem_y = col.remainder

                dot_v = vx * nx + vy * ny
                if dot_v < 0.0:
                    vx -= dot_v * nx
                    vy -= dot_v * ny
            else:
                break

        return (vx, vy)

    def is_on_floor(self) -> bool:
        """Return ``True`` if the last ``move_and_slide`` hit a floor."""
        return self._on_floor

    def is_on_wall(self) -> bool:
        """Return ``True`` if the last ``move_and_slide`` hit a wall."""
        return self._on_wall

    def is_on_ceiling(self) -> bool:
        """Return ``True`` if the last ``move_and_slide`` hit a ceiling."""
        return self._on_ceiling

    def get_last_slide_collision(self) -> KinematicCollision | None:
        """Return the last collision encountered during ``move_and_slide``."""
        return self._last_slide_collision
