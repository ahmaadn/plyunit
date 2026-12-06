"""TileMapCollider component for particle-tilemap collisions."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any, cast

import numpy as np

from ._constants import _MAX_GRID_CELLS

if TYPE_CHECKING:
    from collections.abc import Sequence

    from plyunit.services.tilemap import TileMapNode


class TileMapCollider:
    """Adapter that exposes a :class:`TileMapNode` as a :class:`TileCollider`."""

    def __init__(
        self,
        tilemap: TileMapNode,
        *,
        layer_id: str = "1",
        solid_gids: set[int] | None = None,
        require_physics: bool = False,
    ) -> None:
        """Initialize the tilemap collider adapter.

        Args:
            tilemap: ``TileMapNode`` (or compatible object with ``get_gid_at``
                and ``tile_size``).
            layer_id: Layer ID queried for solid tiles.
            solid_gids: Optional whitelist of GIDs treated as solid.
            require_physics: When ``True``, only tiles whose tileset metadata
                defines non-one-way ``physics`` are treated as solid.
        """
        self.tilemap = tilemap
        self.layer_id = layer_id
        self.solid_gids = solid_gids
        self.require_physics = require_physics
        self._solid_grid: np.ndarray | None = None
        self._grid_origin: tuple[int, int] = (0, 0)
        self._grid_size: tuple[int, int] = (0, 0)
        self._grid_tile_size: float = 0.0
        self._grid_cfg_id: int = 0
        self._grid_dirty: bool = True

        self.tilemap.tile_changed.connect(self._on_tile_changed)

    def _on_tile_changed(self, *_args: Any) -> None:
        self._grid_dirty = True

    def invalidate(self) -> None:
        """Mark the cached dense solid grid dirty so it rebuilds on next step."""
        self._grid_dirty = True

    def _is_gid_solid(self, gid: int | None) -> bool:
        if gid is None or gid == 0:
            return False
        if self.solid_gids is not None and gid not in self.solid_gids:
            return False
        if self.require_physics:
            cfg = self.tilemap.config
            if not cfg:
                return False
            tilesets = cfg.tilesets
            entry = tilesets.get(gid)
            if entry is None:
                entry = tilesets.get(str(gid))  # pyrefly: ignore [bad-argument-type]
            phys = (
                entry.get("physics")
                if isinstance(entry, dict)
                else getattr(entry, "physics", None)
            )
            if not phys or phys.get("is_one_way", False):
                return False
        return True

    def query_solid_rect(
        self, x: float, y: float
    ) -> tuple[float, float, float, float] | None:
        """Query whether world point ``(x, y)`` lies inside a solid tile."""
        gid = self.tilemap.get_gid_at(x, y, self.layer_id)
        if not self._is_gid_solid(gid):
            return None

        ts = float(self.tilemap.tile_size)
        if ts <= 0.0:
            return None
        gx = math.floor(x / ts)
        gy = math.floor(y / ts)
        left = gx * ts
        top = gy * ts
        return (left, top, left + ts, top + ts)

    def get_solid_grid(
        self,
    ) -> tuple[np.ndarray, int, int, int, int, float] | None:
        """Return a cached dense uint8 solid grid for native O(1) collision."""
        cfg = self.tilemap.config
        if cfg is None:
            return None

        cfg_id = id(cfg)
        ts = float(getattr(self.tilemap, "tile_size", 0.0))
        if ts <= 0.0:
            return None

        if (
            not self._grid_dirty
            and self._solid_grid is not None
            and self._grid_cfg_id == cfg_id
            and self._grid_tile_size == ts
        ):
            return (
                self._solid_grid,
                self._grid_origin[0],
                self._grid_origin[1],
                self._grid_size[0],
                self._grid_size[1],
                ts,
            )

        cs = self.tilemap.chunk_size
        if cs <= 0:
            return None

        chunk_list = list(cfg.chunks.values())
        min_cx = min(c.chunk_x for c in chunk_list)
        max_cx = max(c.chunk_x for c in chunk_list)
        min_cy = min(c.chunk_y for c in chunk_list)
        max_cy = max(c.chunk_y for c in chunk_list)

        origin_gx = min_cx * cs
        origin_gy = min_cy * cs
        grid_w = (max_cx - min_cx + 1) * cs
        grid_h = (max_cy - min_cy + 1) * cs
        if grid_w <= 0 or grid_h <= 0 or grid_w * grid_h > _MAX_GRID_CELLS:
            return None

        grid = np.zeros((grid_h, grid_w), dtype=np.uint8)
        gid_solid: dict[int, bool] = {0: False}
        cs_sq = cs * cs

        for chunk in chunk_list:
            arr = cast(
                "Sequence[int] | None",
                self.tilemap._decode_chunk_layer(chunk, self.layer_id),
            )
            if arr is None:
                continue
            bx = chunk.chunk_x * cs - origin_gx
            by = chunk.chunk_y * cs - origin_gy
            limit = min(len(arr), cs_sq)
            for idx in range(limit):
                gid = int(arr[idx])
                if gid == 0:
                    continue
                solid = gid_solid.get(gid)
                if solid is None:
                    solid = self._is_gid_solid(gid)
                    gid_solid[gid] = solid
                if solid:
                    grid[by + (idx // cs), bx + (idx % cs)] = 1

        self._solid_grid = grid
        self._grid_origin = (origin_gx, origin_gy)
        self._grid_size = (grid_w, grid_h)
        self._grid_tile_size = ts
        self._grid_cfg_id = cfg_id
        self._grid_dirty = False
        return (grid, origin_gx, origin_gy, grid_w, grid_h, ts)


