"""Internal and shared type definitions for the tilemap service."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, TypedDict

if TYPE_CHECKING:
    from plyunit.handler import Texture2D

type GID = int
"""Global Tile ID. The value ``0`` represents an empty tile."""

type LayerID = str
"""Layer ID as a string (e.g. ``"1"``, ``"2"``)."""

type ChunkKey = str
"""Chunk key formatted as ``"cx,cy"``, e.g.: ``"0,0"``, ``"-1,2"``."""

type Rect = tuple[float, float, float, float]
"""A rectangle ``(x, y, w, h)``."""

type Vec2 = tuple[float, float]
"""A 2D vector ``(x, y)``."""

PhysicsShapeKind = Literal["box", "polygon", "circle", "none"]
"""Literal of supported collision shape kinds."""

RenderMode = Literal["auto", "baked", "tiles"]
"""Literal of layer render modes: ``"auto"`` (default), ``"baked"`` (RT per
chunk), ``"tiles"`` (per-tile)."""


class PhysicsBoxShape(TypedDict):
    """Box (AABB) collision shape."""

    kind: Literal["box"]
    offset: Vec2
    size: Vec2


class PhysicsPolygonShape(TypedDict):
    """Convex polygon collision shape."""

    kind: Literal["polygon"]
    vertices: list[Vec2]


class PhysicsCircleShape(TypedDict):
    """Circle collision shape."""

    kind: Literal["circle"]
    offset: Vec2
    radius: float


type PhysicsShape = PhysicsBoxShape | PhysicsPolygonShape | PhysicsCircleShape
"""Union of all physics shape kinds used by the runtime."""


class TilePhysicsData(TypedDict, total=False):
    """Pre-baked physics data for a single tile type (per GID)."""

    layer: int
    mask: int
    shape: PhysicsShape
    is_one_way: bool
    friction: float
    restitution: float


class BakedStaticBody(TypedDict):
    """A single static body merged from several adjacent tiles."""

    shape: PhysicsShape
    world_pos: Vec2
    physics_layer: int
    physics_mask: int
    is_one_way: bool
    friction: float
    restitution: float


class BakedPhysicsChunk(TypedDict):
    """A collection of merged static bodies for a single chunk."""

    bodies: list[BakedStaticBody]


class _GidEntry:
    """Cache a GID's borrowed texture handle and tile geometry."""

    __slots__ = ("asset_id", "oversized", "source_rect", "texture")

    def __init__(
        self,
        texture: Texture2D,
        source_rect: tuple[float, float, float, float],
        asset_id: str,
        oversized: bool = False,
    ) -> None:
        """Initialize a GID cache entry."""
        self.texture = texture
        self.source_rect = source_rect
        self.asset_id = asset_id
        self.oversized = oversized
