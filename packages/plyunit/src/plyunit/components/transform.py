from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

from plyunit.utils.math.utils import lerp

if TYPE_CHECKING:
    from plyunit.core.units.transform_store import TransformStore

_KIND_LOCAL = 0
_KIND_WORLD = 1
_KIND_PREV_WORLD = 2


@dataclass(slots=True)
class Transform2D:
    """Position, rotation, scale — a simple 2D transform for local/world composition.

    Transform2D is a snapshot of 3 geometric parameters at a single point in time.
    It is NOT state that changes over time — it is immutable data.

    Attributes:
        position (tuple[float, float]): Position in coordinate space (x, y).
            May be local coordinates (relative to the parent) or world coordinates
            (absolute in the game world), depending on the context of use.

        rotation (float): Rotation in degrees (0-360).
            Positive = counter-clockwise. May be local or world depending on context.

        scale (tuple[float, float]): Scale (sx, sy), where (1.0, 1.0) = no scaling.
            Values < 1.0 = shrink, > 1.0 = enlarge.
            May be local or world depending on context.

    Note:
        - Transform2D itself does not know whether it is LOCAL or WORLD — that is
          determined by context (where it is stored or how it is used).
        - The combine() method is the key: it turns a LOCAL transform into a WORLD
          transform by composing it with the parent's world transform.
    """

    position: tuple[float, float] = (0.0, 0.0)
    rotation: float = 0.0  # degrees
    scale: tuple[float, float] = (1.0, 1.0)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Transform2D):
            return NotImplemented
        return (
            self.position == other.position
            and self.rotation == other.rotation
            and self.scale == other.scale
        )

    def copy(self) -> Transform2D:
        """Creates a copy of this transform."""
        return Transform2D(
            position=(self.position[0], self.position[1]),
            rotation=self.rotation,
            scale=(self.scale[0], self.scale[1]),
        )

    def set_from(self, other: Transform2D) -> None:
        """Copies the values from another Transform2D object without new memory
        allocation."""
        self.position = other.position
        self.rotation = other.rotation
        self.scale = other.scale

    def combine(
        self, parent_world: Transform2D, out: Transform2D | None = None
    ) -> Transform2D:
        """Combines this local transform with the parent's world transform to get a new
        world transform.
        KEY CONCEPT:
        ============
        LOCAL transform = position/rotation/scale RELATIVE to the parent
        WORLD transform = position/rotation/scale ABSOLUTE in the game world

        Formula:
            world_transform = local_transform COMBINED_WITH parent_world_transform

        Example:
            Parent at (100, 100), rotation 0°, scale (1, 1)
            Child LOCAL position = (10, 0) — meaning "10 pixels to the right of
                the parent"
            Child WORLD position = (100 + 10, 100 + 0) = (110, 100)

            Parent at (100, 100), rotation 90°, scale (1, 1)
            Child LOCAL position = (10, 0) — still "10 local units forward"
            But because the parent is rotated 90°, "forward" now = "up"
            Child WORLD position ≈ (100, 110)

        Args:
            parent_world: The parent node's world transform.
                         This MUST already be in world space (absolute).
            out: Optional target Transform2D object for in-place assignment.

        Returns:
            A new Transform2D (or a reference to ``out``) that represents this
            node's absolute position/rotation/scale in the game world.
        """

        scaled_x = self.position[0] * parent_world.scale[0]
        scaled_y = self.position[1] * parent_world.scale[1]

        parent_rad = math.radians(parent_world.rotation)
        cos_r = math.cos(parent_rad)
        sin_r = math.sin(parent_rad)

        rotated_x = (scaled_x * cos_r) - (scaled_y * sin_r)
        rotated_y = (scaled_x * sin_r) + (scaled_y * cos_r)

        new_pos = (
            parent_world.position[0] + rotated_x,
            parent_world.position[1] + rotated_y,
        )
        new_rot = parent_world.rotation + self.rotation
        new_scale = (
            parent_world.scale[0] * self.scale[0],
            parent_world.scale[1] * self.scale[1],
        )

        if out is not None:
            out.position = new_pos
            out.rotation = new_rot
            out.scale = new_scale
            return out

        return Transform2D(
            position=new_pos,
            rotation=new_rot,
            scale=new_scale,
        )


@dataclass
class _BoundTransform2D(Transform2D):
    """Live Transform2D proxy reading/writing directly into a TransformStore slot."""

    __slots__ = ("_kind", "_state")

    def __init__(self, state: TransformState, kind: int) -> None:
        self._state: TransformState = state
        self._kind: int = kind

    def _read_tuple(
        self,
    ) -> tuple[tuple[float, float], float, tuple[float, float]]:
        state = self._state
        store = state._store
        idx = state._store_index
        if store is not None and idx >= 0:
            return store._native.get_slot_transform(idx, self._kind)
        raw = state._raw_transform(self._kind)
        return raw.position, raw.rotation, raw.scale

    @property
    def position(self) -> tuple[float, float]:
        state = self._state
        store = state._store
        idx = state._store_index
        if store is not None and idx >= 0:
            return store._native.get_slot_pos(idx, self._kind)
        return state._raw_transform(self._kind).position

    @position.setter
    def position(self, value: tuple[float, float]) -> None:
        fx, fy = float(value[0]), float(value[1])
        state = self._state
        store = state._store
        idx = state._store_index
        if store is not None and idx >= 0:
            store._native.set_slot_pos(idx, self._kind, fx, fy)
            return
        state._raw_transform(self._kind).position = (fx, fy)

    @property
    def rotation(self) -> float:
        state = self._state
        store = state._store
        idx = state._store_index
        if store is not None and idx >= 0:
            return store._native.get_slot_rot(idx, self._kind)
        return state._raw_transform(self._kind).rotation

    @rotation.setter
    def rotation(self, value: float) -> None:
        fr = float(value)
        state = self._state
        store = state._store
        idx = state._store_index
        if store is not None and idx >= 0:
            store._native.set_slot_rot(idx, self._kind, fr)
            return
        state._raw_transform(self._kind).rotation = fr

    @property
    def scale(self) -> tuple[float, float]:
        state = self._state
        store = state._store
        idx = state._store_index
        if store is not None and idx >= 0:
            return store._native.get_slot_scale(idx, self._kind)
        return state._raw_transform(self._kind).scale

    @scale.setter
    def scale(self, value: tuple[float, float]) -> None:
        fx, fy = float(value[0]), float(value[1])
        state = self._state
        store = state._store
        idx = state._store_index
        if store is not None and idx >= 0:
            store._native.set_slot_scale(idx, self._kind, fx, fy)
            return
        state._raw_transform(self._kind).scale = (fx, fy)

    def copy(self) -> Transform2D:
        """Creates a detached Transform2D snapshot from this view."""
        pos, rot, scale = self._read_tuple()
        return Transform2D(position=pos, rotation=rot, scale=scale)

    def set_from(self, other: Transform2D) -> None:
        """Copies values from another Transform2D into this view."""
        state = self._state
        store = state._store
        idx = state._store_index
        if store is not None and idx >= 0:
            if isinstance(other, _BoundTransform2D):
                pos, rot, scale = other._read_tuple()
            else:
                pos, rot, scale = other.position, other.rotation, other.scale
            store._native.set_slot_transform(
                idx,
                self._kind,
                pos[0],
                pos[1],
                rot,
                scale[0],
                scale[1],
            )
            return
        state._raw_transform(self._kind).set_from(other)

    def __repr__(self) -> str:
        pos, rot, scale = self._read_tuple()
        return f"Transform2D(position={pos!r}, rotation={rot!r}, scale={scale!r})"


class TransformState:
    """Local/world transform state plus a cache for cross-frame interpolation.

    KEY DIFFERENCE:
    ===============
    Transform2D = Snapshot of geometry data at one point in time (immutable)
    TransformState = Mutable state that changes over time + caching for rendering

    LIFECYCLE:
    ==========
    1. User changes the LOCAL position via set_position() → dirty = True
    2. System computes the WORLD position via recalc_world() → dirty = False
    3. System renders: interpolates between previous_world and world using alpha

    Attributes:
        local (Transform2D): The transform in LOCAL coordinates (relative to the
            parent). This is the "input" — the user mutates this one via
            set_position(), etc.

        world (Transform2D): The transform in WORLD coordinates (absolute).
            Computed from local + the parent's world transform.
            This is the "output" used for physics/rendering.

        previous_world (Transform2D): Snapshot of the world transform from the
            PREVIOUS frame. KEY for interpolation! Stored when recalc_world()
            is called.

            Example timeline:
                Frame 60Hz: [Physics Update] recalc_world() → previous_world = (0,0),
                    world = (10,10)
                Frame 120Hz render A: a=0.5 → interpolate between previous(0,0)
                    and current(10,10) = render at (5,5)
                Frame 120Hz render B: a=1.0 → interpolate between previous(0,0)
                    and current(10,10) = render at (10,10)
                Frame 120Hz render C: a=0.5 → interpolate between previous(0,0)
                    and current(10,10) = render at (5,5)
                [Physics Update] recalc_world() → previous_world = (10,10),
                    world = (20,20)
                Frame 120Hz render D: a=0.5 → interpolate between previous(10,10)
                    and current(20,20) = render at (15,15)

        dirty (bool): Flag for whether the world transform is stale and needs to
            be recomputed.
            True = there is a local change, world has not been updated yet
            False = world is up-to-date with local

    ALPHA CONCEPT:
    ==============
    Alpha is the interpolation parameter in the range [0.0, 1.0] that represents:
        "How far along are we between the last physics frame and the next one?"

    - a = 0.0: Physics just updated → use previous_world (stale data)
    - a = 0.5: Halfway → interpolate to the midpoint
    - a = 1.0: Nearly at the next physics update → use world (latest)

    Linear interpolation formula:
        result = previous_world + (world - previous_world) * alpha
               = previous_world * (1 - alpha) + world * alpha

    VISUALIZATION:
    ==============
    Physics Rate = 60 Hz (update every 16.67ms)
    Render Rate = 120 Hz (render every 8.33ms)

    ms  0.0    8.3   16.7   25.0   33.3   41.7   50.0
        |------|------|------|------|------|------|
    PHY [U]                  [U]                  [U]
    REN [a=0.0] [a=0.5] [a=1.0] [a=0.5] [a=0.0]

    At the render where a=0.5 (midway between updates):
        interpolated = lerp(prev_pos, curr_pos, 0.5) = (prev + curr) / 2

    Result: motion looks smooth, not choppy!
    """

    __slots__ = (
        "_dirty",
        "_local",
        "_local_view",
        "_prev_world_view",
        "_previous_world",
        "_store",
        "_store_index",
        "_world",
        "_world_view",
    )

    def __init__(self) -> None:
        """
        Initializes the local transform, current world, previous world, and dirty flag.
        """
        self._local = Transform2D()
        self._world = self._local.copy()
        self._previous_world = self._local.copy()
        self._dirty = True
        self._store: TransformStore | None = None
        self._store_index = -1
        self._local_view: _BoundTransform2D | None = None
        self._world_view: _BoundTransform2D | None = None
        self._prev_world_view: _BoundTransform2D | None = None

    def _raw_transform(self, kind: int) -> Transform2D:
        if kind == _KIND_LOCAL:
            return self._local
        if kind == _KIND_WORLD:
            return self._world
        return self._previous_world

    @property
    def local(self) -> Transform2D:
        """Local transform (live native SoA view when bound, Transform2D off-tree)."""
        if self._store is not None and self._store_index >= 0:
            view = self._local_view
            if view is None:
                view = _BoundTransform2D(self, _KIND_LOCAL)
                self._local_view = view
            return view
        return self._local

    @local.setter
    def local(self, value: Transform2D) -> None:
        if self._store is not None and self._store_index >= 0:
            self._store._native.set_slot_transform(
                self._store_index,
                _KIND_LOCAL,
                value.position[0],
                value.position[1],
                value.rotation,
                value.scale[0],
                value.scale[1],
            )
            return
        self._local = value

    @property
    def world(self) -> Transform2D:
        """World transform (live native SoA view when bound, Transform2D off-tree)."""
        if self._store is not None and self._store_index >= 0:
            view = self._world_view
            if view is None:
                view = _BoundTransform2D(self, _KIND_WORLD)
                self._world_view = view
            return view
        return self._world

    @world.setter
    def world(self, value: Transform2D) -> None:
        if self._store is not None and self._store_index >= 0:
            self._store._native.set_slot_transform(
                self._store_index,
                _KIND_WORLD,
                value.position[0],
                value.position[1],
                value.rotation,
                value.scale[0],
                value.scale[1],
            )
            return
        self._world = value

    @property
    def previous_world(self) -> Transform2D:
        """Previous world transform (live native SoA view when bound, or off-tree)."""
        if self._store is not None and self._store_index >= 0:
            view = self._prev_world_view
            if view is None:
                view = _BoundTransform2D(self, _KIND_PREV_WORLD)
                self._prev_world_view = view
            return view
        return self._previous_world

    @previous_world.setter
    def previous_world(self, value: Transform2D) -> None:
        if self._store is not None and self._store_index >= 0:
            self._store._native.set_slot_transform(
                self._store_index,
                _KIND_PREV_WORLD,
                value.position[0],
                value.position[1],
                value.rotation,
                value.scale[0],
                value.scale[1],
            )
            return
        self._previous_world = value

    @property
    def dirty(self) -> bool:
        """Whether world transform is stale (live native SoA flag when bound)."""
        if self._store is not None and self._store_index >= 0:
            return self._store._native.get_dirty(self._store_index)
        return self._dirty

    @dirty.setter
    def dirty(self, value: bool) -> None:
        flag = value
        if self._store is not None and self._store_index >= 0:
            self._store._native.set_dirty(self._store_index, flag)
            return
        self._dirty = flag

    def bind_store(self, store: TransformStore, index: int) -> None:
        """
        Internal hook: links this state to a ``TransformStore`` at slot ``index``.
        """
        self._store = store
        self._store_index = index

    def unbind_store(self) -> None:
        """Internal hook: unlinks this state from its ``TransformStore``."""
        store = self._store
        idx = self._store_index
        if store is not None and idx >= 0:
            native = store._native
            lpos, lrot, lscale = native.get_slot_transform(idx, _KIND_LOCAL)
            self._local.position = lpos
            self._local.rotation = lrot
            self._local.scale = lscale
            wpos, wrot, wscale = native.get_slot_transform(idx, _KIND_WORLD)
            self._world.position = wpos
            self._world.rotation = wrot
            self._world.scale = wscale
            ppos, prot, pscale = native.get_slot_transform(idx, _KIND_PREV_WORLD)
            self._previous_world.position = ppos
            self._previous_world.rotation = prot
            self._previous_world.scale = pscale
            self._dirty = native.get_dirty(idx)
        self._store = None
        self._store_index = -1

    def set_position(self, x: float, y: float) -> None:
        """Sets the local position, then marks the state dirty so world is recomputed.

        LOCAL = relative to the parent node.
        This change does NOT automatically update the world transform.

        Workflow:
            1. User: sprite.transform.set_position(10, 20)
            2. Local updated: local.position = (10.0, 20.0)
            3. Flag: dirty = True (world is now stale)
            4. Later, system: sprite.transform.recalc_world(parent_world)
            5. World updated: world = local.combine(parent_world)
            6. Flag: dirty = False

        Args:
            x, y: Local coordinates as floats.
        """
        if self._store is not None and self._store_index >= 0:
            self._store._native.write_local(self._store_index, x, y, None, None, None)
            return
        self._local.position = (float(x), float(y))
        self._dirty = True

    def set_rotation(self, deg: float) -> None:
        """Sets the local rotation (degrees), then marks the state dirty.

        Rotation is in degrees (0-360), positive = counter-clockwise.
        This is the LOCAL rotation relative to the parent.

        Args:
            deg: Rotation in degrees.
        """
        if self._store is not None and self._store_index >= 0:
            self._store._native.write_local(
                self._store_index, None, None, deg, None, None
            )
            return
        self._local.rotation = float(deg)
        self._dirty = True

    def set_scale(self, x: float, y: float) -> None:
        """Sets the local scale, then marks the state dirty.

        LOCAL scale (not world).
        (1.0, 1.0) = no scaling, (2.0, 2.0) = 2x larger.

        Args:
            x, y: Local scale for the X and Y axes.
        """
        if self._store is not None and self._store_index >= 0:
            self._store._native.write_local(self._store_index, None, None, None, x, y)
            return
        self._local.scale = (float(x), float(y))
        self._dirty = True

    def mark_dirty(self) -> None:
        """Marks that the world transform needs to be recomputed.

        Called every time the local transform changes.
        Signals to the system that compute() or recalc_world() must be called
        before the world transform can be used.

        Optimization: the system does not need to recompute world if nothing
        changed.
        """
        if self._store is not None and self._store_index >= 0:
            self._store._native.mark_dirty_subtree(self._store_index)
            return
        self._dirty = True

    def apply_physics_state(
        self,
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
        """Write local+world without full dirty cascade (physics post-step)."""
        if self._store is not None and self._store_index >= 0:
            self._store._native.apply_physics_state(
                self._store_index,
                local_pos,
                local_rot,
                world_pos,
                world_rot,
                previous_world_pos,
                previous_world_rot,
                previous_world_scale,
                world_scale,
            )
            return
        self._local.position = (float(local_pos[0]), float(local_pos[1]))
        self._local.rotation = float(local_rot)
        self._world.position = (float(world_pos[0]), float(world_pos[1]))
        self._world.rotation = float(world_rot)
        if world_scale is not None:
            self._world.scale = (float(world_scale[0]), float(world_scale[1]))
        self._previous_world.position = (
            float(previous_world_pos[0]),
            float(previous_world_pos[1]),
        )
        self._previous_world.rotation = float(previous_world_rot)
        if previous_world_scale is not None:
            self._previous_world.scale = (
                float(previous_world_scale[0]),
                float(previous_world_scale[1]),
            )
        else:
            self._previous_world.scale = self._world.scale
        self._dirty = False

    def recalc_world(self, parent_world: Transform2D | None) -> None:
        """Computes the new world transform and stores the previous world snapshot
        for interpolation.

        IMPORTANT: This is the function that MOVES the state forward in time.

        Workflow:
            1. Save the PREVIOUS world (for interpolation):
                previous_world = world (copy)
            2. Compute the CURRENT world: world = local.combine(parent_world)
            3. Clear the dirty flag: dirty = False

        Result:
            - previous_world: position from the LAST frame
            - world: position for the CURRENT frame
            - Both values are used in lerp_world(alpha) for smooth rendering

        Args:
            parent_world: The parent node's world transform, or None if top-level.
                         If None, world = local (no parent influence).

        Timeline:
            Physics Update 1: recalc_world(parent) → prev=(0,0), world=(10,10)
            Physics Update 2: recalc_world(parent) → prev=(10,10), world=(20,20)
            Physics Update 3: recalc_world(parent) → prev=(20,20), world=(30,30)
        """
        self.previous_world.set_from(self.world)
        if parent_world is None:
            self.world.set_from(self.local)
        else:
            self.local.combine(parent_world, out=self.world)
        self.dirty = False

    def reset_interpolation(self) -> None:
        """Aligns previous_world with world so there is no interpolation jitter on
        this frame.
        Called on teleport or when an entity has just been spawned.
        """
        if self._store is not None and self._store_index >= 0:
            self._store._native.reset_interpolation(self._store_index)
            return
        self._previous_world.set_from(self._world)

    def lerp_world(self, alpha: float) -> Transform2D:
        """Linearly interpolates from previous_world to world with alpha in the
        range 0.0 to 1.0.

        THIS IS WHAT POWERS SMOOTH RENDERING!

        Concept:
            Do not render the object at its world position directly.
            Interpolate between the previous position (previous_world) and the
            current position (world). Use alpha to decide how far between the
            two we are.

        Formula:
            result = previous + (current - previous) * alpha
                   = previous * (1 - alpha) + current * alpha

        Example:
            previous_world.position = (0, 0)    # last frame's position
            world.position = (100, 100)         # current frame's position

            lerp_world(0.0) → render at (0, 0)      [just updated]
            lerp_world(0.25) → render at (25, 25)   [25% of the way]
            lerp_world(0.5) → render at (50, 50)    [50% of the way]
            lerp_world(0.75) → render at (75, 75)   [75% of the way]
            lerp_world(1.0) → render at (100, 100)  [nearly the next update]

        Result: motion looks smooth even when the physics update rate < render rate!

        Args:
            alpha: Interpolation parameter [0.0, 1.0].
                0.0 = render at previous_world (fresh update)
                1.0 = render at world (old, stale)

        Returns:
            A Transform2D representing the interpolated world position.
            This is the one that must be used for rendering this frame.
        """
        if self._store is not None and self._store_index >= 0:
            pos, rot, scale = self._store._native.lerp_world(
                self._store_index, float(alpha)
            )
            return Transform2D(position=pos, rotation=rot, scale=scale)
        # Fast path alpha >= 1.0: result is identical to world — skip the 6
        # lerp calls + tuple arithmetic (the hot render traversal path
        # calls this per sprite per frame with alpha=1.0).
        world = self._world
        if alpha >= 1.0:
            return Transform2D(
                position=world.position,
                rotation=world.rotation,
                scale=world.scale,
            )
        previous = self._previous_world
        return Transform2D(
            position=(
                lerp(previous.position[0], world.position[0], alpha),
                lerp(previous.position[1], world.position[1], alpha),
            ),
            rotation=lerp(previous.rotation, world.rotation, alpha),
            scale=(
                lerp(previous.scale[0], world.scale[0], alpha),
                lerp(previous.scale[1], world.scale[1], alpha),
            ),
        )
