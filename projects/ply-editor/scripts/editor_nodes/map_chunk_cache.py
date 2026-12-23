"""Adaptive chunk ``RenderTexture2D`` cache for ``MapCanvas``.

Strategy:
- ``len(doc.layers) <= PER_LAYER_CACHE_THRESHOLD`` (8): per-``(chunk_key, layer_id)``
  ``RenderTexture2D`` cache. Toggling ``visible``, adjusting ``opacity``, or
  changing ``z_offset`` on any layer causes zero recache.
- ``len(doc.layers) > PER_LAYER_CACHE_THRESHOLD`` (8): 3-tier split merge
  (``below`` / ``active`` / ``above``) per chunk (at most 3 RTs per chunk).
  The ``active`` tier is baked at full alpha so active-layer opacity stays
  real-time via ``tint.a`` with zero recache.

Oversized tiles and ``y_sort_enabled=True`` layers are excluded from flat RTs
so world-space bottom-left anchoring and Y-sorting match ``TileMapNode``.
"""

from __future__ import annotations

import math
from collections import OrderedDict
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, cast

import pyray as pr

from scripts.core.models.map_document import ChunkModel, MapDocument, layer_sort_key
from scripts.services.map_io_service import tile_dest_rect, tile_is_oversized

if TYPE_CHECKING:
    from collections.abc import Sequence

__all__ = (
    "DEFAULT_MAX_BAKES_PER_FRAME",
    "DEFAULT_MAX_CACHED_RTS",
    "PER_LAYER_CACHE_THRESHOLD",
    "PLACEHOLDER_TEX_SIZE",
    "CacheMode",
    "MapChunkCache",
    "TierName",
    "TierPlan",
    "compute_layer_order_and_tiers",
)

PER_LAYER_CACHE_THRESHOLD: int = 8
DEFAULT_MAX_CACHED_RTS: int = 256
DEFAULT_MAX_BAKES_PER_FRAME: int = 6
PLACEHOLDER_TEX_SIZE: int = 16

CacheMode = Literal["per_layer", "three_tier"]
TierName = Literal["below", "active", "above"]
CacheKey = tuple[str, str]

_TIER_NAMES: tuple[TierName, TierName, TierName] = ("below", "active", "above")
_PLACEHOLDER_BG = (120, 32, 72, 255)
_PLACEHOLDER_FG = (235, 96, 148, 255)


def _point_filter_value() -> int:
    tf = getattr(pr, "TextureFilter", None)
    if tf is not None and hasattr(tf, "TEXTURE_FILTER_POINT"):
        return int(tf.TEXTURE_FILTER_POINT)
    return int(getattr(pr, "TEXTURE_FILTER_POINT", 0))


@dataclass(slots=True, frozen=True)
class TierPlan:
    """Resolved layer draw order and 3-tier split partition for a document."""

    ordered_layers: tuple[str, ...]
    active_id: str
    below_layers: tuple[str, ...]
    active_layers: tuple[str, ...]
    above_layers: tuple[str, ...]
    below_ysort_before: tuple[str, ...]
    below_ysort_after: tuple[str, ...]
    active_ysort: bool
    above_ysort_before: tuple[str, ...]
    above_ysort_after: tuple[str, ...]
    below_sig: tuple[tuple[str, float], ...]
    active_sig: tuple[str, ...]
    above_sig: tuple[tuple[str, float], ...]

    def layers_for_tier(self, tier: TierName) -> tuple[str, ...]:
        if tier == "below":
            return self.below_layers
        if tier == "active":
            return self.active_layers
        return self.above_layers

    def sig_for_tier(self, tier: TierName) -> tuple[Any, ...]:
        if tier == "below":
            return self.below_sig
        if tier == "active":
            return self.active_sig
        return self.above_sig


def _layer_draw_order_key(doc: MapDocument, layer_id: str) -> tuple[int, int, str]:
    meta = doc.layers[layer_id]
    num_flag, nat_key = layer_sort_key(layer_id)
    return (int(meta.z_offset), num_flag, nat_key)


def compute_layer_order_and_tiers(doc: MapDocument) -> TierPlan:
    """Partition ``doc.layers`` into sorted ``below`` / ``active`` / ``above`` tiers."""
    ordered = tuple(
        sorted(doc.layers.keys(), key=lambda lid: _layer_draw_order_key(doc, lid))
    )
    active_id = doc.active_layer_id if doc.active_layer_id in doc.layers else ""
    active_idx = ordered.index(active_id) if active_id else len(ordered)

    below_flat: list[str] = []
    below_flat_indices: list[int] = []
    below_ysort_items: list[tuple[int, str]] = []
    below_sig_items: list[tuple[str, float]] = []

    above_flat: list[str] = []
    above_flat_indices: list[int] = []
    above_ysort_items: list[tuple[int, str]] = []
    above_sig_items: list[tuple[str, float]] = []

    active_flat: tuple[str, ...] = ()
    active_ysort = False
    active_sig: tuple[str, ...] = ()

    for idx, lid in enumerate(ordered):
        meta = doc.layers[lid]
        opacity = max(0.0, min(1.0, float(meta.opacity)))
        if idx == active_idx:
            if meta.y_sort_enabled:
                active_ysort = True
            else:
                active_flat = (lid,)
                active_sig = (lid,)
            continue

        if not meta.visible or opacity <= 0.0:
            continue

        if idx < active_idx:
            if meta.y_sort_enabled:
                below_ysort_items.append((idx, lid))
            else:
                below_flat.append(lid)
                below_flat_indices.append(idx)
                below_sig_items.append((lid, round(opacity, 4)))
        else:
            if meta.y_sort_enabled:
                above_ysort_items.append((idx, lid))
            else:
                above_flat.append(lid)
                above_flat_indices.append(idx)
                above_sig_items.append((lid, round(opacity, 4)))

    # Partition y_sort layers relative to the first *populated* flat layer on
    # each side so empty flat layers with default z_offset=0 do not pull
    # higher-z y_sort layers underneath flat layers, while keeping <= 3 RTs/chunk.
    populated_lids: set[str] = set()
    for chunk in doc.chunks.values():
        populated_lids.update(chunk.layers.keys())

    below_pop_indices = [
        idx
        for idx, lid in zip(below_flat_indices, below_flat, strict=True)
        if lid in populated_lids
    ]
    below_split = (
        below_pop_indices[0]
        if below_pop_indices
        else (below_flat_indices[0] if below_flat_indices else -1)
    )
    below_ysort_before = tuple(
        lid for idx, lid in below_ysort_items if idx < below_split
    )
    below_ysort_after = tuple(
        lid for idx, lid in below_ysort_items if idx > below_split
    )

    above_pop_indices = [
        idx
        for idx, lid in zip(above_flat_indices, above_flat, strict=True)
        if lid in populated_lids
    ]
    above_split = (
        above_pop_indices[0]
        if above_pop_indices
        else (above_flat_indices[0] if above_flat_indices else -1)
    )
    above_ysort_before = tuple(
        lid for idx, lid in above_ysort_items if idx < above_split
    )
    above_ysort_after = tuple(
        lid for idx, lid in above_ysort_items if idx > above_split
    )

    return TierPlan(
        ordered_layers=ordered,
        active_id=active_id,
        below_layers=tuple(below_flat),
        active_layers=active_flat,
        above_layers=tuple(above_flat),
        below_ysort_before=below_ysort_before,
        below_ysort_after=below_ysort_after,
        active_ysort=active_ysort,
        above_ysort_before=above_ysort_before,
        above_ysort_after=above_ysort_after,
        below_sig=tuple(below_sig_items),
        active_sig=active_sig,
        above_sig=tuple(above_sig_items),
    )


@dataclass(slots=True)
class _CacheEntry:
    rt: Any
    baked_rev: int
    width: int
    height: int


class MapChunkCache:
    """LRU-bounded, budgeted GPU ``RenderTexture2D`` cache for map chunks."""

    def __init__(
        self,
        *,
        max_rts: int = DEFAULT_MAX_CACHED_RTS,
        max_bakes_per_frame: int = DEFAULT_MAX_BAKES_PER_FRAME,
        per_layer_threshold: int = PER_LAYER_CACHE_THRESHOLD,
    ) -> None:
        self.max_rts: int = max(1, int(max_rts))
        self.max_bakes_per_frame: int = max(0, int(max_bakes_per_frame))
        self.per_layer_threshold: int = max(0, int(per_layer_threshold))

        self._mode: CacheMode = "per_layer"
        self._entries: OrderedDict[CacheKey, _CacheEntry] = OrderedDict()
        self._empty_entries: dict[CacheKey, int] = {}
        self._pending_unloads: list[Any] = []
        self._placeholder_tex: Any = None

        self._last_doc: MapDocument | None = None
        self._last_doc_rev: int = -1
        self._last_global_visual_rev: int = 0
        self._last_assets_gen: int = -1
        self._last_layout: tuple[int, int, int] = (0, 0, 0)
        self._last_active_layer: str = ""
        self._last_layer_ysort: dict[str, bool] = {}
        self._last_tileset_ids: dict[int, str] | None = None
        self._tier_plan: TierPlan | None = None

        # Diagnostics counters (useful for profiling & unit tests)
        self.total_bakes: int = 0
        self.total_evictions: int = 0
        self.last_frame_bakes: int = 0

    @property
    def mode(self) -> CacheMode:
        return self._mode

    @property
    def rt_count(self) -> int:
        return len(self._entries)

    @property
    def empty_count(self) -> int:
        return len(self._empty_entries)

    @property
    def last_assets_generation(self) -> int:
        return self._last_assets_gen

    @property
    def tier_plan(self) -> TierPlan | None:
        return self._tier_plan

    @property
    def placeholder_texture(self) -> Any:
        return self._placeholder_tex

    def desired_mode_for(self, doc: MapDocument) -> CacheMode:
        if len(doc.layers) <= self.per_layer_threshold:
            return "per_layer"
        return "three_tier"

    def get_placeholder_texture(self) -> Any:
        """Lazily create and return a single magenta crossed-box placeholder texture."""
        if self._placeholder_tex is not None:
            return self._placeholder_tex
        size = PLACEHOLDER_TEX_SIZE
        bg = pr.Color(*_PLACEHOLDER_BG)
        fg = pr.Color(*_PLACEHOLDER_FG)
        img = pr.gen_image_color(size, size, bg)
        try:
            pr.image_draw_rectangle_lines(img, 0, 0, size, size, fg)
            pr.image_draw_line(img, 0, 0, size - 1, size - 1, fg)
            pr.image_draw_line(img, size - 1, 0, 0, size - 1, fg)
            tex = pr.load_texture_from_image(img)
        finally:
            pr.unload_image(img)
        if tex is not None:
            pr.set_texture_filter(tex, _point_filter_value())
        self._placeholder_tex = tex
        return tex

    def unload_placeholder(self) -> None:
        """Release the lazily-created placeholder texture if allocated."""
        if self._placeholder_tex is not None:
            tex = self._placeholder_tex
            self._placeholder_tex = None
            pr.unload_texture(tex)

    def _drop_entry(self, key: CacheKey, *, defer_unload: bool) -> None:
        entry = self._entries.pop(key, None)
        if entry is not None:
            if defer_unload:
                self._pending_unloads.append(entry.rt)
            else:
                pr.unload_render_texture(entry.rt)
        self._empty_entries.pop(key, None)

    def _drop_entries_for_slot(self, slot: str, *, defer_unload: bool) -> None:
        for key in list(self._entries.keys()):
            if key[1] == slot:
                self._drop_entry(key, defer_unload=defer_unload)
        for key in list(self._empty_entries.keys()):
            if key[1] == slot:
                self._empty_entries.pop(key, None)

    def _flush_pending_unloads(self) -> None:
        if not self._pending_unloads:
            return
        pending = list(self._pending_unloads)
        self._pending_unloads.clear()
        for rt in pending:
            pr.unload_render_texture(rt)

    def _invalidate_for_gids(
        self,
        doc: MapDocument,
        changed_gids: set[int],
        *,
        defer_unload: bool,
    ) -> None:
        """Drop only cached entries whose chunk/layer(s) reference ``changed_gids``."""
        if not changed_gids:
            return
        if self._mode == "per_layer":
            for key in list(self._entries.keys()):
                chunk = doc.chunks.get(key[0])
                arr = chunk.layers.get(key[1]) if chunk is not None else None
                if arr and any(gid in changed_gids for gid in arr):
                    self._drop_entry(key, defer_unload=defer_unload)
            for key in list(self._empty_entries.keys()):
                chunk = doc.chunks.get(key[0])
                arr = chunk.layers.get(key[1]) if chunk is not None else None
                if arr and any(gid in changed_gids for gid in arr):
                    self._empty_entries.pop(key, None)
            return

        plan = self._tier_plan or compute_layer_order_and_tiers(doc)
        for key in list(self._entries.keys()):
            ck, slot = key
            tier: TierName = slot  # type: ignore[assignment]
            chunk = doc.chunks.get(ck)
            if chunk is None:
                continue
            tier_layers = plan.layers_for_tier(tier)
            if any(
                (arr := chunk.layers.get(lid)) is not None
                and any(gid in changed_gids for gid in arr)
                for lid in tier_layers
            ):
                self._drop_entry(key, defer_unload=defer_unload)
        for key in list(self._empty_entries.keys()):
            ck, slot = key
            tier = slot  # type: ignore[assignment]
            chunk = doc.chunks.get(ck)
            if chunk is None:
                continue
            tier_layers = plan.layers_for_tier(tier)
            if any(
                (arr := chunk.layers.get(lid)) is not None
                and any(gid in changed_gids for gid in arr)
                for lid in tier_layers
            ):
                self._empty_entries.pop(key, None)

    def clear(self, *, defer_unload: bool = False) -> None:
        """Unload and clear all cached chunk render textures."""
        if defer_unload:
            for entry in self._entries.values():
                self._pending_unloads.append(entry.rt)
            self._entries.clear()
            self._empty_entries.clear()
        else:
            entries = list(self._entries.values())
            self._entries.clear()
            self._empty_entries.clear()
            for entry in entries:
                pr.unload_render_texture(entry.rt)
            self._flush_pending_unloads()
        self._tier_plan = None
        self._last_doc_rev = -1

    def dispose(self) -> None:
        """Release all GPU resources (chunk RTs + missing-asset placeholder)."""
        self.clear(defer_unload=False)
        self.unload_placeholder()
        self._last_doc = None
        self._last_doc_rev = -1
        self._last_assets_gen = -1
        self._last_tileset_ids = None
        self._last_layer_ysort.clear()

    def get_rt(self, key: CacheKey) -> Any | None:
        """Return a cached ``RenderTexture2D`` and mark it most-recently used."""
        entry = self._entries.get(key)
        if entry is None:
            return None
        self._entries.move_to_end(key)
        return entry.rt

    def _evict_to_cap(self) -> None:
        """Evict least-recently-used RTs until ``len(_entries) <= max_rts``.

        Must only be called outside ``begin_texture_mode``.
        """
        while len(self._entries) > self.max_rts:
            _old_key, entry = self._entries.popitem(last=False)
            pr.unload_render_texture(entry.rt)
            self.total_evictions += 1

    def sync(
        self,
        doc: MapDocument,
        *,
        assets_generation: int,
        defer_unload: bool = False,
    ) -> None:
        """Synchronize cache validity with ``doc`` and asset generation.

        When ``defer_unload=True``, stale RT handles are queued for release
        outside the active draw pass so ``_draw_map`` never destroys GPU state.
        """
        if not defer_unload:
            self._flush_pending_unloads()

        desired_mode = self.desired_mode_for(doc)
        layout = (
            max(1, int(doc.settings.tile_size[0])),
            max(1, int(doc.settings.tile_size[1])),
            max(1, int(doc.settings.chunk_size)),
        )

        # Document switched
        if doc is not self._last_doc:
            self.clear(defer_unload=defer_unload)
            self._last_doc = doc
            self._mode = desired_mode
            self._last_doc_rev = doc.revision
            self._last_global_visual_rev = doc.visual_global_rev
            self._last_assets_gen = assets_generation
            self._last_layout = layout
            self._last_active_layer = doc.active_layer_id
            self._last_layer_ysort = {
                lid: bool(meta.y_sort_enabled) for lid, meta in doc.layers.items()
            }
            self._last_tileset_ids = {
                gid: entry.asset_id for gid, entry in doc.tilesets.items()
            }
            self._tier_plan = (
                compute_layer_order_and_tiers(doc)
                if desired_mode == "three_tier"
                else None
            )
            return

        # Full invalidation triggers
        if (
            desired_mode != self._mode
            or layout != self._last_layout
            or doc.visual_global_rev != self._last_global_visual_rev
            or assets_generation != self._last_assets_gen
        ):
            self.clear(defer_unload=defer_unload)
            self._mode = desired_mode
            self._last_doc_rev = doc.revision
            self._last_global_visual_rev = doc.visual_global_rev
            self._last_assets_gen = assets_generation
            self._last_layout = layout
            self._last_active_layer = doc.active_layer_id
            self._last_layer_ysort = {
                lid: bool(meta.y_sort_enabled) for lid, meta in doc.layers.items()
            }
            self._last_tileset_ids = {
                gid: entry.asset_id for gid, entry in doc.tilesets.items()
            }
            self._tier_plan = (
                compute_layer_order_and_tiers(doc)
                if desired_mode == "three_tier"
                else None
            )
            return

        if (
            doc.revision == self._last_doc_rev
            and doc.active_layer_id == self._last_active_layer
        ):
            return

        # Invalidate only entries referencing added, removed, or reassigned GIDs.
        current_tilesets = {gid: entry.asset_id for gid, entry in doc.tilesets.items()}
        if (
            self._last_tileset_ids is not None
            and current_tilesets != self._last_tileset_ids
        ):
            changed_gids = {
                gid
                for gid in set(current_tilesets) | set(self._last_tileset_ids)
                if current_tilesets.get(gid) != self._last_tileset_ids.get(gid)
            }
            self._invalidate_for_gids(doc, changed_gids, defer_unload=defer_unload)
        self._last_tileset_ids = current_tilesets

        if self._mode == "per_layer":
            self._sync_per_layer(doc, defer_unload=defer_unload)
        else:
            self._sync_three_tier(doc, defer_unload=defer_unload)

        self._last_doc_rev = doc.revision
        self._last_active_layer = doc.active_layer_id

    def _sync_per_layer(self, doc: MapDocument, *, defer_unload: bool) -> None:
        current_ysort = {
            lid: bool(meta.y_sort_enabled) for lid, meta in doc.layers.items()
        }
        # Only y_sort toggle or layer removal invalidates a layer RT.
        # visible, opacity, and z_offset are applied at draw time (0 recache).
        invalid_layers: set[str] = set()
        for lid, was_ysort in self._last_layer_ysort.items():
            if lid not in current_ysort or current_ysort[lid] != was_ysort:
                invalid_layers.add(lid)
        for lid in invalid_layers:
            self._drop_entries_for_slot(lid, defer_unload=defer_unload)
        self._last_layer_ysort = current_ysort

        for key in list(self._entries.keys()):
            entry = self._entries[key]
            if (
                key[0] not in doc.chunks
                or doc.chunk_layer_rev(key[0], key[1]) > entry.baked_rev
            ):
                self._drop_entry(key, defer_unload=defer_unload)
        for key in list(self._empty_entries.keys()):
            if (
                key[0] not in doc.chunks
                or doc.chunk_layer_rev(key[0], key[1]) > self._empty_entries[key]
            ):
                self._empty_entries.pop(key, None)

    @staticmethod
    def _changed_tier_layer_ids(
        old_sig: tuple[Any, ...], new_sig: tuple[Any, ...]
    ) -> set[str]:
        """Return layer IDs added, removed, or whose baked opacity/order changed."""
        if not old_sig and not new_sig:
            return set()
        if (old_sig and isinstance(old_sig[0], tuple)) or (
            new_sig and isinstance(new_sig[0], tuple)
        ):
            old_map = dict(old_sig)
            new_map = dict(new_sig)
            changed = {
                lid
                for lid in set(old_map) | set(new_map)
                if old_map.get(lid) != new_map.get(lid)
            }
            # Order change among unchanged layers invalidates all layers in the tier.
            old_order = tuple(lid for lid, _op in old_sig if lid not in changed)
            new_order = tuple(lid for lid, _op in new_sig if lid not in changed)
            if old_order != new_order:
                changed.update(old_map.keys())
                changed.update(new_map.keys())
            return changed
        return set(old_sig) ^ set(new_sig)

    def _sync_three_tier(self, doc: MapDocument, *, defer_unload: bool) -> None:
        old_plan = self._tier_plan
        new_plan = compute_layer_order_and_tiers(doc)
        self._tier_plan = new_plan

        changed_by_tier: dict[TierName, set[str]] = {}
        drop_all_tiers: set[TierName] = set()
        for tier in _TIER_NAMES:
            if old_plan is None:
                drop_all_tiers.add(tier)
                continue
            old_sig = old_plan.sig_for_tier(tier)
            new_sig = new_plan.sig_for_tier(tier)
            if new_sig != old_sig:
                changed_by_tier[tier] = self._changed_tier_layer_ids(old_sig, new_sig)

        for tier in drop_all_tiers:
            self._drop_entries_for_slot(tier, defer_unload=defer_unload)

        for key in list(self._entries.keys()):
            ck, slot = key
            tier = cast("TierName", slot)
            tier_layers = new_plan.layers_for_tier(tier)
            if not tier_layers:
                self._drop_entry(key, defer_unload=defer_unload)
                continue
            chunk = doc.chunks.get(ck)
            if chunk is None:
                self._drop_entry(key, defer_unload=defer_unload)
                continue
            changed_lids = changed_by_tier.get(tier)
            if changed_lids and any(lid in chunk.layers for lid in changed_lids):
                self._drop_entry(key, defer_unload=defer_unload)
                continue
            entry = self._entries[key]
            if any(
                doc.chunk_layer_rev(ck, lid) > entry.baked_rev for lid in tier_layers
            ):
                self._drop_entry(key, defer_unload=defer_unload)

        for key in list(self._empty_entries.keys()):
            ck, slot = key
            tier = cast("TierName", slot)
            tier_layers = new_plan.layers_for_tier(tier)
            if not tier_layers:
                self._empty_entries.pop(key, None)
                continue
            chunk = doc.chunks.get(ck)
            if chunk is None:
                self._empty_entries.pop(key, None)
                continue
            changed_lids = changed_by_tier.get(tier)
            if changed_lids and any(lid in chunk.layers for lid in changed_lids):
                self._empty_entries.pop(key, None)
                continue
            baked_rev = self._empty_entries[key]
            if any(doc.chunk_layer_rev(ck, lid) > baked_rev for lid in tier_layers):
                self._empty_entries.pop(key, None)

    def prepare_bakes(
        self,
        doc: MapDocument,
        visible_chunks: Sequence[tuple[str, ChunkModel]],
        cam_center: tuple[float, float],
        gid_textures: dict[int, Any],
        *,
        assets_generation: int,
    ) -> int:
        """Bake missing visible chunk RTs up to ``max_bakes_per_frame``.

        MUST be called outside Raylib's active camera / main draw pass (ideally
        before ``window.begin_drawing()``).
        """
        self.last_frame_bakes = 0
        self.sync(doc, assets_generation=assets_generation, defer_unload=False)
        if not visible_chunks or self.max_bakes_per_frame <= 0:
            return 0

        tw = max(1, int(doc.settings.tile_size[0]))
        th = max(1, int(doc.settings.tile_size[1]))
        cs = max(1, int(doc.settings.chunk_size))
        px_w = cs * tw
        px_h = cs * th
        ts = (tw, th)
        cam_x, cam_y = cam_center

        # Precompute oversized flag once per GID so inner bake loops stay tight.
        gid_oversized: dict[int, bool] = {}
        for gid, tex in gid_textures.items():
            if tex is not None:
                _sx, _sy, sw, sh = tex.source_rect
                gid_oversized[gid] = tile_is_oversized(ts, sw, sh)
            else:
                gid_oversized[gid] = False

        candidates: list[tuple[float, CacheKey, ChunkModel, tuple[str, ...], bool]] = []
        if self._mode == "per_layer":
            for ck, chunk in visible_chunks:
                cx_w = (chunk.chunk_x + 0.5) * px_w
                cy_w = (chunk.chunk_y + 0.5) * px_h
                dist_sq = (cx_w - cam_x) ** 2 + (cy_w - cam_y) ** 2
                for lid, meta in doc.layers.items():
                    if not meta.visible or meta.y_sort_enabled:
                        continue
                    if meta.opacity <= 0.0:
                        continue
                    if lid not in chunk.layers:
                        continue
                    key: CacheKey = (ck, lid)
                    if key in self._entries or key in self._empty_entries:
                        self._entries.move_to_end(key) if key in self._entries else None
                        continue
                    candidates.append((dist_sq, key, chunk, (lid,), False))
        else:
            plan = self._tier_plan or compute_layer_order_and_tiers(doc)
            self._tier_plan = plan
            for ck, chunk in visible_chunks:
                cx_w = (chunk.chunk_x + 0.5) * px_w
                cy_w = (chunk.chunk_y + 0.5) * px_h
                dist_sq = (cx_w - cam_x) ** 2 + (cy_w - cam_y) ** 2
                for tier in _TIER_NAMES:
                    tier_layers = plan.layers_for_tier(tier)
                    if not tier_layers:
                        continue
                    # Active tier stays baked even if currently hidden so toggling
                    # visibility back on costs 0 recache.
                    if not any(lid in chunk.layers for lid in tier_layers):
                        continue
                    key = (ck, tier)
                    if key in self._entries or key in self._empty_entries:
                        self._entries.move_to_end(key) if key in self._entries else None
                        continue
                    apply_opacity = tier != "active"
                    candidates.append((dist_sq, key, chunk, tier_layers, apply_opacity))

        if not candidates:
            self._evict_to_cap()
            return 0

        candidates.sort(key=lambda item: item[0])
        baked = 0
        point_filter = _point_filter_value()
        clear_col = pr.Color(0, 0, 0, 0)
        white = pr.Color(255, 255, 255, 255)
        origin = pr.Vector2(0.0, 0.0)

        for _dist_sq, key, chunk, layer_ids, apply_opacity in candidates:
            if not self._has_bakeable_tile(chunk, layer_ids, gid_oversized):
                self._empty_entries[key] = doc.revision
                continue
            if baked >= self.max_bakes_per_frame:
                break

            # Create placeholder strictly outside begin_texture_mode to avoid
            # mid-FBO GPU texture upload / rlgl batch state disruption.
            placeholder: Any = self._placeholder_tex
            if placeholder is None and self._needs_placeholder(
                chunk, layer_ids, gid_textures, gid_oversized
            ):
                placeholder = self.get_placeholder_texture()

            rt = pr.load_render_texture(px_w, px_h)
            try:
                pr.begin_texture_mode(rt)
                try:
                    pr.clear_background(clear_col)
                    for lid in layer_ids:
                        arr = chunk.layers.get(lid)
                        if not arr:
                            continue
                        if apply_opacity:
                            meta = doc.layers[lid]
                            alpha = round(max(0.0, min(1.0, meta.opacity)) * 255.0)
                            if alpha <= 0:
                                continue
                            tint = (
                                white
                                if alpha == 255
                                else pr.Color(255, 255, 255, alpha)
                            )
                        else:
                            tint = white
                        self._bake_layer_tiles(
                            arr,
                            cs,
                            tw,
                            th,
                            ts,
                            tint,
                            gid_textures=gid_textures,
                            gid_oversized=gid_oversized,
                            origin=origin,
                            placeholder=placeholder,
                        )
                finally:
                    pr.end_texture_mode()
                pr.set_texture_filter(rt.texture, point_filter)
            except BaseException:
                pr.unload_render_texture(rt)
                raise

            self._entries[key] = _CacheEntry(
                rt=rt,
                baked_rev=doc.revision,
                width=px_w,
                height=px_h,
            )
            self._entries.move_to_end(key)
            baked += 1
            self.total_bakes += 1

        # Evict outside begin_texture_mode.
        self._evict_to_cap()
        self.last_frame_bakes = baked
        return baked

    @staticmethod
    def _has_bakeable_tile(
        chunk: ChunkModel,
        layer_ids: tuple[str, ...],
        gid_oversized: dict[int, bool],
    ) -> bool:
        for lid in layer_ids:
            arr = chunk.layers.get(lid)
            if not arr:
                continue
            for gid in arr:
                if gid == 0:
                    continue
                if not gid_oversized.get(gid, False):
                    return True
        return False

    @staticmethod
    def _needs_placeholder(
        chunk: ChunkModel,
        layer_ids: tuple[str, ...],
        gid_textures: dict[int, Any],
        gid_oversized: dict[int, bool],
    ) -> bool:
        for lid in layer_ids:
            arr = chunk.layers.get(lid)
            if not arr:
                continue
            for gid in arr:
                if gid == 0 or gid_oversized.get(gid, False):
                    continue
                if gid_textures.get(gid) is None:
                    return True
        return False

    def _bake_layer_tiles(
        self,
        arr: list[int],
        cs: int,
        tw: int,
        th: int,
        ts: tuple[int, int],
        tint: pr.Color,
        *,
        gid_textures: dict[int, Any],
        gid_oversized: dict[int, bool],
        origin: pr.Vector2,
        placeholder: Any,
    ) -> None:
        draw_tex_pro = pr.draw_texture_pro
        rect_cls = pr.Rectangle

        for idx, gid in enumerate(arr):
            if gid == 0 or gid_oversized.get(gid, False):
                continue
            col = idx % cs
            row = idx // cs
            tex = gid_textures.get(gid)
            if tex is not None:
                sx, sy, sw, sh = tex.source_rect
                dx, dy, dw, dh = tile_dest_rect(col, row, ts, sw, sh)
                draw_tex_pro(
                    tex.raw_texture,  # pyrefly: ignore [bad-argument-type]
                    rect_cls(float(sx), float(sy), float(sw), float(sh)),
                    rect_cls(float(dx), float(dy), float(dw), float(dh)),
                    origin,
                    0.0,
                    tint,
                )
                continue

            if placeholder is not None:
                draw_tex_pro(
                    placeholder,
                    rect_cls(
                        0.0,
                        0.0,
                        float(placeholder.width),
                        float(placeholder.height),
                    ),
                    rect_cls(
                        float(col * tw),
                        float(row * th),
                        float(tw),
                        float(th),
                    ),
                    origin,
                    0.0,
                    tint,
                )


def visible_chunk_range(
    view_rect: tuple[float, float, float, float],
    px_w: int,
    px_h: int,
    *,
    overhang: tuple[float, float] = (0.0, 0.0),
) -> tuple[int, int, int, int] | None:
    """Compute inclusive ``(min_cx, max_cx, min_cy, max_cy)`` using ``math.floor``."""
    left, top, right, bottom = view_rect
    if right <= left or bottom <= top or px_w <= 0 or px_h <= 0:
        return None
    over_x, over_y = overhang
    min_cx = math.floor((left - max(0.0, over_x)) / px_w)
    max_cx = math.floor(right / px_w)
    min_cy = math.floor(top / px_h)
    max_cy = math.floor((bottom + max(0.0, over_y)) / px_h)
    return (min_cx, max_cx, min_cy, max_cy)
