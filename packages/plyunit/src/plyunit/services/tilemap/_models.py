"""Dataclass runtime models for the tilemap service."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ._types import (
    GID,
    BakedPhysicsChunk,
    ChunkKey,
    LayerID,
    TilePhysicsData,
)

if TYPE_CHECKING:
    from .schemas import LayerMeta, ObjectData


@dataclass
class MapSettingsRT:
    """Fundamental map configuration (runtime, typed)."""

    tile_size: tuple[int, int] = (16, 16)
    chunk_size: int = 16
    encoding: str = "csv"
    background_color: tuple[int, int, int, int] = (0, 0, 0, 255)


@dataclass
class TilesetRuntime:
    """A single tileset entry at runtime — key = GID."""

    gid: GID
    asset_id: str | None = None
    physics: TilePhysicsData | None = None


@dataclass
class ChunkRT:
    """Runtime data for a single chunk."""

    chunk_x: int = 0
    chunk_y: int = 0
    gid_arrays: dict[LayerID, list[GID]] = field(default_factory=dict)
    baked_physics: dict[LayerID, BakedPhysicsChunk] = field(default_factory=dict)
    encoding: str | None = None
    raw_layers: dict[LayerID, str | list[int]] = field(default_factory=dict)
    decoded: bool = False


@dataclass
class MapConfig:
    """A map parsed into strongly-typed objects."""

    version: str = "1"
    map_type: str = "orthogonal"
    settings: MapSettingsRT = field(default_factory=MapSettingsRT)
    tilesets: dict[GID, TilesetRuntime] = field(default_factory=dict)
    layers: dict[LayerID, LayerMeta] = field(default_factory=dict)
    objects: list[ObjectData] = field(default_factory=list)
    chunks: dict[ChunkKey, ChunkRT] = field(default_factory=dict)
    raw: dict = field(default_factory=dict, repr=False, compare=False)


