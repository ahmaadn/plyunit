"""TileMapNode — the runtime tilemap node for plyunit."""

from __future__ import annotations

import logging
import warnings
from collections.abc import Callable, Sequence
from math import ceil
from pathlib import Path
from typing import TYPE_CHECKING

from raylib.enums import TextureFilter

from plyunit.core.units.node_unit import NodeUnit
from plyunit.events.signal import Signal
from plyunit.nodes.tilemap._chunk_tile import ChunkTile
from plyunit.nodes.tilemap._models import TileMapHandle
from plyunit.nodes.tilemap._physics_baker import bake_all_chunks_runtime
from plyunit.nodes.tilemap._physics_bridge import TileMapPhysicsBridge
from plyunit.nodes.tilemap._types import (
    GID,
    BakedStaticBody,
    ChunkKey,
    LayerID,
    _GidEntry,
)
from plyunit.nodes.tilemap._utils import (
    get_decoder,
    tile_dest_rect,
    tile_is_oversized,
    tile_overhang,
)
from plyunit.nodes.tilemap.schemas import (
    ChunkRT,
    LayerMeta,
    MapConfig,
    ObjectData,
    parse_map_config,
)
from plyunit.utils.io import read_json

if TYPE_CHECKING:
    from plyunit.handler import RenderTexture
    from plyunit.rendering.canvas import Canvas2D
    from plyunit.rendering.renderer import Renderer
    from plyunit.services.assets import Assets

logger = logging.getLogger(__name__)


class TileMapNode(NodeUnit):
    """Tilemap node: load, bake RTs, spawn physics, submit draws."""

    def __init__(
        self,
        name: str = "TileMapNode",
        config_path: str | Path | None = None,
        on_objects: Callable[[list[ObjectData]], None] | None = None,
        *,
        pass_name: str,
        render_layer: int = 0,
        margin_chunks: int,
        max_loaded_chunks: int,
        max_loads_per_update: int = 0,
    ) -> None:
        """Initializes TileMapNode; optionally loads a map from a path right away."""
        super().__init__(name=name)

        self.config: MapConfig | None = None
        self.tile_size_x: int = 0
        self.tile_size_y: int = 0
        self.chunk_size: int = 0
        self._pass_name = pass_name
        self._render_layer = render_layer

        self._gid_map: dict[GID, _GidEntry] = {}
        self._gid_generations: dict[GID, int] = {}
        self._handle: TileMapHandle | None = None
        self._baked_render: dict[tuple[ChunkKey, LayerID], RenderTexture] = {}
        self._spawned_physics: dict[ChunkKey, Sequence[object]] = {}
        self._max_overhang: tuple[float, float] = (0.0, 0.0)

        self.margin_chunks: int = margin_chunks
        self._max_loaded_chunks = max_loaded_chunks
        self._max_loads_per_update: int = max_loads_per_update

        self._chunk_tile = ChunkTile(
            self,
            max_loaded=self._max_loaded_chunks,
            margin=self.margin_chunks,
            max_loads_per_update=self.max_loads_per_update or 0,
        )

        self._bridge: TileMapPhysicsBridge | None = None

        self.tile_changed = Signal("tile_changed")
        """Signal emitted when a tile changes via the mutation API."""

        self._physics_baking = False
        self._background_bake_enabled = True

        if config_path is not None:
            self.load_map(config_path, on_objects=on_objects)

    @property
    def handle(self) -> TileMapHandle | None:
        """Thin read-only handle describing the currently loaded map."""
        return self._handle

    @property
    def tile_size(self) -> int:
        """Horizontal tile size in pixels (legacy scalar accessor)."""
        return self.tile_size_x

    @tile_size.setter
    def tile_size(self, value: int | tuple[int, int]) -> None:
        """Set tile size from a square int or ``(w, h)`` tuple."""
        if isinstance(value, tuple):
            self.tile_size_x = value[0]
            self.tile_size_y = value[1]
        else:
            ts = value
            self.tile_size_x = ts
            self.tile_size_y = ts

    def _tile_size_pair(self) -> tuple[int, int]:
        """Return current tile dimensions as ``(tw, th)``."""
        return (self.tile_size_x, self.tile_size_y)

    @property
    def max_loaded_chunks(self) -> int:
        """Maximum capacity of chunks active in memory.

        Returns:
            int: The ``_max_loaded_chunks`` value.
        """
        return self._max_loaded_chunks

    @max_loaded_chunks.setter
    def max_loaded_chunks(self, value: int) -> None:
        """Sets the maximum capacity of active chunks (auto-propagates to ChunkTile).

        Args:
            value: New capacity (``>= 1`` will be used).
        """
        self._max_loaded_chunks = max(1, value)
        self._chunk_tile._max_loaded = max(1, value)

    @property
    def max_loads_per_update(self) -> int:
        """Limit on how many chunks are loaded per update (``0`` = unlimited)."""
        return self._max_loads_per_update

    @max_loads_per_update.setter
    def max_loads_per_update(self, value: int) -> None:
        """Sets the load limit per update (auto-propagates to ChunkTile).

        Args:
            value: New limit (``>= 0`` will be used).
        """
        clipped = max(0, value)
        self._max_loads_per_update = clipped
        self._chunk_tile._max_loads_per_update = clipped

    def on_ready(self) -> None:
        """Lifecycle hook: resolve the GID map, decode chunks, bake renders.

        Called by the engine when the node is ready.
        """
        if self.config is None:
            return

        self._resolve_gid_map()
        self._decode_all_chunks()
        self._bake_all_chunks()
        self._chunk_tile.update(self._visible_chunk_keys())

    def _teardown_resources(self) -> None:
        """Removes spawned physics bodies and unloads baked render textures."""
        if self._spawned_physics:
            physics = self.one_or_none("@Physics", scope="global")
            if physics is not None:
                for ids in self._spawned_physics.values():
                    for sid in ids:
                        if isinstance(sid, int):
                            physics.remove_static(sid)
            self._spawned_physics.clear()

        if self._baked_render:
            canvas: Canvas2D = self.one("@Renderer").canvas
            for rt in self._baked_render.values():
                canvas.unload_render_texture(rt)
            self._baked_render.clear()

    def on_exit_tree(self) -> None:
        """Lifecycle hook: tear down physics bodies and baked RTs when detached."""
        self._teardown_resources()
        super().on_exit_tree()

    def destroy(self) -> None:
        """Tear-down: removes physics bodies, unloads RTs, calls the parent destroy.

        When the scene defers tree operations (``_defer_tree_ops``), resource
        teardown is deferred until :meth:`on_exit_tree` runs during flush.
        """
        scene = self._scene_tree
        if scene is not None and scene._defer_tree_ops:
            super().destroy()
            return
        self._teardown_resources()
        super().destroy()

    def get_render_bounds(self) -> tuple[float, float, float, float] | None:
        """Computes the world bounding box containing every map chunk.

        Bounds are widened by the oversized-tile overhang: bottom-left
        anchored images can extend past the map's top and right edges, and
        these bounds feed spatial culling, so they must contain every pixel
        actually drawn.

        Returns:
            tuple[float, float, float, float] | None: World ``(x, y, w, h)``
            in pixels, or ``None`` when there is no config / chunks.
        """
        if self.config is None or not self.config.chunks:
            return None
        px_w = float(self.chunk_size * self.tile_size_x)
        px_h = float(self.chunk_size * self.tile_size_y)
        min_cx = min_cy = 10**9
        max_cx = max_cy = -(10**9)
        for chunk in self.config.chunks.values():
            min_cx = min(min_cx, chunk.chunk_x)
            min_cy = min(min_cy, chunk.chunk_y)
            max_cx = max(max_cx, chunk.chunk_x)
            max_cy = max(max_cy, chunk.chunk_y)
        x = float(min_cx) * px_w
        y = float(min_cy) * px_h
        w = float(max_cx - min_cx + 1) * px_w
        h = float(max_cy - min_cy + 1) * px_h
        over_x, over_y = self._max_overhang
        # Spillage to the right adds width; spillage upward shifts the top
        # edge up while adding height.
        return (x, y - over_y, w + over_x, h + over_y)

    def load_map(
        self,
        config_uri: str | Path,
        on_objects: Callable[[list[ObjectData]], None] | None = None,
        *,
        asset_id: str | None = None,
    ) -> TileMapHandle:
        """Loads and parses a map JSON from a ``vfs://`` or ``uid://`` URI."""
        from plyunit.utils.io import resolve_asset_uri
        from plyunit.utils.vfs_uri import default_asset_id_from_path

        uri = str(config_uri)
        rel_posix, _, uid = resolve_asset_uri(uri)
        raw: dict = read_json(uri)

        self.config = parse_map_config(raw)
        self.tile_size_x = self.config.settings.tile_size[0]
        self.tile_size_y = self.config.settings.tile_size[1]
        self.chunk_size = self.config.settings.chunk_size
        resolved_id = asset_id or default_asset_id_from_path(rel_posix)
        gen = (self._handle.generation + 1) if self._handle is not None else 1
        if self._handle is not None:
            self._handle._valid = False
        self._handle = TileMapHandle(
            asset_id=resolved_id,
            uid=uid,
            generation=gen,
            tile_size=(self.tile_size_x, self.tile_size_y),
        )
        self._gid_generations.clear()
        self._ensure_baked_physics()
        logger.info("Map loaded from: %s", uri)
        if on_objects is not None:
            on_objects(self.config.objects)
        return self._handle

    def _decode_chunk_layers(self, chunk: ChunkRT) -> None:
        """Decodes every layer of a chunk into ``gid_arrays`` (idempotent)."""
        if chunk.decoded:
            return
        default_enc = self.config.settings.encoding if self.config else "csv"
        enc = chunk.encoding or default_enc
        decoder = get_decoder(enc)
        for layer_id, raw in chunk.raw_layers.items():
            if layer_id not in chunk.gid_arrays:
                chunk.gid_arrays[layer_id] = decoder(raw)
        chunk.decoded = True

    def _decode_chunk_layer(
        self, chunk: ChunkRT, layer_id: LayerID
    ) -> list[GID] | None:
        """Decodes a single layer of a chunk, caching into ``gid_arrays``.

        Args:
            chunk: Target chunk.
            layer_id: Layer ID.

        Returns:
            list[GID] | None: The GID array for the layer, or ``None`` if
            the layer is absent from the chunk.
        """
        arr = chunk.gid_arrays.get(layer_id)
        if arr is not None:
            return arr
        raw = chunk.raw_layers.get(layer_id)
        if raw is None:
            return None
        default_enc = self.config.settings.encoding if self.config else "csv"
        enc = chunk.encoding or default_enc
        arr = get_decoder(enc)(raw)
        chunk.gid_arrays[layer_id] = arr
        return arr

    def _resolve_gid_map(self) -> None:
        """Refresh borrowed handles and geometry from ``@Assets``."""
        self._gid_map.clear()
        self._gid_generations.clear()
        self._max_overhang = (0.0, 0.0)
        if self.config is None:
            return

        assets: Assets = self.one("@Assets")
        ts = self._tile_size_pair()
        max_over_x = max_over_y = 0.0
        for entry in self.config.tilesets.values():
            gid = entry.gid
            asset_id = entry.asset_id
            if asset_id is None:
                continue
            try:
                texture = assets.get_asset(asset_id)
                src = texture.source_rect
                oversized = tile_is_oversized(ts, src[2], src[3])
                if oversized:
                    over_x, over_y = tile_overhang(ts, src[2], src[3])
                    max_over_x = max(max_over_x, over_x)
                    max_over_y = max(max_over_y, over_y)
                self._gid_map[gid] = _GidEntry(
                    texture=texture,
                    source_rect=src,
                    asset_id=asset_id,
                    oversized=oversized,
                )
                self._gid_generations[gid] = texture.generation
            except KeyError:
                logger.warning("Asset '%s' (GID %d) not found.", asset_id, gid)

        self._max_overhang = (max_over_x, max_over_y)
        logger.debug("GID map: %d entries.", len(self._gid_map))
        if max_over_x or max_over_y:
            logger.debug(
                "Oversized tile detected; max overhang (right, top)=%s",
                self._max_overhang,
            )

    def _refresh_if_assets_changed(self) -> None:
        """Invalidate GID handles and baked RTs if any tileset texture changed."""
        if not self._gid_map or self.config is None:
            return
        assets: Assets = self.one("@Assets")
        for gid, gen in self._gid_generations.items():
            entry = self._gid_map.get(gid)
            if entry is None:
                continue
            try:
                tex = assets.get_asset(entry.asset_id)
            except KeyError:
                continue
            if tex.generation != gen:
                self._resolve_gid_map()
                self._clear_baked_renders()
                return

    def _clear_baked_renders(self) -> None:
        if not self._baked_render:
            return
        canvas: Canvas2D = self.one("@Renderer").canvas
        for rt in self._baked_render.values():
            canvas.unload_render_texture(rt)
        self._baked_render.clear()

    def get_gid_at(
        self, world_x: float, world_y: float, layer_id: LayerID
    ) -> GID | None:
        """Queries the GID at given world coordinates and layer.

        Args:
            world_x: World X position in pixels.
            world_y: World Y position in pixels.
            layer_id: Layer ID to query (default ``"1"``).

        Returns:
            GID | None: The GID value, or ``None`` when outside the map / GID 0.
        """
        if self.config is None:
            return None

        tw, th = self._tile_size_pair()
        cs = self.chunk_size
        grid_x = int(world_x // tw)
        grid_y = int(world_y // th)
        cx = grid_x // cs
        cy = grid_y // cs
        lx = grid_x % cs
        ly = grid_y % cs
        key: ChunkKey = f"{cx},{cy}"

        chunk = self.config.chunks.get(key)
        if chunk is None:
            return None

        gid_array = self._decode_chunk_layer(chunk, layer_id)
        if gid_array is None:
            return None

        idx = ly * cs + lx
        if idx < 0 or idx >= len(gid_array):
            return None

        gid = gid_array[idx]
        return gid if gid != 0 else None

    def get_physics_bodies_in_chunk(
        self, chunk_key: ChunkKey, layer_id: LayerID | None = None
    ) -> list[BakedStaticBody]:
        """Collects every baked static body in a chunk.

        Args:
            chunk_key: Target chunk key.
            layer_id: Optional layer filter. If ``None``, all layers are
                collected.

        Returns:
            list[BakedStaticBody]: The bodies in the chunk (possibly empty).
        """
        if self.config is None:
            return []

        chunk = self.config.chunks.get(chunk_key)
        if chunk is None:
            return []

        result: list[BakedStaticBody] = []
        for lid, baked_chunk in chunk.baked_physics.items():
            if layer_id is not None and lid != layer_id:
                continue
            result.extend(baked_chunk.get("bodies", []))
        return result

    def set_tile(
        self,
        world_x: float,
        world_y: float,
        gid: GID,
        layer_id: LayerID,
    ) -> bool:
        """Sets a GID at world coordinates (for the editor / gameplay tile editing).

        Args:
            world_x: World X position in pixels.
            world_y: World Y position in pixels.
            gid: New GID value (``0`` means empty).
            layer_id: Target layer ID.

        Returns:
            bool: ``True`` if the value changed.

        Note:
            No automatic re-bake: the ``baked`` layer render textures and
            the physics static bodies keep using the old data until
            refreshed (see ``_rebake_chunk_physics`` for physics;
            ``baked`` layers need a manual re-bake).
        """
        if self.config is None:
            return False

        tw, th = self._tile_size_pair()
        cs = self.chunk_size
        grid_x = int(world_x // tw)
        grid_y = int(world_y // th)
        cx = grid_x // cs
        cy = grid_y // cs
        lx = grid_x % cs
        ly = grid_y % cs
        key: ChunkKey = f"{cx},{cy}"

        chunk = self.config.chunks.get(key)
        if chunk is None:
            return False

        gid_array = self._decode_chunk_layer(chunk, layer_id)
        if gid_array is None:
            gid_array = [0] * (cs * cs)
            chunk.gid_arrays[layer_id] = gid_array
            chunk.raw_layers[layer_id] = gid_array

        idx = ly * cs + lx
        if idx < 0 or idx >= len(gid_array):
            return False

        old_gid = gid_array[idx]
        if old_gid == gid:
            return False

        gid_array[idx] = gid
        chunk.raw_layers[layer_id] = gid_array
        self.tile_changed.emit(key, layer_id, grid_x, grid_y, old_gid, gid)
        return True

    def fill(
        self,
        rect: tuple[float, float, float, float],
        gid: GID,
        layer_id: LayerID,
    ) -> int:
        """Fill every grid cell intersecting a half-open world rectangle.

        Args:
            rect: Rectangle ``(x, y, w, h)`` in pixels. Fractional extents are
                supported; nonpositive width or height changes no tiles.
            gid: GID to install.
            layer_id: Target layer ID.

        Returns:
            The number of tiles that actually changed.
        """
        x, y, w, h = rect
        if w <= 0 or h <= 0:
            return 0
        tw, th = self._tile_size_pair()
        gx0 = int(x // tw)
        gy0 = int(y // th)
        gx1 = ceil((x + w) / tw)
        gy1 = ceil((y + h) / th)

        changed = 0
        for gy in range(gy0, gy1):
            for gx in range(gx0, gx1):
                if self.set_tile(gx * tw, gy * th, gid, layer_id):
                    changed += 1
        return changed

    def _invalidate_chunk(
        self, key: ChunkKey, chunk: ChunkRT, layer_id: LayerID
    ) -> None:
        """Chunk invalidation hook (currently a no-op; reserved for editor wiring)."""
        return None

    def _rebake_chunk_physics(self, key: ChunkKey, chunk: ChunkRT) -> None:
        """Re-bakes physics for one chunk and respawns it into Physics."""
        from plyunit.nodes.tilemap._physics_baker import (
            bake_chunk_from_arrays,
            build_gid_physics_map_runtime,
        )

        if self.config is None:
            return
        cfg = self.config
        gid_physics = build_gid_physics_map_runtime(cfg.tilesets)
        if not gid_physics:
            return

        old_ids = self._spawned_physics.pop(key, None)
        if old_ids:
            self._despawn_chunk_physics(old_ids)

        new_baked = bake_chunk_from_arrays(
            chunk,
            cfg.settings.chunk_size,
            (cfg.settings.tile_size[0], cfg.settings.tile_size[1]),
            gid_physics,
            layers_meta=cfg.layers,
        )
        chunk.baked_physics = new_baked

        store = self._chunk_tile
        if store is not None and store.is_loaded(key):
            self._spawn_chunk_physics(key, chunk)

    def _ensure_baked_physics(self) -> None:
        """Ensures every chunk has baked_physics; performs a fallback bake if needed."""
        if self.config is None:
            return
        if self.config is None:
            return

        cfg = self.config
        from plyunit.nodes.tilemap._physics_baker import (
            build_gid_physics_map_runtime,
        )

        gid_physics = build_gid_physics_map_runtime(cfg.tilesets)
        if not gid_physics:
            return

        needs_bake = any(not chunk.baked_physics for chunk in cfg.chunks.values())
        if not needs_bake:
            return

        warnings.warn(
            "Map missing baked_physics — runtime fallback bake is deprecated. "
            "Editor MapDocument.save should pre-bake physics.",
            DeprecationWarning,
            stacklevel=2,
        )

        if not self._background_bake_enabled:
            self._bake_physics_sync()
            return

        logger.warning(
            "Map is missing baked_physics — baking on a background thread. "
            "Editor should pre-bake physics on save."
        )
        self._start_background_bake()

    def _bake_physics_sync(self) -> None:
        """Bakes physics for the whole map synchronously on the main thread."""
        if self.config is None:
            return
        cfg = self.config
        for chunk in cfg.chunks.values():
            self._decode_chunk_layers(chunk)
        baked_all = bake_all_chunks_runtime(cfg)
        for key, baked_layers in baked_all.items():
            chunk = cfg.chunks.get(key)
            if chunk is not None:
                chunk.baked_physics = baked_layers

    def _start_background_bake(self) -> None:
        """Spawns a daemon thread to bake map physics in the background."""
        import threading

        if self._physics_baking:
            return
        self._physics_baking = True

        def _worker() -> None:
            """Runs the synchronous bake and clears the in-progress flag."""
            try:
                self._bake_physics_sync()
            except Exception:
                logger.exception("Background physics bake failed.")
            finally:
                self._physics_baking = False

        threading.Thread(
            target=_worker, daemon=True, name="tilemap-physics-bake"
        ).start()

    def _spawn_chunk_physics(self, key: ChunkKey, chunk: ChunkRT) -> None:
        """Spawns a chunk's static bodies into Physics (once per key)."""
        if key in self._spawned_physics:
            return

        bodies: list[BakedStaticBody] = []
        for layer_id, baked_chunk in chunk.baked_physics.items():
            if not self._layer_meta(layer_id).get("physics_enabled", True):
                continue
            bodies.extend(baked_chunk.get("bodies", []))
        if not bodies:
            return

        if type(self)._spawn_static_body is not TileMapNode._spawn_static_body:
            spawned: list[object] = []
            for body in bodies:
                handle = self._spawn_static_body(body)
                if handle is not None:
                    spawned.append(handle)
            if spawned:
                self._spawned_physics[key] = spawned
            return

        bridge = self.get_bridge()
        if bridge is None:
            logger.debug(
                "Physics service missing — skipping chunk %s physics spawn.", key
            )
            return
        ids = bridge.spawn_bodies(bodies)
        if ids:
            self._spawned_physics[key] = ids

    def _despawn_chunk_physics(self, ids: Sequence[object]) -> None:
        """Removes static bodies by the id list returned at spawn time."""
        bridge = self.get_bridge()
        if bridge is None:
            return
        int_ids = [i for i in ids if isinstance(i, int)]
        if int_ids:
            bridge.despawn_bodies(int_ids)

    def get_bridge(self) -> TileMapPhysicsBridge | None:
        """Gets (or creates + caches) the :class:`TileMapPhysicsBridge` instance."""
        if self._bridge is not None:
            return self._bridge

        physics = self.one_or_none("@Physics", scope="global")
        if physics is None:
            return None

        bridge = TileMapPhysicsBridge(
            physics=physics,
            tile_size=self.tile_size,
            chunk_size=self.chunk_size,
        )
        bridge.install_one_way_handler()
        self._bridge = bridge
        return bridge

    def _spawn_static_body(self, body: BakedStaticBody) -> object | None:
        """Default hook for when a subclass overrides ``_spawn_static_body``.

        Default: log and return ``None`` (meaning "use the bridge").
        """
        logger.debug(
            "Spawn static body: pos=%s shape=%s layer=%d mask=%d",
            body["world_pos"],
            body["shape"].get("kind"),
            body["physics_layer"],
            body["physics_mask"],
        )
        return None

    def render_submit(self, renderer: Renderer, context=None) -> None:
        """Submits draws for every visible chunk to the renderer.

        Args:
            renderer: Backend renderer to submit to.
            context: Extra context (optional, currently unused).
        """
        if self.config is None:
            return

        if self._gid_map:
            self._refresh_if_assets_changed()

        visible_keys = self._visible_chunk_keys()
        store = self._chunk_tile
        store.update(visible_keys)

        for key in store.loaded:
            chunk = self.config.chunks.get(key)
            if chunk is None:
                continue
            if chunk.baked_physics and key not in self._spawned_physics:
                self._spawn_chunk_physics(key, chunk)

        for key in visible_keys:
            if not store.is_loaded(key):
                continue
            chunk = self.config.chunks.get(key)
            if chunk is None:
                continue
            self._submit_chunk(renderer, key, chunk)

    def _layer_meta(self, layer_id: LayerID) -> LayerMeta:
        """Gets a layer's metadata (dict) or ``{}`` when absent."""
        if self.config is None:
            return {}
        meta = self.config.layers.get(layer_id)
        return meta if isinstance(meta, dict) else {}

    def _effective_render_mode(self, layer_id: LayerID) -> str:
        """Determines the final render mode (``"baked"`` / ``"tiles"``) for a layer."""
        meta = self._layer_meta(layer_id)
        y_sort = meta.get("y_sort_enabled", False)
        if y_sort:
            mode = meta.get("render_mode", "tiles")
            if mode == "baked":
                logger.debug(
                    "Layer %s: render_mode=baked ignored because y_sort_enabled",
                    layer_id,
                )
            return "tiles"

        mode = meta.get("render_mode", "tiles")
        if mode == "baked":
            return "baked"
        return "tiles"

    def _bake_chunk_layer(
        self, key: ChunkKey, chunk: ChunkRT, layer_id: LayerID
    ) -> None:
        """Bake and cache a layer, releasing its target if rendering fails.

        Args:
            key: Chunk key.
            chunk: Decoded chunk data.
            layer_id: Layer to bake.
        """
        bake_key = (key, layer_id)
        if bake_key in self._baked_render:
            return
        gid_array = chunk.gid_arrays.get(layer_id)
        if gid_array is None:
            return
        if not any(gid != 0 for gid in gid_array):
            return
        # A layer whose contents are all oversized tiles produces nothing
        # in the RT; don't allocate a wasted RT for it.
        if not self._has_bakeable_tile(gid_array):
            return

        px_w = self.chunk_size * self.tile_size_x
        px_h = self.chunk_size * self.tile_size_y
        canvas: Canvas2D = self.one("@Renderer").canvas
        rt = canvas.load_render_texture(px_w, px_h)
        try:
            canvas.begin_texture_mode(rt)
            try:
                canvas.clear_background((0, 0, 0, 0))
                self._draw_layer_to_texture(gid_array, canvas)
            finally:
                canvas.end_texture_mode()
            # Point filtering keeps pixel tiles sharp while panning.
            canvas.set_texture_filter(rt, TextureFilter.TEXTURE_FILTER_POINT)
        except BaseException:
            canvas.unload_render_texture(rt)
            raise
        self._baked_render[bake_key] = rt

    def _has_bakeable_tile(self, gid_array: list[GID]) -> bool:
        """True if at least one cell-sized tile is suitable for baking into the RT."""
        for gid in gid_array:
            if gid == 0:
                continue
            entry = self._gid_map.get(gid)
            if entry is not None and not entry.oversized:
                return True
        return False

    def _bake_chunk_render(self, key: ChunkKey, chunk: ChunkRT) -> None:
        """Bakes every ``baked`` layer for one chunk."""
        layer_ids = set(chunk.raw_layers) | set(chunk.gid_arrays)
        if self.config is not None:
            layer_ids |= set(self.config.layers)
        for layer_id in layer_ids:
            if not self._layer_meta(layer_id).get("visible", True):
                continue
            if self._effective_render_mode(layer_id) == "baked":
                self._bake_chunk_layer(key, chunk, layer_id)

    def _bake_all_chunks(self) -> None:
        """Decodes + bakes every chunk in the map (called from ``on_ready``)."""
        if self.config is None:
            return
        for key, chunk in self.config.chunks.items():
            self._decode_chunk_layers(chunk)
            self._bake_chunk_render(key, chunk)

    def _decode_all_chunks(self) -> None:
        """Decodes every chunk in the map (lazy decode cache)."""
        if self.config is None:
            return
        for chunk in self.config.chunks.values():
            self._decode_chunk_layers(chunk)

    def _draw_layer_to_texture(self, gid_array: list[GID], canvas: Canvas2D) -> None:
        """Draw cell-sized tiles into the canvas's active render target.

        Oversized tiles are skipped because a chunk-sized target would clip
        their overhang. They are submitted separately in world space.

        Args:
            gid_array: Decoded tile IDs for the layer.
            canvas: The canvas that owns the active render target.
        """
        ts = self._tile_size_pair()
        cs = self.chunk_size

        for i, gid in enumerate(gid_array):
            if gid == 0 or gid not in self._gid_map:
                continue
            entry = self._gid_map[gid]
            if entry.oversized:
                continue
            col = i % cs
            row = i // cs
            src = entry.source_rect
            canvas.draw_texture(
                texture=entry.texture,
                source=src,
                dest=tile_dest_rect(col, row, ts, src[2], src[3]),
            )

    def _load_chunk(self, key: ChunkKey, chunk: ChunkRT) -> None:
        """Hook invoked by :class:`ChunkTile` when loading a chunk.

        Only decodes + spawns physics; all baked RTs were baked once in
        ``on_ready`` and stay resident until ``destroy``.
        """
        self._decode_chunk_layers(chunk)
        self._spawn_chunk_physics(key, chunk)

    def _unload_chunk(self, key: ChunkKey) -> None:
        """Hook invoked by :class:`ChunkTile` when unloading a chunk.

        Baked RTs are not unloaded with it (resident until ``destroy``).
        """
        ids = self._spawned_physics.pop(key, None)
        if ids:
            self._despawn_chunk_physics(ids)

    def _visible_chunk_keys(self) -> set[ChunkKey]:
        """Return existing chunks that can draw into the viewport.

        The viewport uses half-open bounds. Oversized tiles widen the range
        toward their owning cells rather than toward the image's overhang.

        Returns:
            Existing chunk keys inside the expanded viewport, or all keys
            when no camera is available.
        """
        if self.config is None:
            return set()

        camera = (
            self._scene_tree.active_camera if self._scene_tree is not None else None
        )
        if camera is None:
            return set(self.config.chunks)

        left, top, right, bottom = camera.get_view_rect()
        if right <= left or bottom <= top:
            return set()
        px_w = self.chunk_size * self.tile_size_x
        px_h = self.chunk_size * self.tile_size_y
        if px_w <= 0 or px_h <= 0:
            return set(self.config.chunks)
        margin = max(0, self.margin_chunks)

        # Oversized tiles anchor bottom-left: their image spills upward and
        # to the right of the cell. The owning chunk can sit outside the
        # viewport while its image is still visible, so the scan range is
        # widened by the largest overhang (rounded up in chunk units).
        over_x, over_y = self._max_overhang
        extra_cx = ceil(over_x / px_w) if over_x > 0 else 0
        extra_cy = ceil(over_y / px_h) if over_y > 0 else 0

        start_cx = int(left // px_w) - margin - extra_cx
        end_cx = ceil(right / px_w) - 1 + margin
        start_cy = int(top // px_h) - margin
        end_cy = ceil(bottom / px_h) - 1 + margin + extra_cy

        return {
            key
            for key, chunk in self.config.chunks.items()
            if start_cx <= chunk.chunk_x <= end_cx
            and start_cy <= chunk.chunk_y <= end_cy
        }

    def _submit_chunk(
        self,
        renderer: Renderer,
        key: ChunkKey,
        chunk: ChunkRT,
    ) -> None:
        """Submits draws for every layer of a chunk (baked + tiles)."""
        cx = chunk.chunk_x
        cy = chunk.chunk_y
        px_w = self.chunk_size * self.tile_size_x
        px_h = self.chunk_size * self.tile_size_y
        world_x = cx * px_w
        world_y = cy * px_h

        layer_ids = set(chunk.raw_layers) | set(chunk.gid_arrays)
        if self.config is not None:
            layer_ids |= set(self.config.layers)

        def _sort_key(lid: str) -> tuple[int, str]:
            """Sorts numeric layer IDs naturally; non-numeric ones sort last."""
            try:
                return (0, f"{int(lid):08d}")
            except ValueError:
                return (1, lid)

        for layer_id in sorted(layer_ids, key=_sort_key):
            if not self._layer_meta(layer_id).get("visible", True):
                continue
            if self._effective_render_mode(layer_id) == "baked":
                self._submit_baked_layer(
                    renderer, key, layer_id, world_x, world_y, px_w, px_h
                )
                # Oversized tiles are deliberately left out of the RT (they
                # would be clipped at the chunk boundary), so they are drawn
                # per-tile here.
                self._submit_oversized_tiles(
                    renderer, layer_id, chunk, world_x, world_y
                )
            else:
                self._submit_prop_layer(renderer, layer_id, chunk, world_x, world_y)

    @staticmethod
    def _layer_tint(meta: LayerMeta) -> tuple[int, int, int, int]:
        """Compute RGBA tint tuple applying clamped ``LayerMeta.opacity``."""
        raw_opacity = meta.get("opacity", 1.0)
        opacity = max(0.0, min(1.0, float(raw_opacity)))
        alpha = round(opacity * 255.0)
        return (255, 255, 255, alpha)

    def _submit_baked_layer(
        self,
        renderer: Renderer,
        key: ChunkKey,
        layer_id: LayerID,
        world_x: int,
        world_y: int,
        px_w: int,
        px_h: int | None = None,
    ) -> None:
        """Submits one baked layer to the renderer (using the cached RT)."""
        bake_key = (key, layer_id)
        if bake_key not in self._baked_render:
            return

        tex = self._baked_render[bake_key].texture
        # Signed source extents start the vertical flip at the bottom edge.
        source = (0.0, float(tex.height), float(tex.width), float(-tex.height))
        eff_h = px_w if px_h is None else px_h
        dest = (float(world_x), float(world_y), float(px_w), float(eff_h))

        meta = self._layer_meta(layer_id)
        z = float(meta.get("z_offset", 0))

        renderer.render_sprite(
            pass_name=self._pass_name,
            z=z,
            layer=self._render_layer,
            texture=tex,
            source=source,
            dest=dest,
            origin=(0.0, 0.0),
            rotation=0.0,
            tint=self._layer_tint(meta),
        )

    def _submit_oversized_tiles(
        self,
        renderer: Renderer,
        layer_id: LayerID,
        chunk: ChunkRT,
        world_x: int,
        world_y: int,
    ) -> None:
        """Submits the oversized tiles belonging to a ``baked`` layer.

        Baked layers are drawn as one RT quad per chunk, but that RT is
        exactly one chunk in size and cannot hold images spilling past its
        edges. Such tiles are skipped during baking and drawn here at
        their original size, in world space.

        ``z`` is placed above this layer's baked quad so the ordering
        stays sensible against the base tiles below it.
        """
        gid_array = self._decode_chunk_layer(chunk, layer_id)
        if gid_array is None:
            return

        meta = self._layer_meta(layer_id)
        base_z = float(meta.get("z_offset", 0))
        tint = self._layer_tint(meta)

        ts = self._tile_size_pair()
        cs = self.chunk_size
        for i, gid in enumerate(gid_array):
            if gid == 0:
                continue
            entry = self._gid_map.get(gid)
            if entry is None or not entry.oversized:
                continue
            col = i % cs
            row = i // cs
            src = entry.source_rect
            dx, dy, dw, dh = tile_dest_rect(col, row, ts, src[2], src[3])
            renderer.render_sprite(
                pass_name=self._pass_name,
                z=base_z + 1,
                layer=self._render_layer,
                texture=entry.texture,
                source=src,
                dest=(float(world_x + dx), float(world_y + dy), float(dw), float(dh)),
                origin=(0.0, 0.0),
                rotation=0.0,
                tint=tint,
                y_sort=False,
                y_sort_origin=0.0,
            )

    def _submit_prop_layer(
        self,
        renderer: Renderer,
        layer_id: LayerID,
        chunk: ChunkRT,
        world_x: int,
        world_y: int,
    ) -> None:
        """Submits one per-tile layer to the renderer (mode ``"tiles"``)."""
        gid_array = self._decode_chunk_layer(chunk, layer_id)
        if gid_array is None:
            return

        ts = self._tile_size_pair()
        th = ts[1]
        cs = self.chunk_size
        meta = self._layer_meta(layer_id)
        z_offset = float(meta.get("z_offset", 0))
        y_sort = meta.get("y_sort_enabled", False)
        tint = self._layer_tint(meta)

        for i, gid in enumerate(gid_array):
            if gid == 0 or gid not in self._gid_map:
                continue

            entry = self._gid_map[gid]
            col = i % cs
            row = i // cs
            src = entry.source_rect
            dx, dy, dw, dh = tile_dest_rect(col, row, ts, src[2], src[3])
            dest = (float(world_x + dx), float(world_y + dy), float(dw), float(dh))
            z = z_offset
            sort_y = float(world_y + row * th)
            if y_sort:
                z += sort_y

            renderer.render_sprite(
                pass_name=self._pass_name,
                z=z,
                layer=self._render_layer,
                texture=entry.texture,
                source=src,
                dest=dest,
                origin=(0.0, 0.0),
                rotation=0.0,
                tint=tint,
                y_sort=y_sort,
                y_sort_origin=sort_y if y_sort else 0.0,
            )
