"""Schemas and loaders for the tilemap service."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import TypedDict

from ._models import ChunkRT, MapConfig, MapSettingsRT, TilesetRuntime
from ._types import (
    GID,
    BakedPhysicsChunk,
    ChunkKey,
    LayerID,
    RenderMode,
    TilePhysicsData,
)

logger = logging.getLogger(__name__)


class TilesetEntry(TypedDict, total=False):
    """A single tileset entry — maps a GID to an asset and physics data."""

    gid: int
    asset_id: str
    physics: TilePhysicsData


class LayerMeta(TypedDict, total=False):
    """Metadata for a layer."""

    name: str
    visible: bool
    opacity: float
    z_offset: int
    physics_enabled: bool
    y_sort_enabled: bool
    render_mode: RenderMode


class ChunkData(TypedDict, total=False):
    """Data for a single map chunk."""

    chunk_x: int
    chunk_y: int
    layers: dict[LayerID, str | list[int]]
    baked_physics: dict[LayerID, BakedPhysicsChunk]
    encoding: str


class ObjectData(TypedDict, total=False):
    """Custom object instantiation data within a map."""

    type: str
    world_x: float
    world_y: float
    properties: dict[str, object]


class MapSettings(TypedDict, total=False):
    """Fundamental map configuration."""

    tile_size: list[int]
    chunk_size: int
    encoding: str
    background_color: list[int]


class MapConfigData(TypedDict, total=False):
    """Full structure of a JSON map file."""

    version: str
    map_type: str
    settings: MapSettings
    tilesets: dict[str, TilesetEntry]
    layers: dict[LayerID, LayerMeta]
    objects: list[ObjectData]
    chunks: dict[ChunkKey, ChunkData]


def parse_map_config(raw: dict) -> MapConfig:
    """Parse a raw JSON dict into a :class:`MapConfig`."""
    settings_raw = raw.get("settings", {})
    ts = settings_raw.get("tile_size", [16, 16])
    tile_size = (int(ts[0]), int(ts[1])) if len(ts) >= 2 else (16, 16)
    bg = settings_raw.get("background_color", [0, 0, 0, 255])
    settings = MapSettingsRT(
        tile_size=tile_size,
        chunk_size=int(settings_raw.get("chunk_size", 16)),
        encoding=settings_raw.get("encoding", "csv"),
        background_color=(
            int(bg[0]),
            int(bg[1]),
            int(bg[2]),
            int(bg[3]),
        )
        if len(bg) >= 4
        else (0, 0, 0, 255),
    )

    tilesets: dict[GID, TilesetRuntime] = {}
    for entry in raw.get("tilesets", {}).values():
        gid = entry.get("gid")
        if gid is None:
            continue
        tilesets[gid] = TilesetRuntime(
            gid=gid,
            asset_id=entry.get("asset_id"),
            physics=entry.get("physics"),
        )

    chunks: dict[ChunkKey, ChunkRT] = {}
    for key, cd in raw.get("chunks", {}).items():
        chunks[key] = ChunkRT(
            chunk_x=int(cd.get("chunk_x", 0)),
            chunk_y=int(cd.get("chunk_y", 0)),
            encoding=cd.get("encoding"),
            baked_physics=dict(cd.get("baked_physics", {})),
            raw_layers=dict(cd.get("layers", {})),
        )

    map_type = raw.get("map_type", "orthogonal")
    if map_type != "orthogonal":
        logger.debug(
            "map_type %r is not supported — normalized to orthogonal.",
            map_type,
        )
        map_type = "orthogonal"

    return MapConfig(
        version=str(raw.get("version", "1")),
        map_type=map_type,
        settings=settings,
        tilesets=tilesets,
        layers=dict(raw.get("layers", {})),
        objects=list(raw.get("objects", [])),
        chunks=chunks,
        raw=raw,
    )


def load_map_file(config_path: str | Path) -> MapConfig:
    """Load a map JSON file from the filesystem into a :class:`MapConfig`."""
    path = Path(config_path)
    with open(path, encoding="utf-8") as f:
        raw: dict = json.load(f)
    return parse_map_config(raw)
