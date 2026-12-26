"""Base types and shape definitions for the plyunit physics engine.

Contains AABB, BodyType, CollisionFilter, CollisionInfo, the physics
collision shapes, and the backend-agnostic service data types (StaticBody,
PhysicsStepProfile, PhysicsBodyCreateInfo). This module is pure (does not
depend on any physics backend) so it can be used by core/engine modules
without violating purity.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from enum import Enum, IntEnum
from typing import Any, NewType

from .exceptions import PhysicsValidationError

_static_id_counter = itertools.count(1)

__all__ = (
    "AABB",
    "BodyType",
    "BoxShape",
    "CircleShape",
    "CollisionFilter",
    "CollisionInfo",
    "CombineRule",
    "JointHandle",
    "KinematicCollision",
    "PhysicsBodyCreateInfo",
    "PhysicsHandle",
    "PhysicsShape",
    "PhysicsStepProfile",
    "PolygonShape",
    "SegmentShape",
    "ShapeCastHit",
    "StaticBody",
)


class CombineRule(IntEnum):
    """Rule for combining friction or restitution between two colliding shapes."""

    AVERAGE = 0
    MIN = 1
    MAX = 2
    MULTIPLY = 3
    CLAMPED_SUM = 4
    GEOMETRIC_MEAN = 5


class BodyType(Enum):
    """Physics body types supported by the engine.

    Attributes:
        DYNAMIC: Affected by forces and collisions (player, enemy, projectile).
        KINEMATIC: Moves via script but is not affected by forces
            (moving platform, conveyor).
        STATIC: Immovable, never moves (walls, floors).
    """

    DYNAMIC = "dynamic"
    KINEMATIC = "kinematic"
    STATIC = "static"


PhysicsHandle = NewType("PhysicsHandle", int)
"""Opaque handle to a physics body or area managed by the physics backend."""

JointHandle = NewType("JointHandle", int)
"""Opaque handle to a physics joint managed by the physics backend."""


@dataclass(slots=True)
class ShapeCastHit:
    """Single hit returned by :meth:`Physics.shape_cast`."""

    collider: Any
    fraction: float
    point: tuple[float, float]
    normal: tuple[float, float]


@dataclass(slots=True)
class KinematicCollision:
    """Collision report returned by :meth:`PhysicsBody.move_and_collide`."""

    collider: Any
    position: tuple[float, float]
    normal: tuple[float, float]
    travel: tuple[float, float]
    remainder: tuple[float, float]


@dataclass(slots=True)
class AABB:
    """Axis-Aligned Bounding Box for spatial queries.

    Attributes:
        min_x: Left edge.
        min_y: Top edge.
        max_x: Right edge.
        max_y: Bottom edge.
    """

    min_x: float
    min_y: float
    max_x: float
    max_y: float

    @property
    def width(self) -> float:
        """Width of the box."""
        return self.max_x - self.min_x

    @property
    def height(self) -> float:
        """Height of the box."""
        return self.max_y - self.min_y

    @property
    def center(self) -> tuple[float, float]:
        """Center point of the box as ``(x, y)``."""
        return (
            (self.min_x + self.max_x) * 0.5,
            (self.min_y + self.max_y) * 0.5,
        )

    def contains_point(self, x: float, y: float) -> bool:
        """Checks whether the point ``(x, y)`` lies inside the box (edges inclusive).

        Args:
            x: X coordinate of the point.
            y: Y coordinate of the point.

        Returns:
            True if the point is inside or on the boundary of the box.
        """
        return self.min_x <= x <= self.max_x and self.min_y <= y <= self.max_y

    def intersects(self, other: AABB) -> bool:
        """Checks whether this box overlaps ``other``.

        Args:
            other: The box to test against.

        Returns:
            True if the two boxes overlap (touching edges count as overlap).
        """
        return not (
            other.max_x < self.min_x
            or other.min_x > self.max_x
            or other.max_y < self.min_y
            or other.min_y > self.max_y
        )

    def merge(self, other: AABB) -> AABB:
        """Merges two AABBs into the smallest AABB that encloses both.

        Args:
            other: The box to merge with.

        Returns:
            A new AABB covering both boxes.
        """
        return AABB(
            min(self.min_x, other.min_x),
            min(self.min_y, other.min_y),
            max(self.max_x, other.max_x),
            max(self.max_y, other.max_y),
        )

    def expand(self, margin: float) -> AABB:
        """Expands the AABB by ``margin`` in every direction.

        Args:
            margin: Amount to push each edge outward by.

        Returns:
            A new, larger AABB.
        """
        return AABB(
            self.min_x - margin,
            self.min_y - margin,
            self.max_x + margin,
            self.max_y + margin,
        )


@dataclass(slots=True)
class CollisionFilter:
    """Collision filter using bitmasks — identical to Godot.

    A collision occurs when:
        ``(A.layer & B.mask) != 0 OR (B.layer & A.mask) != 0``

    Attributes:
        layer: 32-bit bitmask — "I am in these layers".
            Default ``1`` (first bit set).
        mask: 32-bit bitmask — "I want to detect these layers".
            Default ``0xFFFFFFFF`` (all layers enabled).
        group: Collision group — objects in the same group
            never collide with each other. Default ``0`` (no group).
    """

    layer: int = 1
    mask: int = 0xFFFFFFFF
    group: int = 0

    def __post_init__(self) -> None:
        if not 0 <= self.group <= 65535:
            raise PhysicsValidationError(
                f"CollisionFilter group must be in [0, 65535], got {self.group}"
            )

    @staticmethod
    def _bit_mask(bit: int) -> int:
        if not 0 <= bit <= 31:
            raise ValueError("bit must be 0-31")
        return 1 << bit

    def set_layer_bit(self, bit: int, enabled: bool = True) -> None:
        """Sets a specific bit in the layer (0-31).

        Args:
            bit: Bit index to modify.
            enabled: True to set the bit, False to clear it.

        Raises:
            ValueError: If ``bit`` is outside the range 0-31.
        """
        m = self._bit_mask(bit)
        self.layer = (self.layer | m) if enabled else (self.layer & ~m)

    def get_layer_bit(self, bit: int) -> bool:
        """Returns whether a specific bit is set in the layer (0-31).

        Args:
            bit: Bit index to check.

        Returns:
            True if the bit is set.

        Raises:
            ValueError: If ``bit`` is outside the range 0-31.
        """
        return bool(self.layer & self._bit_mask(bit))

    def set_mask_bit(self, bit: int, enabled: bool = True) -> None:
        """Sets a specific bit in the mask (0-31).

        Args:
            bit: Bit index to modify.
            enabled: True to set the bit, False to clear it.

        Raises:
            ValueError: If ``bit`` is outside the range 0-31.
        """
        m = self._bit_mask(bit)
        self.mask = (self.mask | m) if enabled else (self.mask & ~m)

    def get_mask_bit(self, bit: int) -> bool:
        """Returns whether a specific bit is set in the mask (0-31).

        Args:
            bit: Bit index to check.

        Returns:
            True if the bit is set.

        Raises:
            ValueError: If ``bit`` is outside the range 0-31.
        """
        return bool(self.mask & self._bit_mask(bit))

    def can_collide_with(self, other: CollisionFilter) -> bool:
        """Checks whether two filters can collide with each other.

        Objects in the same non-zero ``group`` never collide. Otherwise,
        collision occurs when either filter's layer intersects the other's mask.

        Args:
            other: The other object's filter.

        Returns:
            True if the two filters can collide.
        """
        if not 0 <= self.group <= 65535:
            raise PhysicsValidationError(
                f"CollisionFilter group must be in [0, 65535], got {self.group}"
            )
        if not 0 <= other.group <= 65535:
            raise PhysicsValidationError(
                f"CollisionFilter group must be in [0, 65535], got {other.group}"
            )
        if self.group != 0 and self.group == other.group:
            return False
        return bool((self.layer & other.mask) or (other.layer & self.mask))


@dataclass
class CollisionInfo:
    """Information about a collision that occurred.

    Attributes:
        other: The other object involved in the collision.
        normal: Collision normal vector (from self toward other).
        points: List of contact points.
        total_impulse: Total impulse applied.
    """

    other: Any = None
    normal: tuple[float, float] = (0.0, 0.0)
    points: list[tuple[float, float]] = field(default_factory=list)
    total_impulse: float = 0.0


@dataclass(kw_only=True)
class PhysicsShape:
    """Base class for physics collision shapes.

    Attributes:
        offset: Position offset of the shape relative to the body center.
        filter: Collision filter (layer/mask) specific to this shape.
            If None, the parent body's filter is used.
        is_sensor: If True, the shape only detects overlaps without a
            physical collision response (trigger zone).
        friction: Surface friction coefficient (0.0 = slippery, 1.0 = rough).
        elasticity: Bounciness coefficient (0.0 = no bounce, 1.0 = perfect bounce).
    """

    offset: tuple[float, float] = (0.0, 0.0)
    filter: CollisionFilter | None = None
    is_sensor: bool = False
    friction: float
    elasticity: float = 0.0
    friction_combine: CombineRule = CombineRule.AVERAGE
    elasticity_combine: CombineRule = CombineRule.AVERAGE


@dataclass(kw_only=True)
class CircleShape(PhysicsShape):
    """Circle collision shape.

    Attributes:
        radius: Circle radius.
    """

    radius: float


@dataclass(kw_only=True)
class BoxShape(PhysicsShape):
    """Rectangle collision shape.

    Attributes:
        width: Rectangle width.
        height: Rectangle height.
        radius: Corner radius for a rounded rectangle (0 = sharp corners).
    """

    width: float
    height: float
    radius: float = 0.0


@dataclass(kw_only=True)
class SegmentShape(PhysicsShape):
    """Segment (line) collision shape — from point A to point B, body-relative.

    Attributes:
        a: Start point relative to the body center.
        b: End point relative to the body center.
        radius: Segment thickness (capsule radius).
    """

    a: tuple[float, float] = (0.0, 0.0)
    b: tuple[float, float]
    radius: float


@dataclass(kw_only=True)
class PolygonShape(PhysicsShape):
    """Convex polygon collision shape.

    Vertices must form a simple convex polygon (CW winding is normalized to
    CCW). Duplicate-degenerate, collinear, concave, and self-intersecting
    polygons raise ``PhysicsValidationError``; compose separate convex shapes
    for concave geometry.

    Attributes:
        vertices: List of polygon points relative to the body center.
            At least 3 distinct non-collinear vertices.
    """

    vertices: list[tuple[float, float]] = field(default_factory=list)


@dataclass
class StaticBody:
    """Static body representation (tile, wall, tree) — NOT a NodeUnit.

    Pure data: native backend objects are tracked by the backend itself
    (keyed by ``id``), never stored on this class.

    Usage example::

        static = StaticBody(
            position=(100, 200),
            shapes=[BoxShape(width=32, height=32)],
        )
        physics.add_static(static)

    Attributes:
        position: World position (x, y).
        shapes: The list of collision shapes that make up this body.
        filter: The default collision filter for all shapes.
        user_data: Custom data that can be attached by the user.
        id: Unique auto-generated ID.
    """

    position: tuple[float, float] = (0.0, 0.0)
    shapes: list[PhysicsShape] = field(default_factory=list)
    filter: CollisionFilter = field(default_factory=CollisionFilter)
    is_one_way: bool = False
    user_data: Any = None
    id: int = field(default_factory=lambda: next(_static_id_counter))


@dataclass(slots=True)
class PhysicsStepProfile:
    """Profiling statistics for a single physics ``step``."""

    pre_sync_ms: float = 0.0
    backend_step_ms: float = 0.0
    post_sync_ms: float = 0.0
    collision_dispatch_ms: float = 0.0
    active_body_count: int = 0
    sleeping_body_count: int = 0
    shape_count: int = 0
    arbiter_count: int = 0

    def as_dict(self) -> dict[str, float]:
        """Convert the profile to a dict (for logging or telemetry)."""
        return {
            "pre_sync_ms": self.pre_sync_ms,
            "backend_step_ms": self.backend_step_ms,
            "post_sync_ms": self.post_sync_ms,
            "collision_dispatch_ms": self.collision_dispatch_ms,
            "active_body_count": float(self.active_body_count),
            "sleeping_body_count": float(self.sleeping_body_count),
            "shape_count": float(self.shape_count),
            "arbiter_count": float(self.arbiter_count),
        }


@dataclass(slots=True)
class PhysicsBodyCreateInfo:
    """Constructor parameters for batch body creation."""

    position: tuple[float, float] = (0.0, 0.0)
    rotation: float = 0.0
    body_type: BodyType = BodyType.DYNAMIC
    shapes: list[PhysicsShape] = field(default_factory=list)
    mass: float = 1.0
    filter: CollisionFilter | None = None
    fixed_rotation: bool = False
    gravity_scale: float = 1.0
    linear_damping: float = 0.0
    angular_damping: float = 0.0
    is_one_way: bool = False
    user_data: Any = None
