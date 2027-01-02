"""Pure-Python tilemap document model mirroring ``plyunit.nodes.tilemap`` schemas.

This module intentionally does NOT import ``plyunit`` so ``scripts/core`` stays
dependency-free and testable headless. Encoding, decoding, schema validation,
and physics baking live in ``scripts/services/map_io_service.py``.
"""

from __future__ import annotations

import copy
import math
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from scripts.core import limits
from scripts.core.models.color import ColorU8
from scripts.core.models.document import Document, DocumentKind
from scripts.core.models.metadatas.map import MAP_ASSETS_THUMB_DEFAULT, GridToggles
from scripts.core.models.project import MapDefaults

__all__ = (
    "DEFAULT_FLOOD_FILL_LIMIT",
    "ChunkModel",
    "GidOptimizationPlan",
    "LayerMetaModel",
    "MapDocument",
    "MapObjectModel",
    "MapSettingsModel",
    "MapTool",
    "PhysicsShapeKind",
    "RenderMode",
    "TilePhysicsModel",
    "TilesetEntryModel",
    "build_gid_optimization_plan",
    "chunk_key",
    "default_box_shape",
    "default_circle_shape",
    "default_polygon_shape",
    "flood_fill_cells",
    "layer_sort_key",
    "rect_cells",
)

MapTool = Literal[
    "paint",
    "erase",
    "fill",
    "rect",
    "eyedropper",
    "select_tiles",
    "select_object",
]
RenderMode = Literal["auto", "baked", "tiles"]
PhysicsShapeKind = Literal["box", "circle", "polygon"]

DEFAULT_FLOOD_FILL_LIMIT = 4096


def chunk_key(cx: int, cy: int) -> str:
    """Format chunk coordinates as ``"cx,cy"``."""
    return f"{cx},{cy}"


def layer_sort_key(layer_id: str) -> tuple[int, str]:
    """Match ``TileMapNode`` natural numeric layer sorting; non-numeric last."""
    try:
        return (0, f"{int(layer_id):08d}")
    except ValueError:
        return (1, layer_id)


def default_box_shape(tile_w: int, tile_h: int) -> dict[str, Any]:
    """Return an explicit full-tile box shape dict."""
    return {
        "kind": "box",
        "offset": [0.0, 0.0],
        "size": [float(max(1, tile_w)), float(max(1, tile_h))],
    }


def default_circle_shape(tile_w: int, tile_h: int) -> dict[str, Any]:
    """Return an explicit centered circle shape dict."""
    tw = float(max(1, tile_w))
    th = float(max(1, tile_h))
    return {
        "kind": "circle",
        "offset": [tw / 2.0, th / 2.0],
        "radius": min(tw, th) / 2.0,
    }


def default_polygon_shape(tile_w: int, tile_h: int) -> dict[str, Any]:
    """Return an explicit convex triangle polygon shape dict."""
    tw = float(max(1, tile_w))
    th = float(max(1, tile_h))
    return {
        "kind": "polygon",
        "vertices": [[0.0, th], [tw / 2.0, 0.0], [tw, th]],
    }


def normalize_shape(
    shape: dict[str, Any] | None, tile_w: int, tile_h: int
) -> dict[str, Any]:
    """Ensure a physics shape dict is always explicit and cleanly copied."""
    if not isinstance(shape, dict):
        return default_box_shape(tile_w, tile_h)
    kind = shape.get("kind")
    if kind == "circle":
        offset = shape.get("offset", (tile_w / 2.0, tile_h / 2.0))
        return {
            "kind": "circle",
            "offset": [float(offset[0]), float(offset[1])],
            "radius": max(0.5, float(shape.get("radius", min(tile_w, tile_h) / 2.0))),
        }
    if kind == "polygon":
        raw_verts = shape.get("vertices", [])
        verts = [[float(v[0]), float(v[1])] for v in raw_verts if len(v) >= 2]
        if len(verts) < 3:
            return default_polygon_shape(tile_w, tile_h)
        return {"kind": "polygon", "vertices": verts}
    offset = shape.get("offset", (0.0, 0.0))
    size = shape.get("size", (float(tile_w), float(tile_h)))
    return {
        "kind": "box",
        "offset": [float(offset[0]), float(offset[1])],
        "size": [max(0.5, float(size[0])), max(0.5, float(size[1]))],
    }


@dataclass(slots=True)
class TilePhysicsModel:
    """Per-GID physics configuration matching ``TilePhysicsData``."""

    layer: int = 1
    mask: int = 0xFFFF
    shape: dict[str, Any] = field(default_factory=lambda: default_box_shape(16, 16))
    is_one_way: bool = False
    friction: float = 0.5
    restitution: float = 0.0

    def clone(self) -> TilePhysicsModel:
        return TilePhysicsModel(
            layer=self.layer,
            mask=self.mask,
            shape=copy.deepcopy(self.shape),
            is_one_way=self.is_one_way,
            friction=float(self.friction),
            restitution=float(self.restitution),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "layer": self.layer,
            "mask": self.mask,
            "shape": copy.deepcopy(self.shape),
            "is_one_way": self.is_one_way,
            "friction": float(self.friction),
            "restitution": float(self.restitution),
        }

    @classmethod
    def from_dict(
        cls, data: dict[str, Any], tile_w: int, tile_h: int
    ) -> TilePhysicsModel:
        return cls(
            layer=int(data.get("layer", 1)),
            mask=int(data.get("mask", 0xFFFF)),
            shape=normalize_shape(data.get("shape"), tile_w, tile_h),
            is_one_way=bool(data.get("is_one_way", False)),
            friction=float(data.get("friction", 0.5)),
            restitution=float(data.get("restitution", 0.0)),
        )


@dataclass(slots=True)
class TilesetEntryModel:
    """A single GID-to-asset entry matching ``TilesetEntry``."""

    gid: int
    asset_id: str
    physics: TilePhysicsModel | None = None

    def clone(self) -> TilesetEntryModel:
        return TilesetEntryModel(
            gid=self.gid,
            asset_id=self.asset_id,
            physics=self.physics.clone() if self.physics is not None else None,
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "gid": self.gid,
            "asset_id": self.asset_id,
        }
        if self.physics is not None:
            out["physics"] = self.physics.to_dict()
        return out


@dataclass(slots=True)
class LayerMetaModel:
    """Layer metadata matching ``LayerMeta``."""

    name: str
    visible: bool = True
    opacity: float = 1.0
    z_offset: int = 0
    physics_enabled: bool = True
    y_sort_enabled: bool = False
    render_mode: RenderMode = "tiles"

    def clone(self) -> LayerMetaModel:
        return LayerMetaModel(
            name=self.name,
            visible=self.visible,
            opacity=max(0.0, min(1.0, float(self.opacity))),
            z_offset=self.z_offset,
            physics_enabled=self.physics_enabled,
            y_sort_enabled=self.y_sort_enabled,
            render_mode=self.render_mode,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "visible": self.visible,
            "opacity": max(0.0, min(1.0, float(self.opacity))),
            "z_offset": self.z_offset,
            "physics_enabled": self.physics_enabled,
            "y_sort_enabled": self.y_sort_enabled,
            "render_mode": self.render_mode,
        }

    @classmethod
    def from_dict(cls, layer_id: str, data: dict[str, Any]) -> LayerMetaModel:
        raw_mode = str(data.get("render_mode", "tiles"))
        render_mode: RenderMode
        if raw_mode == "baked":
            render_mode = "baked"
        elif raw_mode == "auto":
            render_mode = "auto"
        else:
            render_mode = "tiles"
        return cls(
            name=str(data.get("name", f"Layer {layer_id}")),
            visible=bool(data.get("visible", True)),
            opacity=max(0.0, min(1.0, float(data.get("opacity", 1.0)))),
            z_offset=int(data.get("z_offset", 0)),
            physics_enabled=bool(data.get("physics_enabled", True)),
            y_sort_enabled=bool(data.get("y_sort_enabled", False)),
            render_mode=render_mode,
        )


@dataclass(slots=True)
class MapObjectModel:
    """Object instance matching ``ObjectData``."""

    type: str = "object"
    world_x: float = 0.0
    world_y: float = 0.0
    properties: dict[str, object] = field(default_factory=dict)

    def clone(self) -> MapObjectModel:
        return MapObjectModel(
            type=self.type,
            world_x=float(self.world_x),
            world_y=float(self.world_y),
            properties=copy.deepcopy(self.properties),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.type,
            "world_x": float(self.world_x),
            "world_y": float(self.world_y),
            "properties": copy.deepcopy(self.properties),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MapObjectModel:
        props = data.get("properties")
        return cls(
            type=str(data.get("type", "object")),
            world_x=float(data.get("world_x", 0.0)),
            world_y=float(data.get("world_y", 0.0)),
            properties=copy.deepcopy(props) if isinstance(props, dict) else {},
        )


@dataclass(slots=True)
class ChunkModel:
    """Decoded chunk matching ``ChunkData``."""

    chunk_x: int
    chunk_y: int
    encoding: str | None = None
    layers: dict[str, list[int]] = field(default_factory=dict)
    baked_physics: dict[str, dict[str, Any]] = field(default_factory=dict)

    def is_empty(self) -> bool:
        """True when every layer in this chunk contains only GID ``0``."""
        return all(not any(gid != 0 for gid in arr) for arr in self.layers.values())


@dataclass(slots=True)
class MapSettingsModel:
    """Map settings matching ``MapSettings``."""

    tile_size: tuple[int, int] = (limits.DEFAULT_TILE_SIZE, limits.DEFAULT_TILE_SIZE)
    chunk_size: int = limits.DEFAULT_CHUNK_SIZE
    encoding: str = limits.DEFAULT_ENCODING
    background_color: ColorU8 = (20, 20, 30, 255)

    def clone(self) -> MapSettingsModel:
        return MapSettingsModel(
            tile_size=(self.tile_size[0], self.tile_size[1]),
            chunk_size=max(1, self.chunk_size),
            encoding=self.encoding,
            background_color=(
                self.background_color[0],
                self.background_color[1],
                self.background_color[2],
                self.background_color[3],
            ),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "tile_size": [self.tile_size[0], self.tile_size[1]],
            "chunk_size": max(1, self.chunk_size),
            "encoding": self.encoding,
            "background_color": [
                self.background_color[0],
                self.background_color[1],
                self.background_color[2],
                self.background_color[3],
            ],
        }


def rect_cells(gx0: int, gy0: int, gx1: int, gy1: int) -> list[tuple[int, int]]:
    """Return inclusive grid cells spanning opposite corners."""
    min_x, max_x = (gx0, gx1) if gx0 <= gx1 else (gx1, gx0)
    min_y, max_y = (gy0, gy1) if gy0 <= gy1 else (gy1, gy0)
    return [
        (gx, gy) for gy in range(min_y, max_y + 1) for gx in range(min_x, max_x + 1)
    ]


def flood_fill_cells(
    doc: MapDocument,
    layer_id: str,
    start_gx: int,
    start_gy: int,
    new_gid: int,
    *,
    max_cells: int = DEFAULT_FLOOD_FILL_LIMIT,
) -> list[tuple[int, int]]:
    """Bounded 4-neighbor BFS flood fill clamped around existing chunk bounds."""
    target_gid = doc.get_tile(layer_id, start_gx, start_gy)
    if target_gid == new_gid:
        return []

    cs = max(1, doc.settings.chunk_size)
    if doc.chunks:
        min_cx = min(c.chunk_x for c in doc.chunks.values())
        max_cx = max(c.chunk_x for c in doc.chunks.values())
        min_cy = min(c.chunk_y for c in doc.chunks.values())
        max_cy = max(c.chunk_y for c in doc.chunks.values())
        min_gx = min_cx * cs
        max_gx = (max_cx + 1) * cs - 1
        min_gy = min_cy * cs
        max_gy = (max_cy + 1) * cs - 1
    else:
        min_gx = 0
        max_gx = cs - 1
        min_gy = 0
        max_gy = cs - 1

    # Always include the clicked cell's own chunk even outside populated bounds.
    start_cx = start_gx // cs
    start_cy = start_gy // cs
    min_gx = min(min_gx, start_cx * cs)
    max_gx = max(max_gx, (start_cx + 1) * cs - 1)
    min_gy = min(min_gy, start_cy * cs)
    max_gy = max(max_gy, (start_cy + 1) * cs - 1)

    if not (min_gx <= start_gx <= max_gx and min_gy <= start_gy <= max_gy):
        return []

    queue: deque[tuple[int, int]] = deque([(start_gx, start_gy)])
    visited: set[tuple[int, int]] = {(start_gx, start_gy)}
    filled: list[tuple[int, int]] = []

    while queue and len(filled) < max_cells:
        gx, gy = queue.popleft()
        filled.append((gx, gy))
        for nx, ny in ((gx + 1, gy), (gx - 1, gy), (gx, gy + 1), (gx, gy - 1)):
            if not (min_gx <= nx <= max_gx and min_gy <= ny <= max_gy):
                continue
            if (nx, ny) in visited:
                continue
            if doc.get_tile(layer_id, nx, ny) != target_gid:
                continue
            visited.add((nx, ny))
            queue.append((nx, ny))

    return filled


@dataclass(slots=True, kw_only=True)
class MapDocument(Document):
    """Editable tilemap document mirroring ``MapConfigData``."""

    file_path: Path | None = None
    version: str = limits.MAP_VERSION
    map_type: str = limits.DEFAULT_MAP_TYPE
    settings: MapSettingsModel = field(default_factory=MapSettingsModel)
    tilesets: dict[int, TilesetEntryModel] = field(default_factory=dict)
    layers: dict[str, LayerMetaModel] = field(default_factory=dict)
    objects: list[MapObjectModel] = field(default_factory=list)
    chunks: dict[str, ChunkModel] = field(default_factory=dict)

    # Transient editor state (never persisted to JSON)
    active_layer_id: str = limits.LAYER_BASE
    active_gid: int = 0
    pending_asset_id: str | None = None
    selected_object_indices: list[int] = field(default_factory=list)
    selected_tiles_rect: tuple[int, int, int, int] | None = None
    inspector_context: Literal["settings", "layer", "tile", "object"] = "settings"
    grid: GridToggles = field(default_factory=GridToggles)
    map_assets_visible: bool = True
    map_assets_thumb_size: float = MAP_ASSETS_THUMB_DEFAULT
    is_baking: bool = False
    revision: int = 0
    error_message: str | None = None

    # Internal derived caches & fine-grained dirty tracking (never persisted)
    _tile_count_rev: int = field(default=-1, init=False, repr=False, compare=False)
    _tile_count_cache: int = field(default=0, init=False, repr=False, compare=False)
    _bounds_key: tuple[int, int, int, int] | None = field(
        default=None, init=False, repr=False, compare=False
    )
    _bounds_cache: tuple[float, float, float, float] | None = field(
        default=None, init=False, repr=False, compare=False
    )
    _chunk_layer_revs: dict[str, dict[str, int]] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )
    visual_global_rev: int = field(default=0, init=False, repr=False, compare=False)

    @property
    def path(self) -> Path | None:
        return self.file_path

    @property
    def title(self) -> str:
        if self.file_path is not None:
            return self.file_path.name
        return "Untitled Map"

    def save(self, path: Path | None = None) -> Path:
        """Persist via ``DocumentService.save_map_sync`` / ``MapIOService``."""
        _ = path
        raise RuntimeError(
            "MapDocument must be saved via MapIOService / DocumentService "
            "so encoding and physics baking run through plyunit.nodes.tilemap."
        )

    def mark_dirty(self) -> None:
        self.is_dirty = True
        self.revision += 1

    def invalidate_caches(self) -> None:
        """Invalidate derived tile-count and world-bounds caches."""
        self._tile_count_rev = -1
        self._bounds_key = None

    def mark_chunk_layer_dirty(self, key: str, layer_id: str) -> None:
        """Record that ``(chunk_key, layer_id)`` changed at the current revision."""
        layer_revs = self._chunk_layer_revs.get(key)
        if layer_revs is None:
            self._chunk_layer_revs[key] = {layer_id: self.revision}
        else:
            layer_revs[layer_id] = self.revision

    def mark_global_visual_dirty(self) -> None:
        """Signal that all cached chunk render textures must be invalidated."""
        self.visual_global_rev += 1

    def chunk_layer_rev(self, key: str, layer_id: str) -> int:
        """Return the last revision at which ``(chunk_key, layer_id)`` mutated."""
        layer_revs = self._chunk_layer_revs.get(key)
        if layer_revs is None:
            return 0
        return layer_revs.get(layer_id, 0)

    def sorted_layer_ids(self) -> list[str]:
        """Return layer IDs sorted in runtime draw order."""
        return sorted(self.layers.keys(), key=layer_sort_key)

    def next_gid(self) -> int:
        """Return the smallest unused positive GID (greater than max existing)."""
        return (max(self.tilesets.keys(), default=0)) + 1

    def find_gid_for_asset(self, asset_id: str) -> int | None:
        """Return the lowest GID registered for ``asset_id``, or ``None``."""
        for gid in sorted(self.tilesets.keys()):
            if self.tilesets[gid].asset_id == asset_id:
                return gid
        return None

    def asset_id_to_gid_map(self) -> dict[str, int]:
        """Build an ``asset_id -> gid`` lookup map (lowest GID wins on duplicates)."""
        mapping: dict[str, int] = {}
        for gid in sorted(self.tilesets.keys()):
            aid = self.tilesets[gid].asset_id
            if aid not in mapping:
                mapping[aid] = gid
        return mapping

    def next_layer_id(self) -> str:
        """Return the next numeric string layer ID."""
        max_id = 0
        for lid in self.layers:
            try:
                max_id = max(max_id, int(lid))
            except ValueError:
                continue
        return str(max_id + 1)

    def world_to_grid(self, world_x: float, world_y: float) -> tuple[int, int]:
        """Convert world pixel coordinates to integer tile grid coordinates."""
        tw = max(1, self.settings.tile_size[0])
        th = max(1, self.settings.tile_size[1])
        return (int(world_x // tw), int(world_y // th))

    def grid_to_world(self, gx: int, gy: int) -> tuple[float, float]:
        """Convert tile grid coordinates to top-left world pixel coordinates."""
        tw = max(1, self.settings.tile_size[0])
        th = max(1, self.settings.tile_size[1])
        return (float(gx * tw), float(gy * th))

    def chunk_key_for_grid(self, gx: int, gy: int) -> tuple[str, int, int, int, int]:
        """Return ``(key, cx, cy, lx, ly)`` for a grid cell."""
        cs = max(1, self.settings.chunk_size)
        cx = gx // cs
        cy = gy // cs
        lx = gx % cs
        ly = gy % cs
        return (chunk_key(cx, cy), cx, cy, lx, ly)

    def get_tile(self, layer_id: str, gx: int, gy: int) -> int:
        """Read a GID at ``(gx, gy)`` on ``layer_id`` (returns ``0`` when absent)."""
        key, _cx, _cy, lx, ly = self.chunk_key_for_grid(gx, gy)
        chunk = self.chunks.get(key)
        if chunk is None:
            return 0
        arr = chunk.layers.get(layer_id)
        if arr is None:
            return 0
        cs = max(1, self.settings.chunk_size)
        idx = ly * cs + lx
        if 0 <= idx < len(arr):
            return arr[idx]
        return 0

    def set_tile(
        self,
        layer_id: str,
        gx: int,
        gy: int,
        gid: int,
        *,
        prune_empty: bool = False,
    ) -> int:
        """Write a GID, creating chunks on non-zero writes.

        Empty chunks stay in memory unless ``prune_empty=True`` so per-project
        auto-clear settings and manual cleanup govern pruning explicitly.
        Returns the previous GID at ``(gx, gy)``.
        """
        cs = max(1, self.settings.chunk_size)
        key, cx, cy, lx, ly = self.chunk_key_for_grid(gx, gy)
        idx = ly * cs + lx
        new_gid = max(0, gid)

        chunk = self.chunks.get(key)
        if chunk is None:
            if new_gid == 0:
                return 0
            chunk = ChunkModel(chunk_x=cx, chunk_y=cy, encoding=None, layers={})
            self.chunks[key] = chunk

        arr = chunk.layers.get(layer_id)
        if arr is None:
            if new_gid == 0:
                return 0
            arr = [0] * (cs * cs)
            chunk.layers[layer_id] = arr
        elif len(arr) < cs * cs:
            arr.extend([0] * (cs * cs - len(arr)))

        old_gid = arr[idx]
        if old_gid == new_gid:
            return old_gid

        arr[idx] = new_gid
        if new_gid == 0 and not any(v != 0 for v in arr):
            chunk.layers.pop(layer_id, None)
            chunk.baked_physics.pop(layer_id, None)
        if prune_empty and chunk.is_empty():
            self.chunks.pop(key, None)
            self._chunk_layer_revs.pop(key, None)
        self.revision += 1
        self.mark_chunk_layer_dirty(key, layer_id)
        return old_gid

    def empty_chunk_keys(self) -> list[str]:
        """Return sorted keys of chunks whose layers contain only GID ``0``."""
        return sorted(key for key, chunk in self.chunks.items() if chunk.is_empty())

    def empty_chunk_count(self) -> int:
        """Count chunks whose layers contain only GID ``0``."""
        return sum(1 for chunk in self.chunks.values() if chunk.is_empty())

    def prune_empty_chunks(self) -> int:
        """Remove all completely empty chunks from memory; return removed count."""
        keys = self.empty_chunk_keys()
        if not keys:
            return 0
        for key in keys:
            self.chunks.pop(key, None)
            self._chunk_layer_revs.pop(key, None)
        self.revision += 1
        self.invalidate_caches()
        return len(keys)

    def total_tile_count(self) -> int:
        """Count non-zero painted tiles across all chunks and layers."""
        if self._tile_count_rev == self.revision:
            return self._tile_count_cache
        total = 0
        for chunk in self.chunks.values():
            for arr in chunk.layers.values():
                for gid in arr:
                    if gid != 0:
                        total += 1
        self._tile_count_cache = total
        self._tile_count_rev = self.revision
        return total

    def map_world_bounds(self) -> tuple[float, float, float, float]:
        """Return world ``(x, y, w, h)`` framing populated chunks/objects or origin."""
        tw_i = max(1, self.settings.tile_size[0])
        th_i = max(1, self.settings.tile_size[1])
        cs_i = max(1, self.settings.chunk_size)
        cache_key = (self.revision, tw_i, th_i, cs_i)
        if self._bounds_key == cache_key and self._bounds_cache is not None:
            return self._bounds_cache

        tw = float(tw_i)
        th = float(th_i)
        pw = float(cs_i) * tw
        ph = float(cs_i) * th

        if not self.chunks and not self.objects:
            bounds = (0.0, 0.0, pw, ph)
            self._bounds_key = cache_key
            self._bounds_cache = bounds
            return bounds

        min_x = min_y = math.inf
        max_x = max_y = -math.inf
        for chunk in self.chunks.values():
            if chunk.is_empty():
                continue
            x0 = chunk.chunk_x * pw
            y0 = chunk.chunk_y * ph
            if x0 < min_x:
                min_x = x0
            if x0 + pw > max_x:
                max_x = x0 + pw
            if y0 < min_y:
                min_y = y0
            if y0 + ph > max_y:
                max_y = y0 + ph
        for obj in self.objects:
            ox = obj.world_x
            oy = obj.world_y
            if ox - tw < min_x:
                min_x = ox - tw
            if ox + tw > max_x:
                max_x = ox + tw
            if oy - th < min_y:
                min_y = oy - th
            if oy + th > max_y:
                max_y = oy + th
        if min_x is math.inf:
            bounds = (0.0, 0.0, pw, ph)
        else:
            bounds = (min_x, min_y, max(pw, max_x - min_x), max(ph, max_y - min_y))
        self._bounds_key = cache_key
        self._bounds_cache = bounds
        return bounds

    def ensure_active_layer(self) -> str:
        """Keep ``active_layer_id`` pointing to an existing layer if any exist."""
        if self.active_layer_id in self.layers:
            return self.active_layer_id
        ordered = self.sorted_layer_ids()
        if ordered:
            self.active_layer_id = ordered[0]
        return self.active_layer_id

    @classmethod
    def new_empty(
        cls,
        defaults: MapDefaults | None = None,
        path: Path | None = None,
    ) -> MapDocument:
        """Create a new empty tilemap document aligned with engine defaults."""
        cfg = defaults or MapDefaults()
        settings = MapSettingsModel(
            tile_size=(max(1, cfg.tile_size[0]), max(1, cfg.tile_size[1])),
            chunk_size=max(1, cfg.chunk_size),
            encoding=cfg.encoding,
            background_color=cfg.background_color,
        )
        return cls(
            kind=DocumentKind.MAP,
            file_path=path.resolve() if path is not None else None,
            version=limits.MAP_VERSION,
            map_type=limits.DEFAULT_MAP_TYPE,
            settings=settings,
            tilesets={},
            layers={limits.LAYER_BASE: LayerMetaModel(name="Ground")},
            objects=[],
            chunks={},
            active_layer_id=limits.LAYER_BASE,
            inspector_context="settings",
        )


@dataclass(slots=True)
class GidOptimizationPlan:
    """Computed, pure-data plan for pruning, deduplicating, and compacting GIDs."""

    map_title: str
    old_tileset_count: int
    new_tilesets: dict[int, TilesetEntryModel]
    gid_map: dict[int, int]
    removed_unused: tuple[int, ...]
    merged_duplicates: dict[int, int]
    orphan_gids: tuple[int, ...]
    dropped_physics_count: int
    renumbered_count: int

    @property
    def has_changes(self) -> bool:
        return bool(
            self.removed_unused
            or self.merged_duplicates
            or any(old != new for old, new in self.gid_map.items())
        )

    @property
    def removed_set(self) -> set[int]:
        return set(self.removed_unused)

    def format_summary(self) -> str:
        """Human-readable breakdown shown in ``ConfirmModal`` before executing."""
        lines = [
            f"Optimize GIDs for '{self.map_title}'?",
            "",
            f"- Remove unused tileset entries: {len(self.removed_unused)}",
            f"- Merge duplicate asset IDs: {len(self.merged_duplicates)}",
            f"- Renumber GIDs (compact 1..N): {self.renumbered_count}",
            f"- Tilesets: {self.old_tileset_count} -> {len(self.new_tilesets)}",
        ]
        if self.dropped_physics_count > 0:
            lines.append(
                f"- Note: {self.dropped_physics_count} removed/merged entry(s) "
                "had physics data."
            )
        if self.orphan_gids:
            lines.append(
                f"- Warning: {len(self.orphan_gids)} orphan GID(s) in chunks are "
                "missing from tilesets and will be kept unchanged."
            )
        lines.extend([
            "",
            "Chunks, active brush, and matching clipboard tiles will be updated.",
            "Can be undone with Ctrl+Z.",
        ])
        return "\n".join(lines)


def build_gid_optimization_plan(doc: MapDocument) -> GidOptimizationPlan:
    """Analyze ``doc`` and build a lossless GID pruning/dedup/compaction plan."""
    used_gids: set[int] = set()
    for chunk in doc.chunks.values():
        for arr in chunk.layers.values():
            for gid in arr:
                if gid != 0:
                    used_gids.add(gid)

    registered_gids = sorted(doc.tilesets.keys())
    orphan_gids = tuple(sorted(g for g in used_gids if g not in doc.tilesets))
    orphan_set = set(orphan_gids)

    removed_unused = tuple(g for g in registered_gids if g not in used_gids)
    used_registered = [g for g in registered_gids if g in used_gids]

    # Group used registered GIDs by asset_id; pick physics entry first, then lowest GID.
    by_asset: dict[str, list[int]] = {}
    for gid in used_registered:
        aid = doc.tilesets[gid].asset_id
        by_asset.setdefault(aid, []).append(gid)

    winner_for_old: dict[int, int] = {}
    merged_duplicates: dict[int, int] = {}
    survivor_olds: list[int] = []

    for gids in by_asset.values():
        winner = min(
            gids,
            key=lambda g: (0 if doc.tilesets[g].physics is not None else 1, g),
        )
        survivor_olds.append(winner)
        winner_for_old[winner] = winner
        for gid in gids:
            if gid != winner:
                winner_for_old[gid] = winner
                merged_duplicates[gid] = winner

    survivor_olds.sort()

    # Assign compact positive GIDs starting at 1, skipping orphan integers so
    # surviving entries never collide with unregistered chunk cells.
    old_to_new: dict[int, int] = {}
    next_id = 1
    new_tilesets: dict[int, TilesetEntryModel] = {}
    for old_gid in survivor_olds:
        while next_id in orphan_set:
            next_id += 1
        old_to_new[old_gid] = next_id
        cloned = doc.tilesets[old_gid].clone()
        cloned.gid = next_id
        new_tilesets[next_id] = cloned
        next_id += 1

    gid_map: dict[int, int] = {
        old_gid: old_to_new[winner] for old_gid, winner in winner_for_old.items()
    }
    renumbered_count = sum(
        1 for old_gid, new_gid in gid_map.items() if old_gid != new_gid
    )
    dropped_physics_count = sum(
        1
        for gid in (*removed_unused, *merged_duplicates.keys())
        if doc.tilesets[gid].physics is not None
    )

    return GidOptimizationPlan(
        map_title=doc.title,
        old_tileset_count=len(doc.tilesets),
        new_tilesets=new_tilesets,
        gid_map=gid_map,
        removed_unused=removed_unused,
        merged_duplicates=merged_duplicates,
        orphan_gids=orphan_gids,
        dropped_physics_count=dropped_physics_count,
        renumbered_count=renumbered_count,
    )
