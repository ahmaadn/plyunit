"""Tilemap service — data structures, autotiling, mesher, physics baking,
and TileMapNode."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from ._autotile import AutotileProcessor
    from ._constants import DEFAULT_RENDER_MODE, MAP_TYPE_ORTHOGONAL
    from ._node import TileMapNode
    from ._physics_bridge import TileMapPhysicsBridge
    from ._types import (
        GID,
        BakedPhysicsChunk,
        BakedStaticBody,
        ChunkKey,
        LayerID,
        PhysicsBoxShape,
        PhysicsCircleShape,
        PhysicsPolygonShape,
        PhysicsShape,
        RenderMode,
        TilePhysicsData,
    )
    from ._utils import (
        decode_array,
        decode_base64_zlib,
        decode_csv,
        encode_array,
        encode_base64_zlib,
        encode_csv,
    )
    from .exceptions import TileEncodingError, TileMapError, TileMapShapeError
    from .schemas import (
        ChunkData,
        ChunkRT,
        LayerMeta,
        MapConfig,
        MapConfigData,
        MapSettings,
        MapSettingsRT,
        ObjectData,
        TilesetEntry,
        TilesetRuntime,
        load_map_file,
        parse_map_config,
    )

__all__ = (
    "DEFAULT_RENDER_MODE",
    "GID",
    "MAP_TYPE_ORTHOGONAL",
    "AutotileProcessor",
    "BakedPhysicsChunk",
    "BakedStaticBody",
    "ChunkData",
    "ChunkKey",
    "ChunkRT",
    "LayerID",
    "LayerMeta",
    "MapConfig",
    "MapConfigData",
    "MapSettings",
    "MapSettingsRT",
    "ObjectData",
    "PhysicsBoxShape",
    "PhysicsCircleShape",
    "PhysicsPolygonShape",
    "PhysicsShape",
    "RenderMode",
    "TileEncodingError",
    "TileMapError",
    "TileMapNode",
    "TileMapPhysicsBridge",
    "TileMapShapeError",
    "TilePhysicsData",
    "TilesetEntry",
    "TilesetRuntime",
    "decode_array",
    "decode_base64_zlib",
    "decode_csv",
    "encode_array",
    "encode_base64_zlib",
    "encode_csv",
    "load_map_file",
    "parse_map_config",
)

__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "DEFAULT_RENDER_MODE": "plyunit.services.tilemap._constants",
        "MAP_TYPE_ORTHOGONAL": "plyunit.services.tilemap._constants",
        "AutotileProcessor": "plyunit.services.tilemap._autotile",
        "TileMapPhysicsBridge": "plyunit.services.tilemap._physics_bridge",
        "TileMapNode": "plyunit.services.tilemap._node",
        "TileMapError": "plyunit.services.tilemap.exceptions",
        "TileEncodingError": "plyunit.services.tilemap.exceptions",
        "TileMapShapeError": "plyunit.services.tilemap.exceptions",
        "GID": "plyunit.services.tilemap._types",
        "LayerID": "plyunit.services.tilemap._types",
        "ChunkKey": "plyunit.services.tilemap._types",
        "RenderMode": "plyunit.services.tilemap._types",
        "PhysicsBoxShape": "plyunit.services.tilemap._types",
        "PhysicsCircleShape": "plyunit.services.tilemap._types",
        "PhysicsPolygonShape": "plyunit.services.tilemap._types",
        "PhysicsShape": "plyunit.services.tilemap._types",
        "TilePhysicsData": "plyunit.services.tilemap._types",
        "BakedStaticBody": "plyunit.services.tilemap._types",
        "BakedPhysicsChunk": "plyunit.services.tilemap._types",
        "ChunkData": "plyunit.services.tilemap.schemas",
        "ChunkRT": "plyunit.services.tilemap._models",
        "LayerMeta": "plyunit.services.tilemap.schemas",
        "MapConfig": "plyunit.services.tilemap._models",
        "MapConfigData": "plyunit.services.tilemap.schemas",
        "MapSettings": "plyunit.services.tilemap.schemas",
        "MapSettingsRT": "plyunit.services.tilemap._models",
        "ObjectData": "plyunit.services.tilemap.schemas",
        "TilesetEntry": "plyunit.services.tilemap.schemas",
        "TilesetRuntime": "plyunit.services.tilemap._models",
        "load_map_file": "plyunit.services.tilemap.schemas",
        "parse_map_config": "plyunit.services.tilemap.schemas",
        "decode_array": "plyunit.services.tilemap._utils",
        "decode_base64_zlib": "plyunit.services.tilemap._utils",
        "decode_csv": "plyunit.services.tilemap._utils",
        "encode_array": "plyunit.services.tilemap._utils",
        "encode_base64_zlib": "plyunit.services.tilemap._utils",
        "encode_csv": "plyunit.services.tilemap._utils",
    },
    global_dict=globals(),
    all_exports=__all__,
)
