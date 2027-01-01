"""``Physics`` service — Rust + Rapier (``rapier2d``) physics simulation."""

from __future__ import annotations

import logging
import math
import time
from collections.abc import Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from plyunit.core.units.service_unit import ServiceUnit
from plyunit.native import load_physics
from plyunit.services.physics._types import (
    AABB,
    BodyType,
    BoxShape,
    CircleShape,
    CollisionFilter,
    CollisionInfo,
    JointHandle,
    PhysicsBodyCreateInfo,
    PhysicsHandle,
    PhysicsShape,
    PhysicsStepProfile,
    PolygonShape,
    SegmentShape,
    ShapeCastHit,
    StaticBody,
)
from plyunit.services.physics.components.physics_area import PhysicsArea
from plyunit.services.physics.components.physics_body import PhysicsBody
from plyunit.services.physics.exceptions import PhysicsValidationError

if TYPE_CHECKING:
    from plyunit.core.app import App
    from plyunit.native import NativePhysicsWorld
    from plyunit.services.physics.components._node_component import (
        _PhysicsNodeComponent,
    )

logger = logging.getLogger(__name__)

_SHAPE_CIRCLE = 0
_SHAPE_BOX = 1
_SHAPE_SEGMENT = 2
_SHAPE_POLYGON = 3

_BODY_DYNAMIC = 0
_BODY_KINEMATIC = 1
_BODY_STATIC = 2
_BODY_AREA = 3


def _req_finite(value: float, name: str) -> float:
    f = float(value)
    if not math.isfinite(f):
        raise PhysicsValidationError(f"{name} must be finite, got {value}")
    return f


def _req_pos_finite(value: float, name: str) -> float:
    f = _req_finite(value, name)
    if f <= 0.0:
        raise PhysicsValidationError(f"{name} must be > 0, got {value}")
    return f


def _req_non_neg_finite(value: float, name: str) -> float:
    f = _req_finite(value, name)
    if f < 0.0:
        raise PhysicsValidationError(f"{name} must be >= 0, got {value}")
    return f


def _req_damping(value: float, name: str) -> float:
    f = _req_finite(value, name)
    if not (0.0 <= f <= 1.0):
        raise PhysicsValidationError(f"{name} must be in [0, 1], got {value}")
    return f


def _req_group_u16(group: int) -> int:
    g = int(group)
    if not (0 <= g <= 65535):
        raise PhysicsValidationError(
            f"CollisionFilter group must be in [0, 65535], got {group}"
        )
    return g


def _encode_shape(
    shape: PhysicsShape,
    default_filter: CollisionFilter,
    *,
    is_one_way: bool = False,
    force_sensor: bool = False,
) -> tuple[Any, ...]:
    filt = shape.filter if shape.filter is not None else default_filter
    ox = _req_finite(shape.offset[0], "shape offset[0]")
    oy = _req_finite(shape.offset[1], "shape offset[1]")
    is_sensor = force_sensor or shape.is_sensor
    friction = _req_non_neg_finite(shape.friction, "shape friction")
    elasticity = _req_non_neg_finite(shape.elasticity, "shape elasticity")
    layer = int(filt.layer) & 0xFFFFFFFF
    mask = int(filt.mask) & 0xFFFFFFFF
    group = _req_group_u16(filt.group)
    f_combine = int(shape.friction_combine)
    e_combine = int(shape.elasticity_combine)

    if isinstance(shape, CircleShape):
        r = _req_pos_finite(shape.radius, "CircleShape radius")
        return (
            _SHAPE_CIRCLE,
            (ox, oy),
            (r, 0.0, 0.0, 0.0, 0.0),
            None,
            is_sensor,
            friction,
            elasticity,
            (layer, mask, group),
            is_one_way,
            f_combine,
            e_combine,
        )
    if isinstance(shape, BoxShape):
        w = _req_pos_finite(shape.width, "BoxShape width")
        h = _req_pos_finite(shape.height, "BoxShape height")
        r = _req_non_neg_finite(shape.radius, "BoxShape radius")
        max_r = min(w, h) * 0.5
        if r > max_r + 1e-6:
            raise PhysicsValidationError(
                f"BoxShape radius ({r}) must be <= min(width, height) / 2 ({max_r})"
            )
        return (
            _SHAPE_BOX,
            (ox, oy),
            (w, h, r, 0.0, 0.0),
            None,
            is_sensor,
            friction,
            elasticity,
            (layer, mask, group),
            is_one_way,
            f_combine,
            e_combine,
        )
    if isinstance(shape, SegmentShape):
        ax = _req_finite(shape.a[0], "SegmentShape a[0]")
        ay = _req_finite(shape.a[1], "SegmentShape a[1]")
        bx = _req_finite(shape.b[0], "SegmentShape b[0]")
        by = _req_finite(shape.b[1], "SegmentShape b[1]")
        r = _req_non_neg_finite(shape.radius, "SegmentShape radius")
        if math.hypot(bx - ax, by - ay) <= 1e-6:
            raise PhysicsValidationError(
                "SegmentShape endpoints must not be identical (zero length)"
            )
        return (
            _SHAPE_SEGMENT,
            (ox, oy),
            (ax, ay, bx, by, r),
            None,
            is_sensor,
            friction,
            elasticity,
            (layer, mask, group),
            is_one_way,
            f_combine,
            e_combine,
        )
    if isinstance(shape, PolygonShape):
        if len(shape.vertices) < 3:
            raise PhysicsValidationError("PolygonShape needs at least 3 vertices")
        verts = [
            (
                _req_finite(vx, "PolygonShape vertex x"),
                _req_finite(vy, "PolygonShape vertex y"),
            )
            for vx, vy in shape.vertices
        ]
        return (
            _SHAPE_POLYGON,
            (ox, oy),
            (0.0, 0.0, 0.0, 0.0, 0.0),
            verts,
            is_sensor,
            friction,
            elasticity,
            (layer, mask, group),
            is_one_way,
            f_combine,
            e_combine,
        )
    raise TypeError(f"Unknown shape type: {type(shape)}")


def _rotated_anchor(
    state: tuple[float, float, float], anchor: tuple[float, float]
) -> tuple[float, float]:
    rad = math.radians(state[2])
    c = math.cos(rad)
    s = math.sin(rad)
    return (
        state[0] + anchor[0] * c - anchor[1] * s,
        state[1] + anchor[0] * s + anchor[1] * c,
    )


@dataclass(slots=True)
class RapierBodyRecord:
    """Internal record for a registered dynamic/kinematic body."""

    handle: PhysicsHandle
    world: NativePhysicsWorld
    shape_defs: list[PhysicsShape]
    owner: PhysicsBody | None
    body_type: BodyType
    mass: float
    filter: CollisionFilter
    user_data: Any = None
    fixed_rotation: bool = False
    gravity_scale: float = 1.0
    linear_damping: float = 0.0
    angular_damping: float = 0.0
    is_one_way: bool = False

    @property
    def is_sleeping(self) -> bool:
        return self.world.is_sleeping(int(self.handle))

    @property
    def shape_bounds(self) -> Iterator[AABB]:
        for min_x, min_y, max_x, max_y in self.world.get_shape_bounds(int(self.handle)):
            yield AABB(min_x, min_y, max_x, max_y)

    def state(self) -> tuple[float, float, float]:
        s = self.world.get_body_state(int(self.handle))
        return (0.0, 0.0, 0.0) if s is None else s

    def interpolated(self, alpha: float) -> tuple[float, float, float]:
        s = self.world.get_body_interpolated(int(self.handle), float(alpha))
        return (0.0, 0.0, 0.0) if s is None else s


@dataclass(slots=True)
class RapierAreaRecord:
    """Internal record for a registered sensor area."""

    handle: PhysicsHandle
    world: NativePhysicsWorld
    shape_defs: list[PhysicsShape]
    owner: PhysicsArea | None
    filter: CollisionFilter
    user_data: Any = None

    @property
    def shape_bounds(self) -> Iterator[AABB]:
        for min_x, min_y, max_x, max_y in self.world.get_shape_bounds(int(self.handle)):
            yield AABB(min_x, min_y, max_x, max_y)

    def state(self) -> tuple[float, float, float]:
        s = self.world.get_body_state(int(self.handle))
        return (0.0, 0.0, 0.0) if s is None else s

    def interpolated(self, alpha: float) -> tuple[float, float, float]:
        s = self.world.get_body_interpolated(int(self.handle), float(alpha))
        return (0.0, 0.0, 0.0) if s is None else s


class Physics(ServiceUnit):
    """Global service that manages the physics simulation using Rust + Rapier."""

    def __init__(
        self,
        *,
        gravity: tuple[float, float],
        length_unit: float = 100.0,
        sleep_time_threshold: float = 0.5,
        idle_speed_threshold: float = 10.0,
        iterations: int = 4,
        damping: float = 1.0,
    ) -> None:
        super().__init__(name="Physics", tags={"service", "physics"})

        gx = _req_finite(gravity[0], "gravity[0]")
        gy = _req_finite(gravity[1], "gravity[1]")
        lu = _req_pos_finite(length_unit, "length_unit")
        if isinstance(iterations, bool) or int(iterations) < 1:
            raise PhysicsValidationError(f"iterations must be >= 1, got {iterations!r}")
        damp = _req_damping(damping, "damping")
        sleep_t = _req_non_neg_finite(sleep_time_threshold, "sleep_time_threshold")
        idle_v = _req_non_neg_finite(idle_speed_threshold, "idle_speed_threshold")

        native_mod = load_physics()
        self._world: NativePhysicsWorld = native_mod.NativePhysicsWorld(
            gravity_x=gx,
            gravity_y=gy,
            length_unit=lu,
            iterations=int(iterations),
            damping=damp,
            sleep_time_threshold=sleep_t,
            idle_speed_threshold=idle_v,
        )

        self._bodies: dict[int, PhysicsBody] = {}
        self._areas: dict[int, PhysicsArea] = {}
        self._statics: dict[int, StaticBody] = {}
        self._static_id_to_handle: dict[int, int] = {}
        self._handle_to_entry: dict[
            int, RapierBodyRecord | RapierAreaRecord | StaticBody
        ] = {}

        self._body_records: list[RapierBodyRecord] = []
        self._body_handle_to_index: dict[PhysicsHandle, int] = {}
        self._area_records: list[RapierAreaRecord] = []
        self._area_handle_to_index: dict[PhysicsHandle, int] = {}
        self._next_handle = 1

        self._active_collisions: dict[tuple[int, int], int] = {}
        self._active_overlaps: dict[tuple[int, int], int] = {}
        self._collision_keys_by_handle: dict[int, set[tuple[int, int]]] = {}
        self._overlap_keys_by_handle: dict[int, set[tuple[int, int]]] = {}
        self._area_raw_overlaps: dict[int, set[int]] = {}
        self._paused_handles: set[int] = set()

        self.profile_enabled = False
        self.last_step_profile = PhysicsStepProfile()

        # Persistent Rust TransformStore bindings (store_id -> (py, native, refs))
        self._bound_stores: dict[int, tuple[Any, Any, int]] = {}
        self._handle_to_store_id: dict[int, int] = {}
        self._unbound_dynamics: dict[int, RapierBodyRecord] = {}
        self._unbound_kinematics: dict[int, RapierBodyRecord] = {}
        self._unbound_areas: dict[int, RapierAreaRecord] = {}

    def _new_handle(self) -> PhysicsHandle:
        handle = PhysicsHandle(self._next_handle)
        self._next_handle += 1
        return handle

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def on_attach(self, app: App) -> None:
        app.on_fixed_update.connect(self._on_fixed_update)

    def on_detach(self, app: App) -> None:
        app.on_fixed_update.disconnect(self._on_fixed_update)

    def _on_fixed_update(self, dt: float) -> None:
        self.step(dt)

    # ------------------------------------------------------------------
    # Configuration
    # ------------------------------------------------------------------

    @property
    def gravity(self) -> tuple[float, float]:
        return self._world.gravity

    @gravity.setter
    def gravity(self, value: tuple[float, float]) -> None:
        self.set_gravity(value[0], value[1])

    def set_gravity(self, gx: float, gy: float) -> None:
        self._world.set_gravity(
            _req_finite(gx, "gravity_x"), _req_finite(gy, "gravity_y")
        )

    def set_sleeping(self, enabled: bool, threshold: float) -> None:
        if enabled:
            t = _req_pos_finite(threshold, "sleep_time_threshold")
        else:
            t = _req_non_neg_finite(threshold, "sleep_time_threshold")
        self._world.set_sleeping(bool(enabled), t)

    def set_iterations(self, iterations: int) -> None:
        if isinstance(iterations, bool) or int(iterations) < 1:
            raise PhysicsValidationError(f"iterations must be >= 1, got {iterations!r}")
        self._world.set_iterations(int(iterations))

    def set_damping(self, damping: float) -> None:
        self._world.set_damping(_req_damping(damping, "damping"))

    def configure_space(
        self,
        *,
        iterations: int | None = None,
        damping: float | None = None,
    ) -> None:
        if iterations is not None:
            self.set_iterations(iterations)
        if damping is not None:
            self.set_damping(damping)

    def install_one_way_handler(self) -> None:
        """Idempotent no-op: one-way platforms are auto-active per collider."""
        self._world.set_one_way_enabled(True)

    # ------------------------------------------------------------------
    # Body / Area / Static registration
    # ------------------------------------------------------------------

    def create_body(
        self,
        *,
        position: tuple[float, float] = (0.0, 0.0),
        rotation: float = 0.0,
        body_type: BodyType = BodyType.DYNAMIC,
        shapes: list[PhysicsShape] | None = None,
        mass: float = 1.0,
        filter: CollisionFilter | None = None,
        fixed_rotation: bool = False,
        gravity_scale: float = 1.0,
        linear_damping: float = 0.0,
        angular_damping: float = 0.0,
        is_one_way: bool = False,
        user_data: Any = None,
    ) -> PhysicsHandle:
        record = self._create_body_record(
            position=position,
            rotation=rotation,
            body_type=body_type,
            shapes=shapes or [],
            mass=mass,
            filter=filter,
            fixed_rotation=fixed_rotation,
            gravity_scale=gravity_scale,
            linear_damping=linear_damping,
            angular_damping=angular_damping,
            is_one_way=is_one_way,
            owner=None,
            user_data=user_data,
        )
        return record.handle

    def create_body_batch(
        self, infos: list[PhysicsBodyCreateInfo]
    ) -> list[PhysicsHandle]:
        return [
            self.create_body(
                position=info.position,
                rotation=info.rotation,
                body_type=info.body_type,
                shapes=info.shapes,
                mass=info.mass,
                filter=info.filter,
                fixed_rotation=info.fixed_rotation,
                gravity_scale=info.gravity_scale,
                linear_damping=info.linear_damping,
                angular_damping=info.angular_damping,
                is_one_way=info.is_one_way,
                user_data=info.user_data,
            )
            for info in infos
        ]

    def _create_body_record(
        self,
        *,
        position: tuple[float, float],
        rotation: float,
        body_type: BodyType,
        shapes: list[PhysicsShape],
        mass: float,
        filter: CollisionFilter | None,
        fixed_rotation: bool,
        gravity_scale: float,
        linear_damping: float,
        angular_damping: float,
        is_one_way: bool,
        owner: PhysicsBody | None,
        user_data: Any,
    ) -> RapierBodyRecord:
        if body_type == BodyType.DYNAMIC:
            kind = _BODY_DYNAMIC
            validated_mass = _req_pos_finite(mass, "mass")
        elif body_type == BodyType.KINEMATIC:
            kind = _BODY_KINEMATIC
            validated_mass = _req_non_neg_finite(mass, "mass")
        else:
            raise PhysicsValidationError(
                "create_body only supports DYNAMIC and KINEMATIC bodies"
            )

        px = _req_finite(position[0], "position[0]")
        py = _req_finite(position[1], "position[1]")
        rot = _req_finite(rotation, "rotation")
        gs = _req_finite(gravity_scale, "gravity_scale")
        ld = _req_non_neg_finite(linear_damping, "linear_damping")
        ad = _req_non_neg_finite(angular_damping, "angular_damping")

        body_filter = filter if filter is not None else CollisionFilter()
        _req_group_u16(body_filter.group)
        handle = self._new_handle()
        encoded = [_encode_shape(s, body_filter, is_one_way=is_one_way) for s in shapes]
        try:
            self._world.add_body(
                int(handle),
                kind,
                px,
                py,
                rot,
                validated_mass,
                bool(fixed_rotation),
                gs,
                ld,
                ad,
                encoded,
            )
        except ValueError as exc:
            raise PhysicsValidationError(str(exc)) from exc
        record = RapierBodyRecord(
            handle=handle,
            world=self._world,
            shape_defs=list(shapes),
            owner=owner,
            body_type=body_type,
            mass=validated_mass,
            filter=body_filter,
            user_data=user_data,
            fixed_rotation=fixed_rotation,
            gravity_scale=gs,
            linear_damping=ld,
            angular_damping=ad,
            is_one_way=is_one_way,
        )
        self._body_handle_to_index[handle] = len(self._body_records)
        self._body_records.append(record)
        self._handle_to_entry[int(handle)] = record
        return record

    def _prune_handle_pairs(self, handle_id: int, dead_target: Any = None) -> None:
        col_keys = self._collision_keys_by_handle.pop(handle_id, None)
        if col_keys is not None:
            for key in col_keys:
                self._active_collisions.pop(key, None)
                other = key[1] if key[0] == handle_id else key[0]
                other_set = self._collision_keys_by_handle.get(other)
                if other_set is not None:
                    other_set.discard(key)
                    if not other_set:
                        del self._collision_keys_by_handle[other]

        # Clear raw area overlap tracking and notify surviving PhysicsArea owners
        # so dead references never leak inside _overlapping_bodies / _overlapping_areas.
        raw_peers = self._area_raw_overlaps.pop(handle_id, None)
        if raw_peers is not None:
            for peer_id in raw_peers:
                peer_set = self._area_raw_overlaps.get(peer_id)
                if peer_set is not None:
                    peer_set.discard(handle_id)
                    if not peer_set:
                        del self._area_raw_overlaps[peer_id]
        for area_id in list(self._area_raw_overlaps.keys()):
            peers = self._area_raw_overlaps.get(area_id)
            if peers is not None and handle_id in peers:
                peers.discard(handle_id)
                if not peers:
                    del self._area_raw_overlaps[area_id]

        ov_keys = self._overlap_keys_by_handle.pop(handle_id, None)
        if ov_keys is not None:
            for key in ov_keys:
                self._active_overlaps.pop(key, None)
                other = key[1] if key[0] == handle_id else key[0]
                other_set = self._overlap_keys_by_handle.get(other)
                if other_set is not None:
                    other_set.discard(key)
                    if not other_set:
                        del self._overlap_keys_by_handle[other]
                if dead_target is not None:
                    other_target = self._resolve_event_target(other)
                    if (
                        isinstance(other_target, PhysicsArea)
                        and not other_target.is_destroyed
                    ):
                        if isinstance(dead_target, PhysicsBody):
                            other_target._on_body_exit(dead_target)
                        elif isinstance(dead_target, PhysicsArea):
                            other_target._on_area_exit(dead_target)

        if isinstance(dead_target, PhysicsArea):
            dead_target._overlapping_bodies.clear()
            dead_target._overlapping_areas.clear()

    def _track_key(
        self,
        index: dict[int, set[tuple[int, int]]],
        key: tuple[int, int],
    ) -> None:
        id_a, id_b = key
        sa = index.get(id_a)
        if sa is None:
            index[id_a] = {key}
        else:
            sa.add(key)
        if id_b != id_a:
            sb = index.get(id_b)
            if sb is None:
                index[id_b] = {key}
            else:
                sb.add(key)

    def _untrack_key(
        self,
        index: dict[int, set[tuple[int, int]]],
        key: tuple[int, int],
    ) -> None:
        for hid in key:
            s = index.get(hid)
            if s is not None:
                s.discard(key)
                if not s:
                    del index[hid]

    def _bind_record_store(
        self, handle_int: int, owner: Any, *, is_dynamic: bool
    ) -> bool:
        unit = owner.unit
        if unit is None:
            return False
        store = unit._transform_store
        slot = unit._transform_index
        if store is None or slot < 0:
            return False
        native_store = store._native
        if native_store is None:
            return False
        old_sid = self._handle_to_store_id.get(handle_int)
        sid = id(native_store)
        if old_sid != sid:
            if old_sid is not None:
                prev = self._bound_stores.get(old_sid)
                if prev is not None:
                    if prev[2] <= 1:
                        del self._bound_stores[old_sid]
                    else:
                        self._bound_stores[old_sid] = (prev[0], prev[1], prev[2] - 1)
            entry = self._bound_stores.get(sid)
            if entry is None:
                self._bound_stores[sid] = (store, native_store, 1)
            else:
                self._bound_stores[sid] = (entry[0], entry[1], entry[2] + 1)
            self._handle_to_store_id[handle_int] = sid
        self._world.bind_transform_slot(handle_int, native_store, slot, is_dynamic)
        return True

    def _unbind_record_store(self, handle_int: int) -> None:
        sid = self._handle_to_store_id.pop(handle_int, None)
        if sid is None:
            return
        entry = self._bound_stores.get(sid)
        if entry is not None:
            if entry[2] <= 1:
                del self._bound_stores[sid]
            else:
                self._bound_stores[sid] = (entry[0], entry[1], entry[2] - 1)

    def destroy_body(self, handle: PhysicsHandle) -> None:
        index = self._body_handle_to_index.pop(handle, None)
        if index is None:
            return
        record = self._body_records[index]
        last = self._body_records.pop()
        if index < len(self._body_records):
            self._body_records[index] = last
            self._body_handle_to_index[last.handle] = index
        h_int = int(handle)
        self._paused_handles.discard(h_int)
        self._unbound_dynamics.pop(h_int, None)
        self._unbound_kinematics.pop(h_int, None)
        self._unbind_record_store(h_int)
        self._world.remove_body(h_int)
        self._handle_to_entry.pop(h_int, None)
        if record.owner is not None:
            record.owner._registered = False
            record.owner._physics_handle = None
            self._bodies.pop(id(record.owner), None)
        self._prune_handle_pairs(h_int, dead_target=record.owner)

    def destroy_body_batch(self, handles: list[PhysicsHandle]) -> None:
        for h in handles:
            self.destroy_body(h)

    def register_body(self, body: PhysicsBody) -> None:
        if body._registered:
            return
        world_pos = body.transform.world.position
        record = self._create_body_record(
            position=world_pos,
            rotation=body.transform.world.rotation,
            body_type=body.body_type,
            shapes=body.shapes,
            mass=body.mass,
            filter=body.filter,
            fixed_rotation=body.fixed_rotation,
            gravity_scale=body.gravity_scale,
            linear_damping=body.linear_damping,
            angular_damping=body.angular_damping,
            is_one_way=body.is_one_way,
            owner=body,
            user_data=body,
        )
        body._physics_handle = record.handle
        body._registered = True
        self._bodies[id(body)] = body
        h_int = int(record.handle)
        is_dynamic = record.body_type == BodyType.DYNAMIC
        if not self._bind_record_store(h_int, body, is_dynamic=is_dynamic):
            if is_dynamic:
                self._unbound_dynamics[h_int] = record
            else:
                self._unbound_kinematics[h_int] = record

    def unregister_body(self, body: PhysicsBody) -> None:
        if not body._registered:
            return
        handle = body._physics_handle
        if handle is not None:
            self.destroy_body(handle)
        else:
            body._registered = False
            self._bodies.pop(id(body), None)

    def sync_body_shapes(self, body: PhysicsBody) -> None:
        handle = body._physics_handle
        if handle is None:
            return
        index = self._body_handle_to_index.get(handle)
        if index is None:
            return
        record = self._body_records[index]
        validated_mass = (
            _req_pos_finite(body.mass, "mass")
            if record.body_type == BodyType.DYNAMIC
            else _req_non_neg_finite(body.mass, "mass")
        )
        gs = _req_finite(body.gravity_scale, "gravity_scale")
        ld = _req_non_neg_finite(body.linear_damping, "linear_damping")
        ad = _req_non_neg_finite(body.angular_damping, "angular_damping")
        _req_group_u16(body.filter.group)
        encoded = [
            _encode_shape(s, body.filter, is_one_way=body.is_one_way)
            for s in body.shapes
        ]
        # Mutate record ONLY after native atomic replace succeeds.
        try:
            self._world.replace_shapes(
                int(handle),
                validated_mass,
                body.fixed_rotation,
                encoded,
                gravity_scale=gs,
                linear_damping=ld,
                angular_damping=ad,
            )
        except ValueError as exc:
            raise PhysicsValidationError(str(exc)) from exc
        record.shape_defs = list(body.shapes)
        record.mass = validated_mass
        record.fixed_rotation = body.fixed_rotation
        record.filter = body.filter
        record.gravity_scale = gs
        record.linear_damping = ld
        record.angular_damping = ad
        record.is_one_way = body.is_one_way

    def register_area(self, area: PhysicsArea) -> None:
        if area._registered:
            return
        world_pos = area.transform.world.position
        px = _req_finite(world_pos[0], "area position[0]")
        py = _req_finite(world_pos[1], "area position[1]")
        rot = _req_finite(area.transform.world.rotation, "area rotation")
        _req_group_u16(area.filter.group)
        handle = self._new_handle()
        encoded = [
            _encode_shape(s, area.filter, force_sensor=True) for s in area.shapes
        ]
        self._world.add_body(
            int(handle),
            _BODY_AREA,
            px,
            py,
            rot,
            1.0,
            False,
            0.0,
            0.0,
            0.0,
            encoded,
        )
        record = RapierAreaRecord(
            handle=handle,
            world=self._world,
            shape_defs=list(area.shapes),
            owner=area,
            filter=area.filter,
            user_data=area,
        )
        self._area_handle_to_index[handle] = len(self._area_records)
        self._area_records.append(record)
        self._handle_to_entry[int(handle)] = record
        area._physics_handle = handle
        area._registered = True
        self._areas[id(area)] = area
        h_int = int(handle)
        if not self._bind_record_store(h_int, area, is_dynamic=False):
            self._unbound_areas[h_int] = record

    def unregister_area(self, area: PhysicsArea) -> None:
        if not area._registered:
            return
        handle = area._physics_handle
        if handle is not None:
            self.destroy_area(handle)
        else:
            area._registered = False
            self._areas.pop(id(area), None)

    def destroy_area(self, handle: PhysicsHandle) -> None:
        index = self._area_handle_to_index.pop(handle, None)
        if index is None:
            return
        record = self._area_records[index]
        last = self._area_records.pop()
        if index < len(self._area_records):
            self._area_records[index] = last
            self._area_handle_to_index[last.handle] = index
        h_int = int(handle)
        self._paused_handles.discard(h_int)
        self._unbound_areas.pop(h_int, None)
        self._unbind_record_store(h_int)
        self._world.remove_body(h_int)
        self._handle_to_entry.pop(h_int, None)
        if record.owner is not None:
            record.owner._registered = False
            record.owner._physics_handle = None
            self._areas.pop(id(record.owner), None)
        self._prune_handle_pairs(h_int, dead_target=record.owner)

    def sync_area_shapes(self, area: PhysicsArea) -> None:
        handle = area._physics_handle
        if handle is None:
            return
        index = self._area_handle_to_index.get(handle)
        if index is None:
            return
        record = self._area_records[index]
        _req_group_u16(area.filter.group)
        encoded = [
            _encode_shape(s, area.filter, force_sensor=True) for s in area.shapes
        ]
        # Mutate record ONLY after native atomic replace succeeds.
        try:
            self._world.replace_shapes(int(handle), 1.0, False, encoded)
        except ValueError as exc:
            raise PhysicsValidationError(str(exc)) from exc
        record.shape_defs = list(area.shapes)
        record.filter = area.filter

    def set_body_active(self, handle: PhysicsHandle, enabled: bool) -> None:
        h_int = int(handle)
        if enabled:
            self._paused_handles.discard(h_int)
        else:
            self._paused_handles.add(h_int)
        self._world.set_body_active(h_int, bool(enabled))

    def pause_node_component(self, comp: _PhysicsNodeComponent) -> None:
        handle = comp._physics_handle
        if handle is None:
            return
        h_int = int(handle)
        self._unbound_dynamics.pop(h_int, None)
        self._unbound_kinematics.pop(h_int, None)
        self._unbound_areas.pop(h_int, None)
        self._unbind_record_store(h_int)
        self._world.unbind_transform_slot(h_int)
        self.set_body_active(handle, False)

    def resume_node_component(self, comp: _PhysicsNodeComponent) -> None:
        handle = comp._physics_handle
        if handle is None:
            return
        h_int = int(handle)
        entry = self._handle_to_entry.get(h_int)
        if entry is None:
            return
        if comp.unit is not None:
            if comp.transform.dirty:
                parent_world = comp.parent.transform.world if comp.parent else None
                comp.transform.recalc_world(parent_world)
                comp.transform.reset_interpolation()
            wx, wy = comp.transform.world.position
            wrot = comp.transform.world.rotation
            # Preserve existing linear velocity (velocity=None).
            self.set_body_state(handle, position=(wx, wy), rotation=wrot)
        is_dynamic = isinstance(entry, RapierBodyRecord) and (
            entry.body_type == BodyType.DYNAMIC
        )
        if not self._bind_record_store(h_int, comp, is_dynamic=is_dynamic):
            if isinstance(entry, RapierBodyRecord):
                if is_dynamic:
                    self._unbound_dynamics[h_int] = entry
                else:
                    self._unbound_kinematics[h_int] = entry
            elif isinstance(entry, RapierAreaRecord):
                self._unbound_areas[h_int] = entry
        self.set_body_active(handle, True)

    def _sync_area_monitoring(self, area: PhysicsArea) -> None:
        handle = area._physics_handle
        if handle is None or not area.monitoring or area.is_destroyed:
            return
        peers = self._area_raw_overlaps.get(int(handle))
        if not peers:
            return
        for peer_id in list(peers):
            if peer_id not in self._handle_to_entry:
                continue
            peer = self._resolve_event_target(peer_id)
            if peer is None or getattr(peer, "is_destroyed", False):
                continue
            if isinstance(peer, PhysicsBody):
                area._on_body_enter(peer)
            elif isinstance(peer, PhysicsArea) and peer.monitorable:
                area._on_area_enter(peer)

    def add_static(self, static: StaticBody) -> None:
        static_id = static.id
        if static_id in self._statics:
            return
        px = _req_finite(static.position[0], "static position[0]")
        py = _req_finite(static.position[1], "static position[1]")
        _req_group_u16(static.filter.group)
        handle = int(self._new_handle())
        is_one_way = bool(static.is_one_way) or (
            isinstance(static.user_data, dict)
            and bool(static.user_data.get("is_one_way"))
        )
        encoded = [
            _encode_shape(s, static.filter, is_one_way=is_one_way)
            for s in static.shapes
        ]
        try:
            self._world.add_body(
                handle,
                _BODY_STATIC,
                px,
                py,
                0.0,
                0.0,
                True,
                0.0,
                0.0,
                0.0,
                encoded,
            )
        except ValueError as exc:
            raise PhysicsValidationError(str(exc)) from exc
        self._statics[static_id] = static
        self._static_id_to_handle[static_id] = handle
        self._handle_to_entry[handle] = static

    def add_static_batch(self, statics: list[StaticBody]) -> None:
        for s in statics:
            self.add_static(s)

    def remove_static(self, static_id: int) -> None:
        static = self._statics.pop(static_id, None)
        handle = self._static_id_to_handle.pop(static_id, None)
        if static is None or handle is None:
            return
        self._world.remove_body(handle)
        self._handle_to_entry.pop(handle, None)
        self._prune_handle_pairs(handle)

    def clear_statics(self) -> None:
        self._world.clear_statics()
        for handle in self._static_id_to_handle.values():
            self._handle_to_entry.pop(handle, None)
            self._prune_handle_pairs(handle)
        self._statics.clear()
        self._static_id_to_handle.clear()

    def get_static_shape_bounds(self, static: StaticBody) -> Iterator[AABB]:
        handle = self._static_id_to_handle.get(static.id)
        if handle is None:
            return iter(())
        return (
            AABB(min_x, min_y, max_x, max_y)
            for min_x, min_y, max_x, max_y in self._world.get_shape_bounds(handle)
        )

    # ------------------------------------------------------------------
    # Body state & control
    # ------------------------------------------------------------------

    def get_body_state(
        self, handle: PhysicsHandle
    ) -> tuple[float, float, float] | None:
        return self._world.get_body_state(int(handle))

    @staticmethod
    def _require_finite(value: float, name: str) -> float:
        return _req_finite(value, name)

    def set_body_state(
        self,
        handle: PhysicsHandle,
        *,
        position: tuple[float, float] | None = None,
        rotation: float | None = None,
        velocity: tuple[float, float] | None = None,
    ) -> None:
        x = None if position is None else _req_finite(position[0], "position[0]")
        y = None if position is None else _req_finite(position[1], "position[1]")
        rot = None if rotation is None else _req_finite(rotation, "rotation")
        vx = None if velocity is None else _req_finite(velocity[0], "velocity[0]")
        vy = None if velocity is None else _req_finite(velocity[1], "velocity[1]")
        self._world.set_body_state(
            int(handle),
            x=x,
            y=y,
            rotation_deg=rot,
            vx=vx,
            vy=vy,
        )

    def get_position(self, handle: PhysicsHandle) -> tuple[float, float] | None:
        s = self.get_body_state(handle)
        return None if s is None else (s[0], s[1])

    def get_rotation(self, handle: PhysicsHandle) -> float | None:
        s = self.get_body_state(handle)
        return None if s is None else s[2]

    def apply_force(self, handle: PhysicsHandle, fx: float, fy: float) -> None:
        self._world.apply_force(
            int(handle), _req_finite(fx, "fx"), _req_finite(fy, "fy")
        )

    def apply_force_at_point(
        self, handle: PhysicsHandle, fx: float, fy: float, px: float, py: float
    ) -> None:
        self._world.apply_force_at_point(
            int(handle),
            _req_finite(fx, "fx"),
            _req_finite(fy, "fy"),
            _req_finite(px, "px"),
            _req_finite(py, "py"),
        )

    def apply_impulse(self, handle: PhysicsHandle, ix: float, iy: float) -> None:
        self._world.apply_impulse(
            int(handle), _req_finite(ix, "ix"), _req_finite(iy, "iy")
        )

    def apply_impulse_at_point(
        self, handle: PhysicsHandle, ix: float, iy: float, px: float, py: float
    ) -> None:
        self._world.apply_impulse_at_point(
            int(handle),
            _req_finite(ix, "ix"),
            _req_finite(iy, "iy"),
            _req_finite(px, "px"),
            _req_finite(py, "py"),
        )

    def get_velocity(self, handle: PhysicsHandle) -> tuple[float, float]:
        return self._world.get_velocity(int(handle))

    def set_velocity(
        self, handle: PhysicsHandle, velocity: tuple[float, float]
    ) -> None:
        self._world.set_velocity(
            int(handle),
            self._require_finite(velocity[0], "velocity[0]"),
            self._require_finite(velocity[1], "velocity[1]"),
        )

    def get_angular_velocity(self, handle: PhysicsHandle) -> float:
        return self._world.get_angular_velocity(int(handle))

    def set_angular_velocity(self, handle: PhysicsHandle, value: float) -> None:
        self._world.set_angular_velocity(
            int(handle), self._require_finite(value, "angular_velocity")
        )

    def is_body_sleeping(self, handle: PhysicsHandle) -> bool:
        return self._world.is_sleeping(int(handle))

    def wake_body(self, handle: PhysicsHandle) -> None:
        self._world.wake(int(handle))

    def sleep_body(self, handle: PhysicsHandle) -> None:
        self._world.sleep(int(handle))

    # ------------------------------------------------------------------
    # Simulation step + direct Rust TransformStore sync
    # ------------------------------------------------------------------

    def step(self, dt: float) -> None:
        dt_f = _req_finite(dt, "dt")
        if dt_f <= 0.0:
            return

        profiling = self.profile_enabled
        pre_start = time.perf_counter() if profiling else 0.0
        self._pre_step_sync(dt_f)
        pre_ms = (time.perf_counter() - pre_start) * 1000.0 if profiling else 0.0

        step_ms, active_count, sleeping_count, collider_count, raw_events = (
            self._world.step(dt_f)
        )

        post_start = time.perf_counter() if profiling else 0.0
        self._post_step_sync()
        post_ms = (time.perf_counter() - post_start) * 1000.0 if profiling else 0.0

        disp_start = time.perf_counter() if profiling else 0.0
        if raw_events:
            self._dispatch_events(raw_events)
        disp_ms = (time.perf_counter() - disp_start) * 1000.0 if profiling else 0.0

        if profiling:
            self.last_step_profile = PhysicsStepProfile(
                pre_sync_ms=pre_ms,
                backend_step_ms=step_ms,
                post_sync_ms=post_ms,
                collision_dispatch_ms=disp_ms,
                active_body_count=active_count,
                sleeping_body_count=sleeping_count,
                shape_count=collider_count,
                arbiter_count=len(self._active_collisions) + len(self._active_overlaps),
            )

    def _pre_step_sync(self, dt: float) -> None:
        dt_f = float(dt)
        world = self._world

        if self._unbound_kinematics:
            bound_now: list[int] = []
            for h_int, record in self._unbound_kinematics.items():
                owner = record.owner
                if owner is None:
                    bound_now.append(h_int)
                    continue
                if self._bind_record_store(h_int, owner, is_dynamic=False):
                    bound_now.append(h_int)
                else:
                    pos = owner.transform.world.position
                    rot = owner.transform.world.rotation
                    world.set_kinematic_target(
                        h_int, float(pos[0]), float(pos[1]), float(rot), dt_f
                    )
            for h_int in bound_now:
                del self._unbound_kinematics[h_int]

        if self._unbound_areas:
            bound_areas: list[int] = []
            for h_int, record in self._unbound_areas.items():
                owner = record.owner
                if owner is None:
                    bound_areas.append(h_int)
                    continue
                if self._bind_record_store(h_int, owner, is_dynamic=False):
                    bound_areas.append(h_int)
                else:
                    pos = owner.transform.world.position
                    rot = owner.transform.world.rotation
                    world.set_kinematic_target(
                        h_int, float(pos[0]), float(pos[1]), float(rot), dt_f
                    )
            for h_int in bound_areas:
                del self._unbound_areas[h_int]

        for _py_store, native_store, _count in self._bound_stores.values():
            world.sync_bound_kinematics(native_store, dt_f)

    def _post_step_sync(self) -> None:
        world = self._world
        spatial = self.one_or_none("@SpatialIndex", scope="global")
        moved_owners: list[Any] | None = [] if spatial is not None else None

        if self._unbound_dynamics:
            bound_now: list[int] = []
            for h_int, record in self._unbound_dynamics.items():
                owner = record.owner
                if owner is None:
                    bound_now.append(h_int)
                    continue
                if self._bind_record_store(h_int, owner, is_dynamic=True):
                    bound_now.append(h_int)
                    continue
                state = world.get_body_state(h_int)
                if state is None:
                    continue
                prev = world.get_body_interpolated(h_int, 0.0) or state
                wx, wy, wrot = state
                px, py, prot = prev
                parent = owner.parent
                pw = parent.transform.world if parent is not None else None
                lx, ly, lrot = self._world_to_local_state(wx, wy, wrot, pw)
                owner.transform.apply_physics_state(
                    (lx, ly),
                    lrot,
                    (wx, wy),
                    wrot,
                    (px, py),
                    prot,
                    previous_world_scale=owner.transform.world.scale,
                )
                if owner.unit is not None:
                    for child in owner.unit.children:
                        child.transform.dirty = True
                if moved_owners is not None and owner.unit is not None:
                    moved_owners.append(owner.unit)
            for h_int in bound_now:
                del self._unbound_dynamics[h_int]

        for py_store, native_store, _count in self._bound_stores.values():
            moved_slots = world.sync_bound_dynamics(native_store)
            if moved_owners is not None and len(moved_slots) > 0:
                nodes = py_store._nodes
                moved_owners.extend(
                    node for idx in moved_slots if (node := nodes[idx]) is not None
                )

        if spatial is not None and moved_owners:
            spatial.mark_dirty_many(moved_owners)
            spatial.flush_dirty()

    @staticmethod
    def _world_to_local_state(
        x: float,
        y: float,
        rotation: float,
        parent_world: Any,
    ) -> tuple[float, float, float]:
        if parent_world is None:
            return (x, y, rotation)
        dx = x - parent_world.position[0]
        dy = y - parent_world.position[1]
        parent_rad = math.radians(-parent_world.rotation)
        cos_r = math.cos(parent_rad)
        sin_r = math.sin(parent_rad)
        scale_x = parent_world.scale[0] if parent_world.scale[0] != 0.0 else 1e-6
        scale_y = parent_world.scale[1] if parent_world.scale[1] != 0.0 else 1e-6
        return (
            (dx * cos_r - dy * sin_r) / scale_x,
            (dx * sin_r + dy * cos_r) / scale_y,
            rotation - parent_world.rotation,
        )

    def _resolve_event_target(self, handle_id: int) -> Any:
        entry = self._handle_to_entry.get(handle_id)
        if isinstance(entry, (RapierBodyRecord, RapierAreaRecord)):
            return entry.owner if entry.owner is not None else entry
        return entry

    def _is_target_live(self, handle_id: int, target: Any) -> bool:
        if handle_id not in self._handle_to_entry:
            return False
        return not getattr(target, "is_destroyed", False)

    def _track_area_raw_overlap(self, area_id: int, peer_id: int) -> None:
        s = self._area_raw_overlaps.get(area_id)
        if s is None:
            self._area_raw_overlaps[area_id] = {peer_id}
        else:
            s.add(peer_id)

    def _untrack_area_raw_overlap(self, area_id: int, peer_id: int) -> None:
        s = self._area_raw_overlaps.get(area_id)
        if s is not None:
            s.discard(peer_id)
            if not s:
                del self._area_raw_overlaps[area_id]

    def _dispatch_events(
        self,
        raw_events: list[
            tuple[bool, bool, int, int, float, float, float, float, float]
        ],
    ) -> None:
        for started, is_sensor, id_a, id_b, nx, ny, px, py, impulse in raw_events:
            a = self._resolve_event_target(id_a)
            b = self._resolve_event_target(id_b)
            if a is None or b is None:
                continue
            key = (id_a, id_b) if id_a <= id_b else (id_b, id_a)

            if is_sensor:
                a_is_area = isinstance(a, PhysicsArea)
                b_is_area = isinstance(b, PhysicsArea)
                a_is_static = isinstance(a, StaticBody)
                b_is_static = isinstance(b, StaticBody)
                # Area vs StaticBody has no signal consumer; skip arbiter tracking.
                if (a_is_area and b_is_static) or (b_is_area and a_is_static):
                    continue
                if started:
                    count = self._active_overlaps.get(key, 0) + 1
                    self._active_overlaps[key] = count
                    if count == 1:
                        self._track_key(self._overlap_keys_by_handle, key)
                        if a_is_area and isinstance(b, PhysicsBody):
                            self._track_area_raw_overlap(id_a, id_b)
                            if self._is_target_live(id_a, a) and self._is_target_live(
                                id_b, b
                            ):
                                a._on_body_enter(b)
                        elif isinstance(a, PhysicsBody) and b_is_area:
                            self._track_area_raw_overlap(id_b, id_a)
                            if self._is_target_live(id_a, a) and self._is_target_live(
                                id_b, b
                            ):
                                b._on_body_enter(a)
                        elif a_is_area and b_is_area:
                            self._track_area_raw_overlap(id_a, id_b)
                            self._track_area_raw_overlap(id_b, id_a)
                            if (
                                b.monitorable
                                and self._is_target_live(id_a, a)
                                and self._is_target_live(id_b, b)
                            ):
                                a._on_area_enter(b)
                            if (
                                a.monitorable
                                and self._is_target_live(id_a, a)
                                and self._is_target_live(id_b, b)
                            ):
                                b._on_area_enter(a)
                        else:
                            # PhysicsBody sensor shape vs PhysicsBody / StaticBody.
                            pts = (
                                [(px, py)]
                                if (nx != 0.0 or ny != 0.0 or px != 0.0 or py != 0.0)
                                else []
                            )
                            if (
                                isinstance(a, PhysicsBody)
                                and len(a.on_collision_enter) > 0
                                and self._is_target_live(id_a, a)
                                and self._is_target_live(id_b, b)
                            ):
                                a.on_collision_enter.emit(
                                    CollisionInfo(
                                        other=b,
                                        normal=(nx, ny),
                                        points=pts,
                                        total_impulse=0.0,
                                    )
                                )
                            if (
                                isinstance(b, PhysicsBody)
                                and len(b.on_collision_enter) > 0
                                and self._is_target_live(id_a, a)
                                and self._is_target_live(id_b, b)
                            ):
                                b.on_collision_enter.emit(
                                    CollisionInfo(
                                        other=a,
                                        normal=(-nx, -ny),
                                        points=pts,
                                        total_impulse=0.0,
                                    )
                                )
                else:
                    if key in self._active_overlaps:
                        self._active_overlaps[key] -= 1
                        if self._active_overlaps[key] <= 0:
                            del self._active_overlaps[key]
                            self._untrack_key(self._overlap_keys_by_handle, key)
                            if a_is_area and isinstance(b, PhysicsBody):
                                self._untrack_area_raw_overlap(id_a, id_b)
                                if self._is_target_live(id_a, a):
                                    a._on_body_exit(b)
                            elif isinstance(a, PhysicsBody) and b_is_area:
                                self._untrack_area_raw_overlap(id_b, id_a)
                                if self._is_target_live(id_b, b):
                                    b._on_body_exit(a)
                            elif a_is_area and b_is_area:
                                self._untrack_area_raw_overlap(id_a, id_b)
                                self._untrack_area_raw_overlap(id_b, id_a)
                                if self._is_target_live(id_a, a):
                                    a._on_area_exit(b)
                                if self._is_target_live(id_b, b):
                                    b._on_area_exit(a)
                            else:
                                if isinstance(a, PhysicsBody) and self._is_target_live(
                                    id_a, a
                                ):
                                    a.on_collision_exit.emit(b)
                                if isinstance(b, PhysicsBody) and self._is_target_live(
                                    id_b, b
                                ):
                                    b.on_collision_exit.emit(a)
            else:
                if started:
                    count = self._active_collisions.get(key, 0) + 1
                    self._active_collisions[key] = count
                    if count == 1:
                        self._track_key(self._collision_keys_by_handle, key)
                        pts = (
                            [(px, py)]
                            if (nx != 0.0 or ny != 0.0 or px != 0.0 or py != 0.0)
                            else []
                        )
                        if (
                            isinstance(a, PhysicsBody)
                            and len(a.on_collision_enter) > 0
                            and self._is_target_live(id_a, a)
                            and self._is_target_live(id_b, b)
                        ):
                            a.on_collision_enter.emit(
                                CollisionInfo(
                                    other=b,
                                    normal=(nx, ny),
                                    points=pts,
                                    total_impulse=impulse,
                                )
                            )
                        if (
                            isinstance(b, PhysicsBody)
                            and len(b.on_collision_enter) > 0
                            and self._is_target_live(id_a, a)
                            and self._is_target_live(id_b, b)
                        ):
                            b.on_collision_enter.emit(
                                CollisionInfo(
                                    other=a,
                                    normal=(-nx, -ny),
                                    points=pts,
                                    total_impulse=impulse,
                                )
                            )
                else:
                    if key in self._active_collisions:
                        self._active_collisions[key] -= 1
                        if self._active_collisions[key] <= 0:
                            del self._active_collisions[key]
                            self._untrack_key(self._collision_keys_by_handle, key)
                            if isinstance(a, PhysicsBody) and self._is_target_live(
                                id_a, a
                            ):
                                a.on_collision_exit.emit(b)
                            if isinstance(b, PhysicsBody) and self._is_target_live(
                                id_b, b
                            ):
                                b.on_collision_exit.emit(a)

    # ------------------------------------------------------------------
    # Spatial queries
    # ------------------------------------------------------------------

    @staticmethod
    def _filter_tuple(filter: CollisionFilter | None) -> tuple[int, int, int]:
        if filter is None:
            return (0xFFFFFFFF, 0xFFFFFFFF, 0)
        return (
            int(filter.layer) & 0xFFFFFFFF,
            int(filter.mask) & 0xFFFFFFFF,
            _req_group_u16(filter.group),
        )

    def point_query(
        self,
        x: float,
        y: float,
        max_distance: float = 0.0,
        filter: CollisionFilter | None = None,
    ) -> list[PhysicsBody | PhysicsArea | StaticBody]:
        layer, mask, group = self._filter_tuple(filter)
        handles = self._world.point_query(
            _req_finite(x, "x"),
            _req_finite(y, "y"),
            _req_non_neg_finite(max_distance, "max_distance"),
            layer,
            mask,
            group,
        )
        out: list[Any] = []
        for h in handles:
            target = self._resolve_event_target(h)
            if target is not None:
                out.append(target)
        return out

    def ray_cast_detailed(
        self,
        start: tuple[float, float],
        end: tuple[float, float],
        radius: float = 0.0,
        filter: CollisionFilter | None = None,
        *,
        exclude_one_way: bool = False,
    ) -> list[tuple[Any, float, tuple[float, float], tuple[float, float]]]:
        layer, mask, group = self._filter_tuple(filter)
        hits = self._world.ray_cast_detailed(
            _req_finite(start[0], "start[0]"),
            _req_finite(start[1], "start[1]"),
            _req_finite(end[0], "end[0]"),
            _req_finite(end[1], "end[1]"),
            _req_non_neg_finite(radius, "radius"),
            layer,
            mask,
            group,
            exclude_one_way=exclude_one_way,
        )
        out: list[tuple[Any, float, tuple[float, float], tuple[float, float]]] = []
        for h, alpha, hx, hy, nx, ny in hits:
            target = self._resolve_event_target(h)
            if target is not None:
                out.append((
                    target,
                    float(alpha),
                    (float(hx), float(hy)),
                    (float(nx), float(ny)),
                ))
        return out

    def ray_cast(
        self,
        start: tuple[float, float],
        end: tuple[float, float],
        radius: float = 0.0,
        filter: CollisionFilter | None = None,
        *,
        exclude_one_way: bool = False,
    ) -> list[tuple[Any, float, tuple[float, float]]]:
        layer, mask, group = self._filter_tuple(filter)
        hits = self._world.ray_cast(
            _req_finite(start[0], "start[0]"),
            _req_finite(start[1], "start[1]"),
            _req_finite(end[0], "end[0]"),
            _req_finite(end[1], "end[1]"),
            _req_non_neg_finite(radius, "radius"),
            layer,
            mask,
            group,
            exclude_one_way=exclude_one_way,
        )
        out: list[tuple[Any, float, tuple[float, float]]] = []
        for h, alpha, nx, ny in hits:
            target = self._resolve_event_target(h)
            if target is not None:
                out.append((target, float(alpha), (float(nx), float(ny))))
        return out

    def shape_cast(
        self,
        shape: CircleShape | BoxShape,
        start: tuple[float, float],
        end: tuple[float, float],
        *,
        rotation: float = 0.0,
        filter: CollisionFilter | None = None,
        exclude: PhysicsHandle | None = None,
        stop_at_penetration: bool = True,
        exclude_one_way: bool = False,
        exclude_sensors: bool = False,
    ) -> list[ShapeCastHit]:
        layer, mask, group = self._filter_tuple(filter)
        if isinstance(shape, CircleShape):
            kind = _SHAPE_CIRCLE
            p0 = _req_pos_finite(shape.radius, "CircleShape radius")
            p1 = 0.0
            p2 = 0.0
        elif isinstance(shape, BoxShape):
            kind = _SHAPE_BOX
            p0 = _req_pos_finite(shape.width, "BoxShape width")
            p1 = _req_pos_finite(shape.height, "BoxShape height")
            p2 = _req_non_neg_finite(shape.radius, "BoxShape radius")
        else:
            raise TypeError(
                f"shape_cast supports CircleShape or BoxShape, got {type(shape)}"
            )

        raw = self._world.shape_cast(
            kind,
            p0,
            p1,
            _req_finite(start[0], "start[0]"),
            _req_finite(start[1], "start[1]"),
            _req_finite(end[0], "end[0]"),
            _req_finite(end[1], "end[1]"),
            _req_finite(rotation, "rotation"),
            layer,
            mask,
            group,
            0 if exclude is None else int(exclude),
            p2=p2,
            stop_at_penetration=stop_at_penetration,
            exclude_one_way=exclude_one_way,
            exclude_sensors=exclude_sensors,
        )
        out: list[ShapeCastHit] = []
        for h, frac, hx, hy, nx, ny in raw:
            target = self._resolve_event_target(h)
            if target is not None:
                out.append(
                    ShapeCastHit(
                        collider=target,
                        fraction=float(frac),
                        point=(float(hx), float(hy)),
                        normal=(float(nx), float(ny)),
                    )
                )
        return out

    def area_query(
        self,
        aabb: AABB,
        filter: CollisionFilter | None = None,
    ) -> list[PhysicsBody | PhysicsArea | StaticBody]:
        layer, mask, group = self._filter_tuple(filter)
        handles = self._world.area_query(
            _req_finite(aabb.min_x, "aabb.min_x"),
            _req_finite(aabb.min_y, "aabb.min_y"),
            _req_finite(aabb.max_x, "aabb.max_x"),
            _req_finite(aabb.max_y, "aabb.max_y"),
            layer,
            mask,
            group,
        )
        out: list[Any] = []
        for h in handles:
            target = self._resolve_event_target(h)
            if target is not None:
                out.append(target)
        return out

    def query_aabb_fast(
        self, aabb: AABB
    ) -> list[StaticBody | RapierBodyRecord | RapierAreaRecord]:
        handles = self._world.query_aabb_fast(
            _req_finite(aabb.min_x, "aabb.min_x"),
            _req_finite(aabb.min_y, "aabb.min_y"),
            _req_finite(aabb.max_x, "aabb.max_x"),
            _req_finite(aabb.max_y, "aabb.max_y"),
        )
        out: list[StaticBody | RapierBodyRecord | RapierAreaRecord] = []
        for h in handles:
            entry = self._handle_to_entry.get(h)
            if entry is not None:
                out.append(entry)
        return out

    # ------------------------------------------------------------------
    # Basic 2D Joints
    # ------------------------------------------------------------------

    @staticmethod
    def _resolve_body_handle(body: PhysicsBody | PhysicsHandle) -> int:
        if isinstance(body, PhysicsBody):
            if body._physics_handle is None:
                raise ValueError("PhysicsBody must be registered before adding a joint")
            return int(body._physics_handle)
        return int(body)

    def add_pin_joint(
        self,
        body_a: PhysicsBody | PhysicsHandle,
        body_b: PhysicsBody | PhysicsHandle,
        *,
        anchor_a: tuple[float, float] = (0.0, 0.0),
        anchor_b: tuple[float, float] = (0.0, 0.0),
    ) -> JointHandle:
        ha = self._resolve_body_handle(body_a)
        hb = self._resolve_body_handle(body_b)
        jid = self._world.add_pin_joint(
            ha,
            hb,
            _req_finite(anchor_a[0], "anchor_a[0]"),
            _req_finite(anchor_a[1], "anchor_a[1]"),
            _req_finite(anchor_b[0], "anchor_b[0]"),
            _req_finite(anchor_b[1], "anchor_b[1]"),
        )
        return JointHandle(jid)

    def add_distance_joint(
        self,
        body_a: PhysicsBody | PhysicsHandle,
        body_b: PhysicsBody | PhysicsHandle,
        *,
        anchor_a: tuple[float, float] = (0.0, 0.0),
        anchor_b: tuple[float, float] = (0.0, 0.0),
        rest_length: float | None = None,
        stiffness: float = 1.0,
        damping: float = 0.0,
    ) -> JointHandle:
        ha = self._resolve_body_handle(body_a)
        hb = self._resolve_body_handle(body_b)
        ax = _req_finite(anchor_a[0], "anchor_a[0]")
        ay = _req_finite(anchor_a[1], "anchor_a[1]")
        bx = _req_finite(anchor_b[0], "anchor_b[0]")
        by = _req_finite(anchor_b[1], "anchor_b[1]")
        k = _req_pos_finite(stiffness, "stiffness")
        c = _req_non_neg_finite(damping, "damping")
        if rest_length is None:
            sa = self._world.get_body_state(ha) or (0.0, 0.0, 0.0)
            sb = self._world.get_body_state(hb) or (0.0, 0.0, 0.0)
            wa = _rotated_anchor(sa, (ax, ay))
            wb = _rotated_anchor(sb, (bx, by))
            rl = math.hypot(wb[0] - wa[0], wb[1] - wa[1])
        else:
            rl = _req_non_neg_finite(rest_length, "rest_length")
        jid = self._world.add_distance_joint(ha, hb, ax, ay, bx, by, rl, k, c)
        return JointHandle(jid)

    def remove_joint(self, handle: JointHandle) -> None:
        self._world.remove_joint(int(handle))

    # ------------------------------------------------------------------
    # Introspection
    # ------------------------------------------------------------------

    def iter_body_states(
        self, *, include_paused: bool = False
    ) -> Iterator[RapierBodyRecord]:
        if include_paused or not self._paused_handles:
            return iter(self._body_records)
        paused = self._paused_handles
        return (r for r in self._body_records if int(r.handle) not in paused)

    def iter_dynamic_states(
        self, *, include_paused: bool = False
    ) -> Iterator[RapierBodyRecord]:
        if include_paused or not self._paused_handles:
            return (r for r in self._body_records if r.body_type == BodyType.DYNAMIC)
        paused = self._paused_handles
        return (
            r
            for r in self._body_records
            if r.body_type == BodyType.DYNAMIC and int(r.handle) not in paused
        )

    def iter_area_states(
        self, *, include_paused: bool = False
    ) -> Iterator[RapierAreaRecord]:
        if include_paused or not self._paused_handles:
            return iter(self._area_records)
        paused = self._paused_handles
        return (r for r in self._area_records if int(r.handle) not in paused)

    def iter_contact_points(self) -> Iterator[tuple[float, float]]:
        return iter(self._world.contact_points())

    @property
    def body_count(self) -> int:
        return len(self._body_records)

    @property
    def area_count(self) -> int:
        return len(self._area_records)

    @property
    def static_count(self) -> int:
        return len(self._statics)

    def get_bodies(self) -> list[PhysicsBody]:
        return list(self._bodies.values())

    def get_areas(self) -> list[PhysicsArea]:
        return list(self._areas.values())

    def get_statics(self) -> list[StaticBody]:
        return list(self._statics.values())
