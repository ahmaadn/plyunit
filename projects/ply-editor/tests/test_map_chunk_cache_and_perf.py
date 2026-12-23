"""Unit tests for MapDocument caches, O(visible) culling, and adaptive MapChunkCache."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

EDITOR_ROOT = Path(__file__).resolve().parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.core.commands.map_commands import (  # noqa: E402
    AddLayerCommand,
    AddObjectCommand,
    AddTilesetEntriesCommand,
    DeleteLayerCommand,
    DeleteObjectsCommand,
    MoveObjectsCommand,
    PaintTilesCommand,
    UpdateLayerMetaCommand,
    UpdateMapSettingsCommand,
)
from scripts.core.models.map_document import (  # noqa: E402
    LayerMetaModel,
    MapDocument,
    MapObjectModel,
    TilesetEntryModel,
)
from scripts.editor_nodes import (  # noqa: E402
    map_canvas as map_canvas_mod,
    map_chunk_cache as map_chunk_cache_mod,
)
from tests.conftest import make_map_canvas  # noqa: E402
from tests.conftest import make_map_canvas  # noqa: E402
from tests.conftest import make_map_canvas  # noqa: E402
from scripts.editor_nodes.map_canvas import MapCanvas  # noqa: E402
from scripts.editor_nodes.map_chunk_cache import (  # noqa: E402
    PER_LAYER_CACHE_THRESHOLD,
    MapChunkCache,
    visible_chunk_range,
)
from scripts.services.asset_service import AssetService  # noqa: E402


class _FakeRaylibRecorder:
    """Headless pyray stub tracking RT lifecycle, texture-mode nesting, and draws."""

    def __init__(self) -> None:
        self.in_texture_mode: bool = False
        self.texture_mode_calls: int = 0
        self.loaded_rts: list[SimpleNamespace] = []
        self.unloaded_rts: list[SimpleNamespace] = []
        self.unloaded_during_tex_mode: int = 0
        self.placeholder_creates: int = 0
        self.placeholder_created_during_tex_mode: int = 0
        self.placeholder_unloads: int = 0
        self.draw_tex_calls: list[tuple[Any, Any, Any, Any, float, Any]] = []
        self.draw_circle_calls: list[Any] = []
        self.draw_text_calls: list[Any] = []
        self.next_rt_id: int = 1
        self.TextureFilter = SimpleNamespace(TEXTURE_FILTER_POINT=0)

    def Color(self, r: int, g: int, b: int, a: int) -> SimpleNamespace:
        return SimpleNamespace(r=r, g=g, b=b, a=a)

    def Rectangle(
        self, x: float, y: float, w: float, h: float
    ) -> tuple[float, float, float, float]:
        return (x, y, w, h)

    def Vector2(self, x: float, y: float) -> tuple[float, float]:
        return (x, y)

    def rl_set_texture(self, _tex_id: int) -> None:
        pass

    def draw_rectangle(self, *_args: Any) -> None:
        pass

    def draw_rectangle_lines_ex(self, *_args: Any) -> None:
        pass

    def draw_circle(self, *args: Any) -> None:
        self.draw_circle_calls.append(args)

    def draw_circle_lines(self, *_args: Any) -> None:
        pass

    def draw_text(self, *args: Any) -> None:
        self.draw_text_calls.append(args)

    def gen_image_color(self, w: int, h: int, _col: Any) -> SimpleNamespace:
        self.placeholder_creates += 1
        if self.in_texture_mode:
            self.placeholder_created_during_tex_mode += 1
        return SimpleNamespace(width=w, height=h)

    def image_draw_rectangle_lines(self, *_args: Any) -> None:
        pass

    def image_draw_line(self, *_args: Any) -> None:
        pass

    def load_texture_from_image(self, img: Any) -> SimpleNamespace:
        return SimpleNamespace(kind="placeholder", width=img.width, height=img.height)

    def unload_image(self, _img: Any) -> None:
        pass

    def unload_texture(self, tex: Any) -> None:
        if getattr(tex, "kind", None) == "placeholder":
            self.placeholder_unloads += 1

    def set_texture_filter(self, _tex: Any, _filt: int) -> None:
        pass

    def load_render_texture(self, w: int, h: int) -> SimpleNamespace:
        rt_id = self.next_rt_id
        self.next_rt_id += 1
        rt = SimpleNamespace(
            id=rt_id,
            width=w,
            height=h,
            texture=SimpleNamespace(kind="rt", rt_id=rt_id, width=w, height=h),
        )
        self.loaded_rts.append(rt)
        return rt

    def unload_render_texture(self, rt: Any) -> None:
        if self.in_texture_mode:
            self.unloaded_during_tex_mode += 1
        self.unloaded_rts.append(rt)

    def begin_texture_mode(self, _rt: Any) -> None:
        assert not self.in_texture_mode, "nested begin_texture_mode detected"
        self.in_texture_mode = True
        self.texture_mode_calls += 1

    def end_texture_mode(self) -> None:
        assert self.in_texture_mode, "end_texture_mode without begin_texture_mode"
        self.in_texture_mode = False

    def clear_background(self, _col: Any) -> None:
        pass

    def draw_texture_pro(
        self,
        tex: Any,
        src: Any,
        dest: Any,
        origin: Any,
        rot: float,
        tint: Any,
    ) -> None:
        self.draw_tex_calls.append((tex, src, dest, origin, rot, tint))


def _make_tex(asset_id: str, w: int = 16, h: int = 16) -> SimpleNamespace:
    return SimpleNamespace(
        texture_id=asset_id,
        source_rect=(0.0, 0.0, float(w), float(h)),
        raw_texture=SimpleNamespace(kind="asset", asset_id=asset_id, width=w, height=h),
    )


def _make_doc_with_layers(
    layer_count: int,
    *,
    tile_size: tuple[int, int] = (16, 16),
    chunk_size: int = 4,
) -> MapDocument:
    doc = MapDocument.new_empty()
    doc.settings.tile_size = tile_size
    doc.settings.chunk_size = chunk_size
    doc.layers = {
        str(i): LayerMetaModel(name=f"Layer {i}") for i in range(1, layer_count + 1)
    }
    doc.active_layer_id = "1"
    doc.tilesets[1] = TilesetEntryModel(gid=1, asset_id="tile_a")
    doc.tilesets[2] = TilesetEntryModel(gid=2, asset_id="tile_big")
    return doc


def _setup_canvas(
    monkeypatch: pytest.MonkeyPatch,
    doc: MapDocument,
    fake_pr: _FakeRaylibRecorder,
    *,
    textures: dict[str, Any] | None = None,
    view_rect: tuple[float, float, float, float] = (0.0, 0.0, 256.0, 256.0),
    cache: MapChunkCache | None = None,
    assets: Any = None,
) -> MapCanvas:
    import scripts.editor_nodes._map_render as map_render_mod
    monkeypatch.setattr(map_render_mod, "pr", fake_pr)
    monkeypatch.setattr(map_chunk_cache_mod, "pr", fake_pr)
    canvas = make_map_canvas(chunk_cache=cache)
    cam = MagicMock()
    cam.get_view_rect.return_value = view_rect
    cam.effective_zoom.return_value = 1.0
    canvas.camera = cam
    canvas.grid = MagicMock()
    canvas._grid_toggles = MagicMock(return_value=None)  # type: ignore[method-assign]
    if assets is None:
        tex_map = textures if textures is not None else {"tile_a": _make_tex("tile_a")}
        assets = SimpleNamespace(
            generation=0,
            try_get_asset=lambda aid: tex_map.get(aid),
        )
    canvas.assets = assets
    monkeypatch.setattr(MapCanvas, "document", property(lambda _self: doc))
    return canvas


# ---------------------------------------------------------------------------
# 1. Quick CPU wins: MapDocument caches, O(visible) culling, object culling
# ---------------------------------------------------------------------------


def test_map_document_caches_tile_count_and_bounds_by_revision() -> None:
    doc = _make_doc_with_layers(2, tile_size=(16, 24), chunk_size=4)
    # Initial empty state
    assert doc.total_tile_count() == 0
    assert doc.map_world_bounds() == (0.0, 0.0, 64.0, 96.0)

    # Cached hits preserve exact result object without recomputing
    first_bounds = doc.map_world_bounds()
    assert doc.map_world_bounds() is first_bounds
    assert doc._tile_count_rev == doc.revision

    # Direct set_tile bumps revision and invalidates caches
    prev_rev = doc.revision
    doc.set_tile("1", 0, 0, 1)
    assert doc.revision > prev_rev
    assert doc.total_tile_count() == 1
    assert doc.map_world_bounds() == (0.0, 0.0, 64.0, 96.0)

    # Negative chunk updates bounds cleanly
    cmd = PaintTilesCommand(doc=doc, changes={("1", -1, -1): (0, 1)})
    cmd.execute()
    assert doc.total_tile_count() == 2
    assert doc.map_world_bounds() == (-64.0, -96.0, 128.0, 192.0)

    # Undo invalidates again
    cmd.undo()
    assert doc.total_tile_count() == 1
    assert doc.map_world_bounds() == (0.0, 0.0, 64.0, 96.0)

    # Object add/move/delete invalidate bounds cleanly
    add_obj = AddObjectCommand(
        doc=doc, obj=MapObjectModel(type="spawn", world_x=320.0, world_y=240.0)
    )
    add_obj.execute()
    assert doc.map_world_bounds() == (0.0, 0.0, 336.0, 264.0)

    mv_obj = MoveObjectsCommand(doc=doc, moves={0: ((320.0, 240.0), (500.0, 400.0))})
    mv_obj.execute()
    assert doc.map_world_bounds() == (0.0, 0.0, 516.0, 424.0)

    del_obj = DeleteObjectsCommand(doc=doc, indices=[0])
    del_obj.execute()
    assert doc.map_world_bounds() == (0.0, 0.0, 64.0, 96.0)

    # Settings change invalidates bounds even with direct mutation
    doc.settings.tile_size = (32, 32)
    assert doc.map_world_bounds() == (0.0, 0.0, 128.0, 128.0)

    # UpdateMapSettingsCommand updates bounds & global visual rev
    old_s = doc.settings.clone()
    new_s = doc.settings.clone()
    new_s.chunk_size = 8
    g_rev_before = doc.visual_global_rev
    upd = UpdateMapSettingsCommand(doc=doc, old_settings=old_s, new_settings=new_s)
    upd.execute()
    assert doc.visual_global_rev > g_rev_before
    assert doc.map_world_bounds() == (0.0, 0.0, 256.0, 256.0)

    # Layer copy & delete update tile count
    add_l = AddLayerCommand(
        doc=doc,
        layer_id="3",
        meta=LayerMetaModel(name="Copy"),
        copy_from_layer_id="1",
    )
    add_l.execute()
    assert doc.total_tile_count() == 2
    del_l = DeleteLayerCommand(doc=doc, layer_id="3")
    del_l.execute()
    assert doc.total_tile_count() == 1
    del_l.undo()
    assert doc.total_tile_count() == 2


def test_visible_chunk_range_negative_coords_and_overhang() -> None:
    # Chunk size 64x48 (non-square)
    assert visible_chunk_range((-10.0, -5.0, 63.0, 47.0), 64, 48) == (-1, 0, -1, 0)
    assert visible_chunk_range((0.0, 0.0, 0.0, 100.0), 64, 48) is None
    assert visible_chunk_range((10.0, 10.0, 5.0, 50.0), 64, 48) is None

    # Oversized overhang widens left (min_cx) and down (max_cy)
    assert visible_chunk_range(
        (64.0, 0.0, 127.0, 47.0), 64, 48, overhang=(32.0, 24.0)
    ) == (
        0,
        1,
        0,
        1,
    )

    doc = _make_doc_with_layers(1, tile_size=(16, 16), chunk_size=4)
    doc.set_tile("1", -1, -1, 1)  # chunk -1,-1
    doc.set_tile("1", 0, 0, 1)  # chunk 0,0
    doc.set_tile("1", 20, 20, 1)  # chunk 5,5 (outside viewport)

    pairs = MapCanvas._collect_visible_chunks(
        doc, (-32.0, -32.0, 32.0, 32.0), 64, 64, (0.0, 0.0)
    )
    keys = {k for k, _c in pairs}
    assert keys == {"-1,-1", "0,0"}


def test_objects_overlay_culls_outside_viewport(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_pr = _FakeRaylibRecorder()
    doc = _make_doc_with_layers(1)
    doc.objects = [
        MapObjectModel(type="inside", world_x=50.0, world_y=50.0),
        MapObjectModel(
            type="label_bleed", world_x=-40.0, world_y=50.0
        ),  # label extends right into [0, 100]
        MapObjectModel(type="far_away", world_x=5000.0, world_y=5000.0),
    ]
    canvas = _setup_canvas(
        monkeypatch, doc, fake_pr, view_rect=(0.0, 0.0, 100.0, 100.0)
    )
    canvas._draw_objects_overlay(doc, 1.0, 1.0, view_rect=(0.0, 0.0, 100.0, 100.0))
    drawn_labels = [call[0] for call in fake_pr.draw_text_calls]
    assert "inside" in drawn_labels
    assert "label_bleed" in drawn_labels
    assert "far_away" not in drawn_labels


# ---------------------------------------------------------------------------
# 2. Adaptive Chunk RenderTexture2D Cache: per-layer (<=8) vs 3-tier (>8)
# ---------------------------------------------------------------------------


def test_per_layer_mode_zero_recache_on_vis_opacity_zoffset_and_nonsquare_rt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_pr = _FakeRaylibRecorder()
    doc = _make_doc_with_layers(
        PER_LAYER_CACHE_THRESHOLD, tile_size=(24, 16), chunk_size=4
    )
    doc.set_tile("1", 0, 0, 1)
    doc.set_tile("2", 0, 0, 1)
    doc.set_tile("1", 4, 0, 1)  # second chunk "1,0"

    canvas = _setup_canvas(
        monkeypatch, doc, fake_pr, view_rect=(0.0, 0.0, 256.0, 256.0)
    )
    baked = canvas.prepare_cache()
    assert canvas.chunk_cache.mode == "per_layer"
    assert baked == 3  # (0,0;l1), (0,0;l2), (1,0;l1)
    assert canvas.chunk_cache.rt_count == 3
    # Non-square RT dimensions: 4*24=96, 4*16=64
    assert all((rt.width, rt.height) == (96, 64) for rt in fake_pr.loaded_rts)

    # Toggle visibility, opacity, and z_offset -> 0 recache
    old_meta = doc.layers["1"].clone()
    new_meta = old_meta.clone()
    new_meta.opacity = 0.4
    new_meta.z_offset = 5
    UpdateLayerMetaCommand(
        doc=doc, layer_id="1", old_meta=old_meta, new_meta=new_meta
    ).execute()
    assert canvas.prepare_cache() == 0

    hidden_meta = new_meta.clone()
    hidden_meta.visible = False
    UpdateLayerMetaCommand(
        doc=doc, layer_id="1", old_meta=new_meta, new_meta=hidden_meta
    ).execute()
    assert canvas.prepare_cache() == 0

    # Re-show -> still 0 recache!
    UpdateLayerMetaCommand(
        doc=doc, layer_id="1", old_meta=hidden_meta, new_meta=new_meta
    ).execute()
    assert canvas.prepare_cache() == 0

    # Paint 1 cell in (0,0; layer 2) -> ONLY that single RT re-bakes!
    total_before = canvas.chunk_cache.total_bakes
    PaintTilesCommand(doc=doc, changes={("2", 1, 0): (0, 1)}).execute()
    assert canvas.prepare_cache() == 1
    assert canvas.chunk_cache.total_bakes == total_before + 1
    assert len(fake_pr.unloaded_rts) == 1

    # Draw uses vertical flip (source.height < 0) and skips begin_texture_mode.
    tex_mode_before = fake_pr.texture_mode_calls
    fake_pr.draw_tex_calls.clear()
    canvas._draw_map(MagicMock())
    assert fake_pr.texture_mode_calls == tex_mode_before
    rt_draws = [
        c for c in fake_pr.draw_tex_calls if getattr(c[0], "kind", None) == "rt"
    ]
    assert len(rt_draws) == 3
    assert all(c[1][3] < 0 for c in rt_draws)  # source.height negative flip


def test_mode_switch_unloads_all_old_rts(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_pr = _FakeRaylibRecorder()
    doc = _make_doc_with_layers(8)  # per_layer
    doc.set_tile("1", 0, 0, 1)
    doc.set_tile("2", 0, 0, 1)
    canvas = _setup_canvas(monkeypatch, doc, fake_pr)
    assert canvas.prepare_cache() == 2
    assert canvas.chunk_cache.mode == "per_layer"
    assert canvas.chunk_cache.rt_count == 2

    # Add 9th layer -> switches to three_tier and unloads all 2 old RTs
    AddLayerCommand(doc=doc, layer_id="9", meta=LayerMetaModel(name="L9")).execute()
    doc.active_layer_id = "2"
    baked = canvas.prepare_cache()
    assert canvas.chunk_cache.mode == "three_tier"
    assert len(fake_pr.unloaded_rts) == 2
    # Layer 1 is below, layer 2 is active, nothing painted above -> 2 tier RTs
    assert baked == 2
    assert canvas.chunk_cache.rt_count == 2

    # Remove 9th layer -> switches back to per_layer and unloads old 3-tier RTs
    DeleteLayerCommand(doc=doc, layer_id="9").execute()
    canvas.prepare_cache()
    assert canvas.chunk_cache.mode == "per_layer"
    assert len(fake_pr.unloaded_rts) == 4


def test_three_tier_partial_invalidation_and_realtime_active_opacity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_pr = _FakeRaylibRecorder()
    doc = _make_doc_with_layers(10)
    doc.set_tile("1", 0, 0, 1)  # below
    doc.set_tile("5", 0, 0, 1)  # active
    doc.set_tile("9", 0, 0, 1)  # above
    doc.set_tile("5", 4, 0, 1)  # second chunk active
    doc.active_layer_id = "5"

    canvas = _setup_canvas(
        monkeypatch, doc, fake_pr, view_rect=(0.0, 0.0, 256.0, 256.0)
    )
    baked = canvas.prepare_cache()
    assert canvas.chunk_cache.mode == "three_tier"
    # Chunk 0,0 has below+active+above (3), chunk 1,0 has active (1)
    assert baked == 4
    assert canvas.chunk_cache.rt_count == 4

    # Active layer opacity change -> 0 recache, tint.a reflects opacity at draw time
    old_a = doc.layers["5"].clone()
    new_a = old_a.clone()
    new_a.opacity = 0.5
    UpdateLayerMetaCommand(
        doc=doc, layer_id="5", old_meta=old_a, new_meta=new_a
    ).execute()
    assert canvas.prepare_cache() == 0

    fake_pr.draw_tex_calls.clear()
    canvas._draw_map(MagicMock())
    alphas = sorted(
        c[5].a for c in fake_pr.draw_tex_calls if getattr(c[0], "kind", None) == "rt"
    )
    assert alphas == [128, 128, 255, 255]

    # Painting 1 tile on active layer in chunk 0,0 ONLY invalidates ("0,0", "active")
    unloaded_before = len(fake_pr.unloaded_rts)
    PaintTilesCommand(doc=doc, changes={("5", 1, 0): (0, 1)}).execute()
    assert canvas.prepare_cache() == 1
    assert len(fake_pr.unloaded_rts) == unloaded_before + 1

    # Editing inactive "below" layer opacity ONLY invalidates "below" tier
    unloaded_before = len(fake_pr.unloaded_rts)
    old_b = doc.layers["1"].clone()
    new_b = old_b.clone()
    new_b.opacity = 0.3
    UpdateLayerMetaCommand(
        doc=doc, layer_id="1", old_meta=old_b, new_meta=new_b
    ).execute()
    assert canvas.prepare_cache() == 1
    assert len(fake_pr.unloaded_rts) == unloaded_before + 1

    # Switching active_layer_id updates tier assignments cleanly
    above_rt_before = canvas.chunk_cache.get_rt(("0,0", "above"))
    assert above_rt_before is not None
    doc.active_layer_id = "6"
    rebaked = canvas.prepare_cache()
    # Layer 5 moved into below -> below & active invalidated; above ("9") stays cached!
    assert rebaked >= 2
    assert canvas.chunk_cache.get_rt(("0,0", "above")) is above_rt_before


def test_oversized_and_ysort_excluded_from_flat_rts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_pr = _FakeRaylibRecorder()
    doc = _make_doc_with_layers(9, tile_size=(16, 16), chunk_size=4)
    doc.active_layer_id = "5"
    # Layer 1 has only normal tiles -> baked in below
    doc.set_tile("1", 0, 0, 1)
    # Layer 5 (active) has only oversized tile (32x48) -> no active RT.
    doc.set_tile("5", 1, 2, 2)
    # Layer 6 is y_sort_enabled=True -> excluded from flat RTs & drawn Y-sorted!
    doc.layers["6"].y_sort_enabled = True
    doc.set_tile("6", 0, 3, 1)
    doc.set_tile("6", 1, 1, 1)

    textures = {
        "tile_a": _make_tex("tile_a", 16, 16),
        "tile_big": _make_tex("tile_big", 32, 48),
    }
    canvas = _setup_canvas(monkeypatch, doc, fake_pr, textures=textures)
    baked = canvas.prepare_cache()
    assert canvas.chunk_cache.mode == "three_tier"
    # Only "below" RT allocated; active (oversized-only) & y_sort excluded.
    assert baked == 1
    assert canvas.chunk_cache.get_rt(("0,0", "below")) is not None
    assert canvas.chunk_cache.get_rt(("0,0", "active")) is None

    fake_pr.draw_tex_calls.clear()
    canvas._draw_map(MagicMock())
    asset_draws = [
        c for c in fake_pr.draw_tex_calls if getattr(c[0], "kind", None) == "asset"
    ]
    # Bottom-left anchor: col=1, row=2, tw=16, th=16, h=48 -> y=3*16-48=0.
    big_draws = [c for c in asset_draws if c[0].asset_id == "tile_big"]
    assert len(big_draws) == 1
    assert big_draws[0][2] == (16.0, 0.0, 32.0, 48.0)
    # y_sort layer drawn sorted by Y ascending (row 1 before row 3)
    ysort_draws = [c for c in asset_draws if c[0].asset_id == "tile_a"]
    assert [c[2][1] for c in ysort_draws] == [16.0, 48.0]


def test_bake_budget_prioritizes_closest_chunks_with_safe_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_pr = _FakeRaylibRecorder()
    doc = _make_doc_with_layers(1, tile_size=(16, 16), chunk_size=4)
    # Create 10 chunks along x axis
    for cx in range(10):
        doc.set_tile("1", cx * 4, 0, 1)

    cache = MapChunkCache(max_bakes_per_frame=3)
    canvas = _setup_canvas(
        monkeypatch,
        doc,
        fake_pr,
        view_rect=(0.0, 0.0, 640.0, 64.0),  # center x = 320 -> chunk 4/5 closest
        cache=cache,
    )
    baked_1 = canvas.prepare_cache()
    assert baked_1 == 3
    assert cache.rt_count == 3
    # Closest chunks to x=320 are chunks 4 (center 288), 5 (center 352), 3/6
    assert cache.get_rt(("4,0", "1")) is not None
    assert cache.get_rt(("5,0", "1")) is not None

    # Draw renders both cached RTs (3) and unbaked fallback tiles (7) cleanly
    fake_pr.draw_tex_calls.clear()
    canvas._draw_map(MagicMock())
    rt_draws = [
        c for c in fake_pr.draw_tex_calls if getattr(c[0], "kind", None) == "rt"
    ]
    fallback_draws = [
        c for c in fake_pr.draw_tex_calls if getattr(c[0], "kind", None) == "asset"
    ]
    assert len(rt_draws) == 3
    assert len(fallback_draws) == 7

    # Subsequent frames finish baking progressively
    assert canvas.prepare_cache() == 3
    assert canvas.prepare_cache() == 3
    assert canvas.prepare_cache() == 1
    assert cache.rt_count == 10


def test_lru_eviction_never_runs_inside_texture_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_pr = _FakeRaylibRecorder()
    doc = _make_doc_with_layers(1, tile_size=(16, 16), chunk_size=4)
    for cx in range(8):
        doc.set_tile("1", cx * 4, 0, 1)

    cache = MapChunkCache(max_rts=4, max_bakes_per_frame=8)
    canvas = _setup_canvas(
        monkeypatch,
        doc,
        fake_pr,
        view_rect=(0.0, 0.0, 512.0, 64.0),
        cache=cache,
    )
    canvas.prepare_cache()
    assert cache.rt_count == 4
    assert cache.total_evictions == 4
    assert len(fake_pr.unloaded_rts) == 4
    assert fake_pr.unloaded_during_tex_mode == 0


def test_asset_refresh_reset_doc_switch_and_deferred_unload(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_pr = _FakeRaylibRecorder()
    assets = AssetService(tmp_path)
    tex_a = _make_tex("tile_a")
    monkeypatch.setattr(
        assets, "try_get_asset", lambda aid: tex_a if aid == "tile_a" else None
    )

    doc1 = _make_doc_with_layers(1)
    doc1.set_tile("1", 0, 0, 1)
    canvas = _setup_canvas(monkeypatch, doc1, fake_pr, assets=assets)
    assert canvas.prepare_cache() == 1
    assert canvas.chunk_cache.rt_count == 1

    # AssetService generation bump (refresh / clear / unload / rename) invalidates cache
    assets.clear_all()
    assert assets.generation == 1
    assert canvas.prepare_cache() == 1
    assert len(fake_pr.unloaded_rts) == 1

    # Edit during draw pass uses defer_unload=True -> never unloads inside _draw_map
    unloaded_before_draw = len(fake_pr.unloaded_rts)
    PaintTilesCommand(doc=doc1, changes={("1", 1, 0): (0, 1)}).execute()
    canvas._draw_map(MagicMock())
    assert len(fake_pr.unloaded_rts) == unloaded_before_draw
    assert canvas.chunk_cache.rt_count == 0
    # Flushed on next prepare_cache outside draw pass
    canvas.prepare_cache()
    assert len(fake_pr.unloaded_rts) == unloaded_before_draw + 1

    # MapCanvas.reset() unloads all RTs
    unloaded_before_reset = len(fake_pr.unloaded_rts)
    canvas.reset()
    assert canvas.chunk_cache.rt_count == 0
    assert len(fake_pr.unloaded_rts) == unloaded_before_reset + 1

    # Document switch unloads previous doc's RTs
    assert canvas.prepare_cache() == 1
    doc2 = _make_doc_with_layers(1)
    doc2.set_tile("1", 0, 0, 1)
    monkeypatch.setattr(MapCanvas, "document", property(lambda _self: doc2))
    unloaded_before_switch = len(fake_pr.unloaded_rts)
    assert canvas.prepare_cache() == 1
    assert len(fake_pr.unloaded_rts) == unloaded_before_switch + 1

    # Placeholder single creation & clean unload on disable/dispose, recreates lazily
    doc2.set_tile("1", 2, 0, 99)  # missing gid
    AddTilesetEntriesCommand(
        doc=doc2, entries=[TilesetEntryModel(gid=99, asset_id="missing_x")]
    ).execute()
    canvas.prepare_cache()
    assert fake_pr.placeholder_creates == 1
    assert fake_pr.placeholder_created_during_tex_mode == 0
    canvas.chunk_cache.dispose()
    assert fake_pr.placeholder_unloads == 1
    assert canvas.chunk_cache.placeholder_texture is None
    assert canvas.chunk_cache.get_placeholder_texture() is not None
    assert fake_pr.placeholder_creates == 2


# ---------------------------------------------------------------------------
# 3. Regression tests for review findings
# ---------------------------------------------------------------------------


def test_three_tier_ysort_z_order_matches_draw_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_pr = _FakeRaylibRecorder()
    doc = _make_doc_with_layers(9, tile_size=(16, 16), chunk_size=4)
    doc.active_layer_id = "5"

    # Below side: layer 1 y_sort (z=-10), layer 2 flat (z=0), layer 3 y_sort (z=0)
    doc.layers["1"].y_sort_enabled = True
    doc.layers["1"].z_offset = -10
    doc.layers["3"].y_sort_enabled = True
    # Above side: layer 6 y_sort (z=1), layer 7 flat (z=2), layer 8 y_sort (z=10)
    doc.layers["6"].y_sort_enabled = True
    doc.layers["6"].z_offset = 1
    doc.layers["7"].z_offset = 2
    doc.layers["8"].y_sort_enabled = True
    doc.layers["8"].z_offset = 10

    doc.tilesets[10] = TilesetEntryModel(gid=10, asset_id="b_ys_pre")
    doc.tilesets[11] = TilesetEntryModel(gid=11, asset_id="b_flat")
    doc.tilesets[12] = TilesetEntryModel(gid=12, asset_id="b_ys_post")
    doc.tilesets[13] = TilesetEntryModel(gid=13, asset_id="a_ys_pre")
    doc.tilesets[14] = TilesetEntryModel(gid=14, asset_id="a_flat")
    doc.tilesets[15] = TilesetEntryModel(gid=15, asset_id="a_ys_post")

    doc.set_tile("1", 0, 0, 10)
    doc.set_tile("2", 0, 0, 11)
    doc.set_tile("3", 0, 0, 12)
    doc.set_tile("6", 0, 0, 13)
    doc.set_tile("7", 0, 0, 14)
    doc.set_tile("8", 0, 0, 15)

    textures = {
        aid: _make_tex(aid, 16, 16)
        for aid in (
            "b_ys_pre",
            "b_flat",
            "b_ys_post",
            "a_ys_pre",
            "a_flat",
            "a_ys_post",
        )
    }
    canvas = _setup_canvas(monkeypatch, doc, fake_pr, textures=textures)
    baked = canvas.prepare_cache()
    assert canvas.chunk_cache.mode == "three_tier"
    # Only flat below (layer 2) and flat above (layer 7) get RTs.
    assert baked == 2
    below_rt = canvas.chunk_cache.get_rt(("0,0", "below"))
    above_rt = canvas.chunk_cache.get_rt(("0,0", "above"))
    assert below_rt is not None and above_rt is not None

    fake_pr.draw_tex_calls.clear()
    canvas._draw_map(MagicMock())

    order: list[str] = []
    for tex, *_rest in fake_pr.draw_tex_calls:
        if getattr(tex, "kind", None) == "asset":
            order.append(tex.asset_id)
        elif getattr(tex, "kind", None) == "rt":
            if tex.rt_id == below_rt.id:
                order.append("rt:below")
            elif tex.rt_id == above_rt.id:
                order.append("rt:above")

    assert order == [
        "b_ys_pre",
        "rt:below",
        "b_ys_post",
        "a_ys_pre",
        "rt:above",
        "a_ys_post",
    ]


@pytest.mark.parametrize("layer_count", [2, 9])
def test_oversized_tile_draws_after_neighbor_chunk_rt(
    monkeypatch: pytest.MonkeyPatch, layer_count: int
) -> None:
    fake_pr = _FakeRaylibRecorder()
    doc = _make_doc_with_layers(layer_count, tile_size=(16, 16), chunk_size=4)
    doc.active_layer_id = "1"
    # Chunk (0,0) has a normal tile and a 32x32 oversized tile extending into (1,0)
    doc.set_tile("1", 0, 0, 1)
    doc.set_tile("1", 3, 0, 2)
    # Chunk (1,0) has a normal tile (whose RT would cover overhang if interleaved)
    doc.set_tile("1", 4, 0, 1)

    textures = {
        "tile_a": _make_tex("tile_a", 16, 16),
        "tile_big": _make_tex("tile_big", 32, 32),
    }
    canvas = _setup_canvas(
        monkeypatch,
        doc,
        fake_pr,
        textures=textures,
        view_rect=(0.0, 0.0, 256.0, 128.0),
    )
    assert canvas.prepare_cache() == 2

    fake_pr.draw_tex_calls.clear()
    canvas._draw_map(MagicMock())

    rt_indices = [
        i
        for i, call in enumerate(fake_pr.draw_tex_calls)
        if getattr(call[0], "kind", None) == "rt"
    ]
    big_indices = [
        i
        for i, call in enumerate(fake_pr.draw_tex_calls)
        if getattr(call[0], "kind", None) == "asset" and call[0].asset_id == "tile_big"
    ]
    assert len(rt_indices) == 2
    assert len(big_indices) == 1
    assert big_indices[0] > max(rt_indices)


def test_tileset_add_and_remove_invalidate_only_affected_rts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_pr = _FakeRaylibRecorder()
    doc = _make_doc_with_layers(2, tile_size=(16, 16), chunk_size=4)
    # Chunk 0,0 has valid gid 1; chunk 1,0 has initially-missing gid 5.
    doc.set_tile("1", 0, 0, 1)
    doc.set_tile("1", 4, 0, 5)

    canvas = _setup_canvas(
        monkeypatch, doc, fake_pr, view_rect=(0.0, 0.0, 256.0, 128.0)
    )
    assert canvas.prepare_cache() == 2
    assert fake_pr.placeholder_creates == 1
    assert fake_pr.placeholder_created_during_tex_mode == 0
    rt_00 = canvas.chunk_cache.get_rt(("0,0", "1"))
    rt_10 = canvas.chunk_cache.get_rt(("1,0", "1"))
    assert rt_00 is not None and rt_10 is not None

    # Adding an UNUSED gid 42 invalidates 0 RTs.
    AddTilesetEntriesCommand(
        doc=doc, entries=[TilesetEntryModel(gid=42, asset_id="tile_unused")]
    ).execute()
    assert canvas.prepare_cache() == 0
    assert canvas.chunk_cache.get_rt(("0,0", "1")) is rt_00
    assert canvas.chunk_cache.get_rt(("1,0", "1")) is rt_10

    # Adding gid 5 invalidates ONLY chunk ("1,0", "1"), leaving ("0,0", "1") intact.
    AddTilesetEntriesCommand(
        doc=doc, entries=[TilesetEntryModel(gid=5, asset_id="tile_a")]
    ).execute()
    assert canvas.prepare_cache() == 1
    assert canvas.chunk_cache.get_rt(("0,0", "1")) is rt_00
    assert canvas.chunk_cache.get_rt(("1,0", "1")) is not rt_10

    # Direct removal of gid 5 invalidates ONLY chunk ("1,0", "1").
    rt_10_new = canvas.chunk_cache.get_rt(("1,0", "1"))
    doc.tilesets.pop(5)
    doc.mark_dirty()
    assert canvas.prepare_cache() == 1
    assert canvas.chunk_cache.get_rt(("0,0", "1")) is rt_00
    assert canvas.chunk_cache.get_rt(("1,0", "1")) is not rt_10_new


def test_visible_chunk_range_tight_overhang_and_frame_tex_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # left=32, over_x=16, px_w=64 -> floor((32-16)/64)=0 (no extra phantom chunk -1).
    assert visible_chunk_range(
        (32.0, 0.0, 96.0, 64.0), 64, 64, overhang=(16.0, 0.0)
    ) == (0, 1, 0, 1)

    # Frame texture cache invalidates when (tw, th) changes even without rev bump.
    fake_pr = _FakeRaylibRecorder()
    doc = _make_doc_with_layers(1, tile_size=(16, 16), chunk_size=4)
    textures = {"tile_a": _make_tex("tile_a", 24, 24)}
    canvas = _setup_canvas(monkeypatch, doc, fake_pr, textures=textures)
    _tex1, over1, oh1 = canvas._resolve_frame_textures(doc, 16, 16, 0)
    assert over1[1] is True and oh1 == (8.0, 8.0)
    _tex2, over2, oh2 = canvas._resolve_frame_textures(doc, 32, 32, 0)
    assert over2[1] is False and oh2 == (0.0, 0.0)


def test_three_tier_nonsquare_rt_and_empty_layers_skip_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_pr = _FakeRaylibRecorder()
    doc = _make_doc_with_layers(10, tile_size=(20, 12), chunk_size=4)
    doc.active_layer_id = "5"
    doc.set_tile("1", 0, 0, 1)  # below
    doc.set_tile("5", 0, 0, 2)  # oversized-only active -> should not consume budget

    cache = MapChunkCache(max_bakes_per_frame=1)
    textures = {
        "tile_a": _make_tex("tile_a", 20, 12),
        "tile_big": _make_tex("tile_big", 40, 24),
    }
    canvas = _setup_canvas(monkeypatch, doc, fake_pr, textures=textures, cache=cache)
    baked = canvas.prepare_cache()
    assert cache.mode == "three_tier"
    assert baked == 1
    assert cache.empty_count == 1
    assert len(fake_pr.loaded_rts) == 1
    assert (fake_pr.loaded_rts[0].width, fake_pr.loaded_rts[0].height) == (80, 48)


@pytest.mark.parametrize("layer_count", [1, 10])
def test_chunk_cache_drops_entries_when_empty_chunks_cleared(
    monkeypatch: pytest.MonkeyPatch, layer_count: int
) -> None:
    from unittest.mock import patch

    from scripts.core.commands.map_commands import ClearEmptyChunksCommand
    from scripts.core.models.map_document import ChunkModel
    from scripts.editor_nodes.map_chunk_cache import _CacheEntry

    fake_pr = _FakeRaylibRecorder()
    doc = _make_doc_with_layers(layer_count, chunk_size=2)
    if layer_count > 1:
        doc.active_layer_id = "5"
    doc.chunks["0,0"] = ChunkModel(chunk_x=0, chunk_y=0, layers={"1": [0, 0, 0, 0]})
    doc.chunks["1,0"] = ChunkModel(chunk_x=1, chunk_y=0, layers={"1": [1, 0, 0, 0]})
    doc.mark_chunk_layer_dirty("0,0", "1")
    doc.revision = 5

    cache = MapChunkCache()
    with patch("scripts.editor_nodes.map_chunk_cache.pr", fake_pr):
        cache.sync(doc, assets_generation=0, defer_unload=False)
        slot = "1" if cache.mode == "per_layer" else "below"
        cache._entries[("0,0", slot)] = _CacheEntry(
            rt=MagicMock(), baked_rev=5, width=32, height=32
        )
        cache._empty_entries[("0,0", slot)] = 5
        cache._entries[("1,0", slot)] = _CacheEntry(
            rt=MagicMock(), baked_rev=5, width=32, height=32
        )

        ClearEmptyChunksCommand(doc).execute()
        cache.sync(doc, assets_generation=0, defer_unload=False)

    assert ("0,0", slot) not in cache._entries
    assert ("0,0", slot) not in cache._empty_entries
    assert ("1,0", slot) in cache._entries
    assert len(fake_pr.unloaded_rts) == 1


def test_collision_overlay_skips_per_tile_boxes_when_layer_is_baked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from scripts.core.models.map_document import (
        LayerMetaModel,
        TilePhysicsModel,
        default_box_shape,
    )

    doc = _make_doc_with_layers(3, tile_size=(16, 16), chunk_size=2)
    doc.layers["1"] = LayerMetaModel(name="Baked", visible=True, physics_enabled=True)
    doc.layers["2"] = LayerMetaModel(name="Unbaked", visible=True, physics_enabled=True)
    doc.layers["3"] = LayerMetaModel(name="Hidden", visible=False, physics_enabled=True)
    doc.tilesets[1] = TilesetEntryModel(
        gid=1,
        asset_id="tile_a",
        physics=TilePhysicsModel(shape=default_box_shape(16, 16)),
    )
    # Layer 1 has 4 solid tiles + 1 merged baked body -> only 1 baked draw.
    for gx in (0, 1):
        for gy in (0, 1):
            doc.set_tile("1", gx, gy, 1)
    # Layer 2 has 2 unbaked solid tiles -> 2 per-tile draws.
    doc.set_tile("2", 0, 0, 1)
    doc.set_tile("2", 1, 0, 1)
    # Layer 3 is hidden with baked physics -> 0 draws.
    doc.set_tile("3", 0, 0, 1)

    chunk = doc.chunks["0,0"]
    chunk.baked_physics["1"] = {
        "bodies": [
            {
                "shape": {"kind": "box", "offset": [0.0, 0.0], "size": [32.0, 32.0]},
                "world_pos": [0.0, 0.0],
                "is_one_way": False,
            }
        ]
    }
    chunk.baked_physics["3"] = {
        "bodies": [
            {
                "shape": {"kind": "box", "offset": [0.0, 0.0], "size": [16.0, 16.0]},
                "world_pos": [0.0, 0.0],
                "is_one_way": False,
            }
        ]
    }

    calls: list[tuple[bool, float, float, tuple[float, float]]] = []
    import scripts.editor_nodes._map_render as map_render_mod

    monkeypatch.setattr(
        map_render_mod,
        "_draw_shape",
        lambda _mc, shape, wx, wy, *, is_one_way, thickness, baked: calls.append(
            (baked, wx, wy, tuple(shape["size"]))
        ),
    )

    canvas = make_map_canvas()
    canvas._draw_collision_overlay(doc, [chunk], 16, 16, 2, 1.0)

    baked_calls = [c for c in calls if c[0] is True]
    per_tile_calls = [c for c in calls if c[0] is False]
    assert baked_calls == [(True, 0.0, 0.0, (32.0, 32.0))]
    assert per_tile_calls == [
        (False, 0.0, 0.0, (16.0, 16.0)),
        (False, 16.0, 0.0, (16.0, 16.0)),
    ]
