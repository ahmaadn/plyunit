"""Flow-oriented unit tests for MapInspectorPanel."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

from imgui_bundle import imgui

EDITOR_ROOT = Path(__file__).resolve().parents[3]
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.core.models.editor_state import EditorStateService  # noqa: E402
from scripts.core.models.map_document import (  # noqa: E402
    MapDocument,
    TilePhysicsModel,
    TilesetEntryModel,
    default_box_shape,
)
from scripts.core.models.ui import StatusType  # noqa: E402
from scripts.services.history import HistoryService  # noqa: E402
from scripts.services.project import ProjectService  # noqa: E402
from scripts.ui.panels.map_inspector import MapInspectorPanel  # noqa: E402
from scripts.utils.clipboard import ClipboardService  # noqa: E402


def _new_ctx():
    ctx = imgui.create_context()
    io = imgui.get_io()
    io.display_size = imgui.ImVec2(800.0, 900.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
    io.fonts.add_font_default()
    return ctx


def _make_panel(tmp_path: Path):
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    hist = HistoryService(project=proj)
    assets = MagicMock()
    assets.try_get_asset.return_value = None
    cb = ClipboardService()
    estate = EditorStateService()
    panel = MapInspectorPanel(
        project=proj,
        metadata=MagicMock(),
        history=hist,
        assets=assets,
        clipboard=cb,
        editor_state=estate,
    )
    return panel, proj, hist, cb, estate


def _draw(panel: MapInspectorPanel) -> None:
    imgui.new_frame()
    imgui.begin("map_insp_test")
    panel.draw_content()
    imgui.end()
    imgui.render()


def test_map_inspector_no_map_and_baking_banner(tmp_path: Path) -> None:
    panel, proj, _hist, _cb, _estate = _make_panel(tmp_path)
    ctx = _new_ctx()
    try:
        # No active map
        _draw(panel)

        # Baking banner renders when doc.is_baking is True
        doc = MapDocument.new_empty()
        doc.is_baking = True
        proj.workspace.add(doc)
        _draw(panel)
    finally:
        imgui.destroy_context(ctx)


def test_map_settings_edits_commit_history(tmp_path: Path) -> None:
    panel, proj, hist, _cb, _estate = _make_panel(tmp_path)
    doc = MapDocument.new_empty()
    doc.inspector_context = "settings"
    proj.workspace.add(doc)

    ctx = _new_ctx()
    try:
        with patch(
            "scripts.ui.panels.map_inspector.imgui.input_int2",
            side_effect=lambda lbl, val: (lbl == "##tile_size", [0, 32] if lbl == "##tile_size" else val),
        ):
            _draw(panel)
        with patch(
            "scripts.ui.panels.map_inspector.imgui.input_int",
            side_effect=lambda lbl, val: (lbl == "##chunk_size", 64 if lbl == "##chunk_size" else val),
        ):
            _draw(panel)
        with patch(
            "scripts.ui.panels.map_inspector.imgui.combo",
            side_effect=lambda lbl, val, *_a: (lbl == "##encoding", 1 if lbl == "##encoding" else val),
        ):
            _draw(panel)
        with patch(
            "scripts.ui.panels.map_inspector.imgui.color_edit4",
            side_effect=lambda lbl, val, *_a: (lbl == "##bg_color", [1.0, 0.5, 0.0, 1.0] if lbl == "##bg_color" else val),
        ):
            _draw(panel)

        assert doc.settings.tile_size == (1, 32)
        assert doc.settings.chunk_size == 64
        assert doc.settings.encoding == "csv"
        assert doc.settings.background_color == (255, 128, 0, 255)
        assert hist.undo_count == 4
    finally:
        imgui.destroy_context(ctx)


def test_layer_properties_edits_commit_history(tmp_path: Path) -> None:
    panel, proj, hist, _cb, _estate = _make_panel(tmp_path)
    doc = MapDocument.new_empty()
    doc.inspector_context = "layer"
    proj.workspace.add(doc)
    lid = doc.ensure_active_layer()

    ctx = _new_ctx()
    try:
        # Edit each layer field individually (label-matched)
        with patch(
            "scripts.ui.panels.map_inspector.imgui.input_text",
            side_effect=lambda lbl, val: (lbl == "##layer_name", "Ground" if lbl == "##layer_name" else val),
        ):
            _draw(panel)
        with patch(
            "scripts.ui.panels.map_inspector.imgui.checkbox",
            side_effect=lambda lbl, val: (lbl == "##layer_vis", False if lbl == "##layer_vis" else val),
        ):
            _draw(panel)
        with patch(
            "scripts.ui.panels.map_inspector.imgui.slider_float",
            side_effect=lambda lbl, val, *_a: (lbl == "##layer_opacity", 0.4 if lbl == "##layer_opacity" else val),
        ):
            _draw(panel)
        with patch(
            "scripts.ui.panels.map_inspector.imgui.input_int",
            side_effect=lambda lbl, val: (lbl == "##layer_z", 5 if lbl == "##layer_z" else val),
        ):
            _draw(panel)
        with patch(
            "scripts.ui.panels.map_inspector.imgui.checkbox",
            side_effect=lambda lbl, val: (lbl == "##layer_phys", True if lbl == "##layer_phys" else val),
        ):
            _draw(panel)
        with patch(
            "scripts.ui.panels.map_inspector.imgui.checkbox",
            side_effect=lambda lbl, val: (lbl == "##layer_ysort", True if lbl == "##layer_ysort" else val),
        ):
            _draw(panel)
        with patch(
            "scripts.ui.panels.map_inspector.imgui.combo",
            side_effect=lambda lbl, val, *_a: (lbl == "##layer_mode", 1 if lbl == "##layer_mode" else val),
        ):
            _draw(panel)

        meta = doc.layers[lid]
        assert meta.name == "Ground"
        assert meta.visible is False
        assert meta.opacity == 0.4
        assert meta.z_offset == 5
        assert meta.physics_enabled is True
        assert meta.y_sort_enabled is True
        assert meta.render_mode == "baked"
        assert hist.undo_count == 7
    finally:
        imgui.destroy_context(ctx)


def test_optimize_gids_optimal_and_confirm_remap_undo(tmp_path: Path) -> None:
    panel, proj, hist, _cb, estate = _make_panel(tmp_path)
    doc = MapDocument.new_empty()
    proj.workspace.add(doc)

    # Optimal case sets INFO status and does not open modal
    panel._request_optimize_gids(doc)
    assert panel._optimize_modal._pending is None
    assert proj.ui.status_type is StatusType.INFO
    assert "optimal" in proj.ui.status_msg.lower()

    # Non-optimal case: unused GID 1, duplicate asset GIDs 2 & 3 (3 has physics), tile uses 2
    doc.tilesets[1] = TilesetEntryModel(gid=1, asset_id="unused_tex")
    doc.tilesets[2] = TilesetEntryModel(gid=2, asset_id="dup_tex")
    doc.tilesets[3] = TilesetEntryModel(
        gid=3,
        asset_id="dup_tex",
        physics=TilePhysicsModel(shape=default_box_shape(16, 16)),
    )
    doc.set_tile("1", 0, 0, 2)
    estate.editing_physics_gid = 2

    panel._request_optimize_gids(doc)
    assert panel._optimize_modal._pending is not None
    cb = panel._optimize_modal._pending.on_confirm
    assert cb is not None
    cb()

    assert len(doc.tilesets) == 1
    assert 1 in doc.tilesets
    assert doc.get_tile("1", 0, 0) == 1
    assert estate.editing_physics_gid == 1

    # Undo restores original GIDs and editing_physics_gid
    hist.undo()
    assert doc.get_tile("1", 0, 0) == 2
    assert estate.editing_physics_gid == 2
