"""Tests for the bottom Map Assets Browser drawer and lazy GID registration."""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from imgui_bundle import imgui

EDITOR_ROOT = Path(__file__).resolve().parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

import plyunit  # noqa: E402
from scripts.core import events  # noqa: E402
from scripts.core.command import CompositeCommand  # noqa: E402
from scripts.core.commands.map_commands import PaintTilesCommand  # noqa: E402
from scripts.core.models.map_document import (  # noqa: E402
    ChunkModel,
    MapDocument,
    TilePhysicsModel,
    TilesetEntryModel,
    default_box_shape,
)
from scripts.core.models.metadatas import MapMetadata  # noqa: E402
from scripts.core.models.project import EditorConfig  # noqa: E402
from scripts.services.metadata import MetadataService  # noqa: E402
from tests.conftest import make_editor_screen, make_map_canvas  # noqa: E402
from scripts.utils.clipboard import ClipboardService  # noqa: E402
from scripts.core.models.editor_state import EditorStateService  # noqa: E402
from scripts.utils.file_tree import FileTree  # noqa: E402
from scripts.services.history import HistoryService  # noqa: E402
from scripts.services.jobs import JobService  # noqa: E402
from scripts.services.project import ProjectService  # noqa: E402
from scripts.ui.framework.layout import DockLayout  # noqa: E402
from scripts.ui.framework.metrics import DEFAULT_RIGHT_WIDTH  # noqa: E402
from scripts.ui.menus.view_menu import draw_view_menu  # noqa: E402
from scripts.ui.framework.text_utils import elide_text  # noqa: E402
from scripts.ui.panels.map_assets import (  # noqa: E402
    MapAssetsPanel,
    _short_asset_label,
)
from scripts.ui.panels.map_inspector import (  # noqa: E402
    _SETTINGS_LABEL_EM,
    MapInspectorPanel,
)
from scripts.ui.panels.status_bar import StatusBar  # noqa: E402
from scripts.ui.panels.tileset_palette import TilesetPalettePanel  # noqa: E402
from scripts.ui.screens.editor_screen import EditorScreen  # noqa: E402


class _FakeTex:
    def __init__(
        self,
        *,
        tex_id: int = 1,
        width: int = 32,
        height: int = 32,
        source_rect: tuple[int, int, int, int] = (0, 0, 16, 16),
    ) -> None:
        class _Raw:
            def __init__(self, tex_id: int, width: int, height: int) -> None:
                self.id = tex_id
                self.width = width
                self.height = height

        self.raw_texture = _Raw(tex_id, width, height)
        self.source_rect = source_rect
        self.width = width
        self.height = height


class _FakeAssets:
    def __init__(
        self,
        textures: dict[str, _FakeTex | None] | None = None,
        sheets: dict[str, str] | None = None,
    ) -> None:
        self._textures: dict[str, _FakeTex | None] = (
            dict(textures)
            if textures is not None
            else {
                "background/Background_2": _FakeTex(
                    width=32, height=32, source_rect=(0, 0, 32, 32)
                ),
                "images/test": _FakeTex(
                    width=16, height=16, source_rect=(0, 0, 16, 16)
                ),
                "test_image": _FakeTex(
                    width=16, height=16, source_rect=(0, 0, 16, 16)
                ),
                "player:run_0": _FakeTex(
                    width=64, height=32, source_rect=(0, 0, 16, 16)
                ),
                "player:idle_0": _FakeTex(
                    width=64, height=32, source_rect=(16, 0, 16, 16)
                ),
                "missing/gone": None,
            }
        )
        self._sheets: dict[str, str] = (
            dict(sheets)
            if sheets is not None
            else {
                "player:run_0": "player",
                "player:idle_0": "player",
            }
        )
        self.generation = 1

    def list_texture_ids(self) -> list[str]:
        return sorted(self._textures.keys())

    def get_texture_sheet_id(self, aid: str) -> str | None:
        return self._sheets.get(aid)

    def try_get_asset(self, aid: str) -> _FakeTex | None:
        return self._textures.get(aid)

    def get_asset(self, aid: str) -> _FakeTex:
        tex = self._textures.get(aid)
        if tex is None:
            raise KeyError(aid)
        return tex

    def get_config_for(self, aid: str) -> None:
        _ = aid
        return None


class _FakeLoc:
    def one(self, target: str) -> object:
        raise KeyError(target)

    def one_or_none(self, target: str) -> object | None:
        _ = target
        return None

    def group(self, tag: str) -> list[object]:
        _ = tag
        return []


def _new_imgui_ctx(width: float = 1280.0, height: float = 720.0):
    ctx = imgui.create_context()
    io = imgui.get_io()
    io.display_size = imgui.ImVec2(width, height)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
    io.fonts.add_font_default()
    return ctx


# ── 1. EditorConfig Persistence & Clamping ──────────────────────────────────


def test_editor_config_map_assets_persistence_and_clamping(tmp_path: Path) -> None:
    # Legacy editor.json strips map-scoped fields
    legacy = EditorConfig.from_dict(
        {
            "version": 1,
            "active_layer": "1",
            "map_assets_visible": False,
            "map_assets_thumb_size": 76.5,
        }
    )
    legacy_out = legacy.to_dict()
    assert "active_layer" not in legacy_out
    assert "map_assets_visible" not in legacy_out
    assert "map_assets_thumb_size" not in legacy_out

    # Clamping bounds and invalid inputs live in MapMetadata
    assert MapMetadata.from_dict({"map_assets_thumb_size": 4}).map_assets_thumb_size == 32.0
    assert (
        MapMetadata.from_dict({"map_assets_thumb_size": 999}).map_assets_thumb_size
        == 128.0
    )
    assert (
        MapMetadata.from_dict(
            {"map_assets_thumb_size": float("nan")}
        ).map_assets_thumb_size
        == 52.0
    )
    assert (
        MapMetadata.from_dict(
            {"map_assets_thumb_size": float("inf")}
        ).map_assets_thumb_size
        == 52.0
    )
    assert (
        MapMetadata.from_dict({"map_assets_thumb_size": "bad"}).map_assets_thumb_size
        == 52.0
    )
    assert (
        MapMetadata.from_dict({"map_assets_thumb_size": True}).map_assets_thumb_size
        == 52.0
    )
    assert (
        MapMetadata.from_dict({"map_assets_thumb_size": False}).map_assets_thumb_size
        == 52.0
    )
    assert MapMetadata.from_dict({"map_assets_visible": False}).map_assets_visible is False

    # Round-trip through MetadataService map metadata JSON on disk
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    proj.open_project(tmp_path)
    meta_svc = MetadataService(project=proj)
    map_path = tmp_path / "maps" / "demo.json"
    map_path.parent.mkdir(parents=True)
    map_path.write_text("{}", encoding="utf-8")
    assert (
        meta_svc.update_map_state(
            map_path,
            session_id="s1",
            map_assets_visible=False,
            map_assets_thumb_size=76.5,
        )
        is True
    )
    meta_file = (
        proj.project_dir / "metadata" / "maps" / "maps" / "demo.json"
    )
    raw = json.loads(meta_file.read_text(encoding="utf-8"))
    assert raw["data"]["map_assets_visible"] is False
    assert raw["data"]["map_assets_thumb_size"] == 76.5

    reloaded_meta = MetadataService(project=proj).load_map(map_path, session_id="s2")
    assert reloaded_meta.map_assets_visible is False
    assert reloaded_meta.map_assets_thumb_size == 76.5


# ── 2. MapDocument Lookup Helpers ───────────────────────────────────────────


def test_map_document_asset_gid_lookup_helpers() -> None:
    doc = MapDocument.new_empty()
    assert doc.pending_asset_id is None
    assert doc.find_gid_for_asset("missing") is None
    assert doc.asset_id_to_gid_map() == {}

    doc.tilesets[5] = TilesetEntryModel(gid=5, asset_id="dup_tex")
    doc.tilesets[2] = TilesetEntryModel(gid=2, asset_id="dup_tex")
    doc.tilesets[3] = TilesetEntryModel(gid=3, asset_id="unique_tex")

    assert doc.find_gid_for_asset("dup_tex") == 2
    assert doc.find_gid_for_asset("unique_tex") == 3
    assert doc.find_gid_for_asset("other") is None
    assert doc.asset_id_to_gid_map() == {"dup_tex": 2, "unique_tex": 3}


# ── 3. Lazy GID Registration & Atomic Undo/Redo ─────────────────────────────


def test_lazy_registration_paint_atomic_undo_redo_and_second_stroke(tmp_path: Path) -> None:
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    doc = MapDocument.new_empty()
    proj.workspace.add(doc)
    hist = HistoryService(project=proj)
    bus = plyunit.EventBus()
    estate = EditorStateService()
    selected_contexts: list[str] = []
    bus.subscribe(events.MAP_SELECTION_CHANGED, lambda ctx: selected_contexts.append(ctx))

    panel = MapAssetsPanel(
        project=proj,
        metadata=MetadataService(project=proj),
        assets=_FakeAssets(),  # type: ignore[arg-type]
        history=hist,
        bus=bus,
        editor_state=estate,
    )
    canvas = make_map_canvas()
    canvas.project = proj
    canvas.history = hist
    canvas.bus = bus
    canvas.editor_state = estate

    # Selecting an unused asset sets pending_asset_id without mutating tilesets/dirty
    panel.select_asset(doc, "player:idle_0")
    assert doc.pending_asset_id == "player:idle_0"
    assert doc.active_gid == 0
    assert doc.tilesets == {}
    assert doc.is_dirty is False
    assert doc.inspector_context == "tile"
    assert selected_contexts[-1] == "tile"

    # Dragging preview cells does NOT mutate chunks or tilesets
    canvas._stamp_cell(doc, (1, 2), erase=False)
    canvas._stamp_cell(doc, (2, 2), erase=False)
    assert canvas._pending_stroke_cells == {(1, 2), (2, 2)}
    assert doc.chunks == {}
    assert doc.tilesets == {}
    assert doc.is_dirty is False

    # Releasing commits 1 CompositeCommand (AddTilesetEntries + PaintTiles)
    canvas._commit_stroke(doc)
    assert canvas._pending_stroke_cells == set()
    assert doc.pending_asset_id is None
    assert doc.active_gid == 1
    assert doc.tilesets[1].asset_id == "player:idle_0"
    assert doc.get_tile("1", 1, 2) == 1
    assert doc.get_tile("1", 2, 2) == 1
    assert doc.is_dirty is True
    assert estate.editing_physics_gid == 1
    assert hist.undo_count == 1

    # Single Undo reverts BOTH tiles and tileset entry
    undone = hist.undo()
    assert isinstance(undone, CompositeCommand)
    assert doc.get_tile("1", 1, 2) == 0
    assert doc.get_tile("1", 2, 2) == 0
    assert doc.tilesets == {}
    assert doc.active_gid == 0

    # Single Redo restores BOTH tiles and tileset entry
    redone = hist.redo()
    assert isinstance(redone, CompositeCommand)
    assert doc.get_tile("1", 1, 2) == 1
    assert doc.get_tile("1", 2, 2) == 1
    assert doc.tilesets[1].asset_id == "player:idle_0"
    assert doc.active_gid == 1

    # Second stroke uses plain PaintTilesCommand without duplicating GIDs
    canvas._stamp_cell(doc, (3, 2), erase=False)
    canvas._commit_stroke(doc)
    assert list(doc.tilesets.keys()) == [1]
    assert doc.get_tile("1", 3, 2) == 1
    assert hist.undo_count == 2
    assert isinstance(hist.undo(), PaintTilesCommand)


def test_lazy_registration_rect_and_flood_fill_atomic_undo_redo(tmp_path: Path) -> None:
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    doc = MapDocument.new_empty()
    proj.workspace.add(doc)
    hist = HistoryService(project=proj)
    canvas = make_map_canvas()
    canvas.project = proj
    canvas.history = hist

    # Rect tool with pending asset
    doc.active_gid = 0
    doc.pending_asset_id = "images/test"
    canvas.hovered_cell = (0, 0)
    canvas._handle_rect_tool(doc, left_pressed=True, left_released=False)
    assert doc.tilesets == {}
    assert doc.chunks == {}
    canvas.hovered_cell = (1, 1)
    canvas._handle_rect_tool(doc, left_pressed=False, left_released=True)

    assert doc.pending_asset_id is None
    assert doc.active_gid == 1
    assert doc.tilesets[1].asset_id == "images/test"
    for gx, gy in ((0, 0), (1, 0), (0, 1), (1, 1)):
        assert doc.get_tile("1", gx, gy) == 1
    assert hist.undo_count == 1
    assert isinstance(hist.undo(), CompositeCommand)
    assert doc.tilesets == {}
    assert doc.get_tile("1", 0, 0) == 0

    # Flood fill tool with pending asset (using bounded 2x2 chunk)
    doc.settings.chunk_size = 2
    doc.chunks["0,0"] = ChunkModel(chunk_x=0, chunk_y=0, layers={"1": [0, 9, 0, 9]})
    doc.active_gid = 0
    doc.pending_asset_id = "test_image"
    canvas._apply_flood_fill(doc, (0, 0))

    assert doc.pending_asset_id is None
    assert doc.active_gid == 1
    assert doc.tilesets[1].asset_id == "test_image"
    assert doc.get_tile("1", 0, 0) == 1
    assert doc.get_tile("1", 0, 1) == 1
    assert doc.get_tile("1", 1, 0) == 9
    assert doc.get_tile("1", 1, 1) == 9
    assert hist.undo_count == 1
    assert isinstance(hist.undo(), CompositeCommand)
    assert doc.tilesets == {}
    assert doc.get_tile("1", 0, 0) == 0
    assert doc.get_tile("1", 0, 1) == 0
    assert doc.get_tile("1", 1, 0) == 9


def test_lazy_registration_flood_fill_orphan_gid_matches_next_gid(tmp_path: Path) -> None:
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    doc = MapDocument.new_empty()
    doc.settings.chunk_size = 2
    # Chunk contains orphan GID 1 while tilesets is empty (next_gid() == 1)
    doc.chunks["0,0"] = ChunkModel(chunk_x=0, chunk_y=0, layers={"1": [1, 0, 1, 0]})
    doc.active_gid = 0
    doc.pending_asset_id = "new_tile"
    proj.workspace.add(doc)

    hist = HistoryService(project=proj)
    canvas = make_map_canvas()
    canvas.project = proj
    canvas.history = hist

    canvas._apply_flood_fill(doc, (0, 0))
    assert doc.pending_asset_id is None
    assert doc.active_gid == 2
    assert doc.tilesets[2].asset_id == "new_tile"
    assert doc.get_tile("1", 0, 0) == 2
    assert doc.get_tile("1", 0, 1) == 2
    assert hist.undo_count == 1
    assert isinstance(hist.undo(), CompositeCommand)
    assert doc.tilesets == {}
    assert doc.get_tile("1", 0, 0) == 1
    assert doc.get_tile("1", 0, 1) == 1


def test_map_canvas_rect_preview_draws_pending_ghosts(tmp_path: Path) -> None:
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    doc = MapDocument.new_empty()
    doc.active_gid = 0
    doc.pending_asset_id = "player:idle_0"
    proj.workspace.add(doc)

    estate = EditorStateService()
    estate.active_tool = "rect"
    canvas = make_map_canvas()
    canvas.project = proj
    canvas.assets = _FakeAssets()  # type: ignore[arg-type]
    canvas.editor_state = estate
    canvas._rect_start = (0, 0)
    canvas.hovered_cell = (2, 1)

    drawn: list[tuple[int, int]] = []
    fake_pr = SimpleNamespace(
        Color=lambda r, g, b, a: (r, g, b, a),
        Rectangle=lambda x, y, w, h: (x, y, w, h),
        draw_rectangle_lines_ex=MagicMock(),
    )
    with (
        patch(
            "scripts.canvases.map_canvas._render._draw_texture_ghost",
            side_effect=lambda _mc, _tex, gx, gy, *_a: drawn.append((gx, gy)),
        ),
        patch("scripts.canvases.map_canvas._render.pr", fake_pr),
    ):
        canvas._draw_tool_preview(doc, 16, 16, 1.0)
    assert set(drawn) == {(0, 0), (1, 0), (2, 0), (0, 1), (1, 1), (2, 1)}


def test_map_assets_toolbar_never_overflows_narrow_widths(tmp_path: Path) -> None:
    ctx = _new_imgui_ctx()
    try:
        proj = ProjectService(global_config_path=tmp_path / "settings.json")
        doc = MapDocument.new_empty()
        proj.workspace.add(doc)
        panel = MapAssetsPanel(
            project=proj,
            metadata=MetadataService(project=proj),
            assets=_FakeAssets(),  # type: ignore[arg-type]
            history=HistoryService(project=proj),
            bus=plyunit.EventBus(),
            editor_state=EditorStateService(),
        )
        for width in (320.0, 360.0, 480.0, 560.0, 620.0, 680.0, 820.0):
            imgui.new_frame()
            imgui.set_next_window_pos(imgui.ImVec2(0.0, 0.0))
            imgui.set_next_window_size(imgui.ImVec2(width, 220.0))
            imgui.begin(f"tb_overflow_{width}")
            win_right = (
                imgui.get_cursor_screen_pos().x + imgui.get_content_region_avail().x
            )
            panel._draw_toolbar(
                doc,
                in_count=4,
                unused_count=12,
                sheet_options=["All", "Standalone", "player"],
            )
            slider_max_x = imgui.get_item_rect_max().x
            assert slider_max_x <= win_right + 1.0, (
                f"Toolbar overflow at width={width}: "
                f"slider_max_x={slider_max_x:.1f} > win_right={win_right:.1f}"
            )
            imgui.end()
            imgui.render()
    finally:
        imgui.destroy_context(ctx)


def test_map_assets_panel_light_theme_and_slider_persistence(tmp_path: Path) -> None:
    from scripts.ui.framework import theme

    ctx = _new_imgui_ctx()
    try:
        theme.apply_theme(dark=False)
        assert theme.is_dark_theme() is False

        proj = ProjectService(global_config_path=tmp_path / "settings.json")
        proj.open_project(tmp_path)
        doc = MapDocument.new_empty(path=tmp_path / "maps" / "light.json")
        doc.tilesets[1] = TilesetEntryModel(gid=1, asset_id="player:run_0")
        doc.active_gid = 1
        proj.workspace.add(doc)

        meta_svc = MetadataService(project=proj)
        panel = MapAssetsPanel(
            project=proj,
            metadata=meta_svc,
            assets=_FakeAssets(),  # type: ignore[arg-type]
            history=HistoryService(project=proj),
            bus=plyunit.EventBus(),
            editor_state=EditorStateService(),
        )
        # Render light theme cards & verify slider deactivation persists MapMetadata
        with (
            patch("scripts.ui.panels.map_assets.imgui.slider_float", return_value=(True, 84.0)),
            patch(
                "scripts.ui.panels.map_assets.imgui.is_item_deactivated_after_edit",
                return_value=True,
            ),
        ):
            imgui.new_frame()
            imgui.set_next_window_size(imgui.ImVec2(760.0, 260.0))
            imgui.begin("light_assets")
            panel.draw_content()
            imgui.end()
            imgui.render()

        assert doc.map_assets_thumb_size == 84.0
        saved = json.loads(
            (proj.project_dir / "metadata" / "maps" / "maps" / "light.json").read_text(
                encoding="utf-8"
            )
        )
        assert saved["data"]["map_assets_thumb_size"] == 84.0
    finally:
        imgui.destroy_context(ctx)


def test_lazy_registration_history_none_and_existing_gid_and_clearing(tmp_path: Path) -> None:
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    doc = MapDocument.new_empty()
    doc.tilesets[1] = TilesetEntryModel(gid=1, asset_id="existing_tex")
    doc.set_tile("1", 4, 4, 1)
    proj.workspace.add(doc)

    # HistoryService is required on MapCanvas; seed tileset entry 2 via HistoryService
    canvas = make_map_canvas(project=proj, history=HistoryService(project=proj))
    doc.active_gid = 0
    doc.pending_asset_id = "brand_new"
    canvas._stamp_cell(doc, (0, 0), erase=False)
    canvas._commit_stroke(doc)
    assert doc.tilesets[2].asset_id == "brand_new"

    # Reset clears pending stroke cells without touching doc
    doc.active_gid = 0
    doc.pending_asset_id = "another_new"
    canvas._pending_stroke_cells.add((5, 5))
    canvas.reset()
    assert canvas._pending_stroke_cells == set()
    assert doc.get_tile("1", 5, 5) == 0
    assert doc.find_gid_for_asset("another_new") is None

    # Stale pending_asset_id that already exists in tilesets reuses existing GID
    hist = HistoryService(project=proj)
    canvas.history = hist
    doc.active_gid = 0
    doc.pending_asset_id = "existing_tex"
    canvas._commit_brush_cells(doc, "1", [(2, 2)], label="Paint Tiles")
    assert doc.pending_asset_id is None
    assert doc.active_gid == 1
    assert doc.get_tile("1", 2, 2) == 1
    assert len(doc.tilesets) == 2
    assert isinstance(hist.undo(), PaintTilesCommand)
    assert doc.get_tile("1", 2, 2) == 0

    # Eyedropper valid pick clears pending_asset_id
    doc.active_gid = 0
    doc.pending_asset_id = "stale_pending"
    canvas._apply_eyedropper(doc, (4, 4))
    assert doc.pending_asset_id is None
    assert doc.active_gid == 1

    # TilesetPalettePanel.add_asset_ids clears pending_asset_id
    palette = TilesetPalettePanel(
        project=proj,
        metadata=MetadataService(project=proj),
        assets=_FakeAssets(),  # type: ignore[arg-type]
        history=hist,
        bus=plyunit.EventBus(),
        editor_state=EditorStateService(),
    )
    doc.active_gid = 0
    doc.pending_asset_id = "clear_me"
    palette.add_asset_ids(["new_via_palette"])
    assert doc.pending_asset_id is None
    assert doc.active_gid == 3

    # MapAssetsPanel.select_asset clears pending on registered and clears active on unused
    assets_panel = MapAssetsPanel(
        project=proj,
        metadata=MetadataService(project=proj),
        assets=_FakeAssets(),  # type: ignore[arg-type]
        history=hist,
        bus=plyunit.EventBus(),
        editor_state=EditorStateService(),
    )
    assets_panel.select_asset(doc, "player:idle_0")
    assert doc.active_gid == 0
    assert doc.pending_asset_id == "player:idle_0"
    assets_panel.select_asset(doc, "existing_tex")
    assert doc.pending_asset_id is None
    assert doc.active_gid == 1

    # Explicit add_asset_to_tileset registers once and reuses if called again
    added_gid = assets_panel.add_asset_to_tileset(doc, "player:idle_0")
    assert added_gid == 4
    assert doc.pending_asset_id is None
    assert doc.active_gid == 4
    assert assets_panel.add_asset_to_tileset(doc, "player:idle_0") == 4


# ── 4. Helper Tests ─────────────────────────────────────────────────────────


def test_short_asset_label_and_truncate() -> None:
    assert _short_asset_label("player:run_0") == "run_0"
    assert _short_asset_label("background/Background_2") == "Background_2"
    assert _short_asset_label("test_image") == "test_image"
    assert _short_asset_label("sheet:") == "sheet:"
    assert _short_asset_label("folder/") == "folder/"

    ctx = _new_imgui_ctx()
    try:
        imgui.new_frame()
        short = elide_text("ok", 100.0)
        assert short == "ok"
        truncated = elide_text("a_very_long_texture_asset_name_indeed", 50.0)
        assert truncated.endswith("...")
        assert imgui.calc_text_size(truncated).x <= 50.0
        assert elide_text("anything", 0.0) in ("", "...")
        imgui.render()
    finally:
        imgui.destroy_context(ctx)


# ── 5. Headless ImGui Smoke Tests ───────────────────────────────────────────


def test_map_assets_panel_renders_all_filters_states_and_missing_assets(tmp_path: Path) -> None:

    ctx = _new_imgui_ctx()
    try:
        proj = ProjectService(global_config_path=tmp_path / "settings.json")
        doc = MapDocument.new_empty()
        doc.settings.tile_size = (16, 16)
        doc.tilesets[1] = TilesetEntryModel(gid=1, asset_id="background/Background_2")
        doc.tilesets[2] = TilesetEntryModel(gid=2, asset_id="images/test")
        doc.tilesets[3] = TilesetEntryModel(gid=3, asset_id="test_image")
        doc.tilesets[4] = TilesetEntryModel(
            gid=4,
            asset_id="player:run_0",
            physics=TilePhysicsModel(shape=default_box_shape(16, 16)),
        )
        doc.tilesets[5] = TilesetEntryModel(gid=5, asset_id="missing/gone")
        doc.active_gid = 4
        proj.workspace.add(doc)

        panel = MapAssetsPanel(
            project=proj,
            metadata=MetadataService(project=proj),
            assets=_FakeAssets(),  # type: ignore[arg-type]
            history=HistoryService(project=proj),
            bus=plyunit.EventBus(),
            editor_state=EditorStateService(),
        )

        # Render across all status filters, sheet filters, search queries, and pending state
        for status_filter in ("all", "in_tileset", "unused"):
            panel._status_filter = status_filter  # type: ignore[assignment]
            for sheet_filter in ("All", "Standalone", "player"):
                panel._sheet_filter = sheet_filter
                imgui.new_frame()
                imgui.begin("map_assets_smoke")
                panel.draw_content()
                imgui.end()
                imgui.render()

        # Pending asset active + search query matching GID and short name + no matches
        doc.active_gid = 0
        doc.pending_asset_id = "player:idle_0"
        panel._status_filter = "all"
        panel._sheet_filter = "All"
        for q in ("4", "run_0", "zzzz_no_match"):
            panel._search = q
            imgui.new_frame()
            imgui.begin("map_assets_search")
            panel.draw_content()
            imgui.end()
            imgui.render()

        # No active map document & empty assets list
        panel._search = ""
        proj.workspace.tabs.clear()
        imgui.new_frame()
        imgui.begin("map_assets_no_map")
        panel.draw_content()
        imgui.end()
        imgui.render()

        proj.workspace.add(doc)
        panel = MapAssetsPanel(
            project=proj,
            metadata=MetadataService(project=proj),
            assets=_FakeAssets(textures={}, sheets={}),  # type: ignore[arg-type]
            history=HistoryService(project=proj),
            bus=plyunit.EventBus(),
            editor_state=EditorStateService(),
        )
        imgui.new_frame()
        imgui.begin("map_assets_empty")
        panel.draw_content()
        imgui.end()
        imgui.render()
    finally:
        imgui.destroy_context(ctx)


def test_editor_screen_bottom_drawer_modes_and_toggle_persistence(
    tmp_path: Path,
) -> None:
    ctx = _new_imgui_ctx()
    try:
        proj = ProjectService(global_config_path=tmp_path / "settings.json")
        proj.open_project(tmp_path)
        doc = MapDocument.new_empty(path=tmp_path / "maps" / "drawer.json")
        proj.workspace.add(doc)

        bus = plyunit.EventBus()
        hist = HistoryService(project=proj)
        estate = EditorStateService()
        jobs = JobService()
        ft = FileTree()
        screen = make_editor_screen(
            proj,
            bus,
            metadata=MetadataService(project=proj),
            assets=_FakeAssets(),  # type: ignore[arg-type]
            history=hist,
            clipboard=ClipboardService(),
            editor_state=estate,
            jobs=jobs,
            file_tree=ft,
        )
        screen.sync(ft)

        try:
            modes = (
                (True, False, True),   # Assets only
                (True, True, True),    # Assets + Console tabs
                (False, True, True),   # Console only
                (False, False, False), # Hidden
            )
            for assets_vis, console_vis, expected_bottom in modes:
                doc.map_assets_visible = assets_vis
                screen.show_console = console_vis
                imgui.new_frame()
                screen.draw()
                imgui.render()
                assert screen.layout.show_bottom is expected_bottom
                if expected_bottom:
                    assert screen.layout.bottom_rect.height > 0.0
                else:
                    assert screen.layout.bottom_rect.height == 0.0

            # Toggle event flips visibility and persists MapMetadata JSON
            doc.map_assets_visible = True
            screen.show_console = True
            bus.publish(events.MAP_ASSETS_PANEL_TOGGLE)
            assert doc.map_assets_visible is False
            saved = json.loads(
                (
                    proj.project_dir / "metadata" / "maps" / "maps" / "drawer.json"
                ).read_text(encoding="utf-8")
            )
            assert saved["data"]["map_assets_visible"] is False

            # Turning Assets back ON while Console is open requests Assets tab
            bus.publish(events.MAP_ASSETS_PANEL_TOGGLE)
            assert doc.map_assets_visible is True
            assert screen._pending_bottom_tab == "Assets"
            imgui.new_frame()
            screen.draw()
            imgui.render()
            assert screen._pending_bottom_tab is None

            # Turning Console ON while Assets is open requests Console tab
            screen.show_console = False
            bus.publish(events.APP_CONSOLE_TOGGLE)
            assert screen.show_console is True
            assert screen._pending_bottom_tab == "Console"
            imgui.new_frame()
            screen.draw()
            imgui.render()
            assert screen._pending_bottom_tab is None

            # StatusBar & View menu render cleanly
            layout = DockLayout()
            from scripts.services.logs import LogService
            from scripts.services.play import PlayService

            sb = StatusBar(
                proj, bus, layout, play_service=PlayService(LogService()), jobs=jobs
            )
            imgui.new_frame()
            sb.draw()
            if imgui.begin_main_menu_bar():
                draw_view_menu(
                    proj,
                    bus,
                    layout,
                    metadata=MetadataService(project=proj),
                    show_console=True,
                )
                imgui.end_main_menu_bar()
            imgui.render()
        finally:
            jobs.shutdown(wait=False)
    finally:
        imgui.destroy_context(ctx)


def test_map_inspector_pending_section_and_non_clipping_settings(tmp_path: Path) -> None:
    # Ensure no bare form_row() calls exist in either map_inspector.py or map_assets.py
    for rel in (
        Path("scripts/ui/panels/map_inspector.py"),
        Path("scripts/ui/panels/map_assets.py"),
    ):
        tree = ast.parse((EDITOR_ROOT / rel).read_text(encoding="utf-8"))
        bare_calls = [
            node.lineno
            for node in ast.walk(tree)
            if isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Attribute)
            and node.value.func.attr == "form_row"
        ]
        assert bare_calls == [], f"Bare form_row() in {rel}: {bare_calls}"

    ctx = _new_imgui_ctx()
    try:
        proj = ProjectService(global_config_path=tmp_path / "settings.json")
        doc = MapDocument.new_empty()
        doc.active_gid = 0
        doc.pending_asset_id = "player:idle_0"
        doc.inspector_context = "tile"
        proj.workspace.add(doc)

        hist = HistoryService(project=proj)
        insp = MapInspectorPanel(
            project=proj,
            metadata=MetadataService(project=proj),
            history=hist,
            assets=_FakeAssets(),  # type: ignore[arg-type]
            clipboard=ClipboardService(),
            editor_state=EditorStateService(),
        )

        # Render pending tile physics section with valid texture
        imgui.new_frame()
        imgui.set_next_window_size(imgui.ImVec2(DEFAULT_RIGHT_WIDTH, 600.0))
        imgui.begin("insp_pending")
        insp.draw_content()
        imgui.end()
        imgui.render()

        # Render pending tile physics section with missing texture
        doc.pending_asset_id = "missing/gone"
        imgui.new_frame()
        imgui.set_next_window_size(imgui.ImVec2(DEFAULT_RIGHT_WIDTH, 600.0))
        imgui.begin("insp_pending_missing")
        insp.draw_content()
        imgui.end()
        imgui.render()

        # Click "Add to Tileset Now" button registers pending asset
        with patch(
            "scripts.ui.panels.map_inspector.widgets.button",
            return_value=True,
        ):
            imgui.new_frame()
            imgui.begin("insp_pending_click")
            insp._draw_pending_tile_section(doc)
            imgui.end()
            imgui.render()
        assert doc.pending_asset_id is None
        assert doc.active_gid == 1
        assert doc.tilesets[1].asset_id == "missing/gone"

        # Verify Map Settings right-column controls fit cleanly at DEFAULT_RIGHT_WIDTH
        doc.inspector_context = "settings"
        imgui.new_frame()
        imgui.set_next_window_size(imgui.ImVec2(DEFAULT_RIGHT_WIDTH, 600.0))
        imgui.begin("insp_settings_fit")
        style = imgui.get_style()
        avail_table_w = DEFAULT_RIGHT_WIDTH - style.window_padding.x * 2.0
        label_col_w = imgui.get_font_size() * _SETTINGS_LABEL_EM
        value_col_w = avail_table_w - label_col_w - style.cell_padding.x * 4.0
        checkbox_w = (
            imgui.get_frame_height()
            + style.item_inner_spacing.x
            + imgui.calc_text_size("On save").x
        )
        clear_btn_w = (
            imgui.calc_text_size("  Clear (99)").x
            + imgui.get_font_size()
            + style.frame_padding.x * 2.0
        )
        assert checkbox_w <= value_col_w, (
            f"Auto-clear checkbox ({checkbox_w:.1f}) clips value col ({value_col_w:.1f})"
        )
        assert clear_btn_w <= value_col_w, (
            f"Clear button ({clear_btn_w:.1f}) clips value col ({value_col_w:.1f})"
        )
        insp.draw_content()
        imgui.end()
        imgui.render()
    finally:
        imgui.destroy_context(ctx)
