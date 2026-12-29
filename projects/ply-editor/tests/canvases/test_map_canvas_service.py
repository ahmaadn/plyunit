"""Flow-oriented unit tests for MapCanvas service."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from scripts.canvases.map_canvas._grid import EditorGrid
from scripts.canvases.map_canvas.service import MapCanvas
from scripts.core import events
from scripts.core.models.editor_state import EditorStateService
from scripts.core.models.map_document import (
    ChunkModel,
    MapDocument,
    MapObjectModel,
    TilesetEntryModel,
)
from tests.conftest import FakeTexture, make_map_canvas


@dataclass
class _FakeViewportRect:
    x: float = 0.0
    y: float = 0.0
    width: float = 800.0
    height: float = 600.0


def _setup(
    tmp_path: Path,
    *,
    with_doc: bool = True,
    with_grid_toggles: bool = True,
) -> tuple[MapCanvas, MapDocument | None, MagicMock, MagicMock, MagicMock, MagicMock]:
    if with_doc:
        doc = MapDocument.new_empty()
        doc.file_path = tmp_path / "map.json"
        doc.settings.tile_size = (16, 16)
        doc.settings.chunk_size = 16
    else:
        doc = None
    project = MagicMock()
    project.workspace.active = doc
    project.editor.grid = (
        SimpleNamespace(tile=True, chunk=True, origin=True, collision=False, objects=True)
        if with_grid_toggles
        else None
    )

    camera = MagicMock()
    camera.effective_zoom.return_value = 1.0
    camera.screen_to_world.return_value = (16.0, 32.0)
    camera.get_view_rect.return_value = (0.0, 0.0, 256.0, 256.0)
    camera.pos = (0.0, 0.0)

    bus = MagicMock()
    assets = MagicMock()
    assets.generation = 1
    assets.try_get_asset.return_value = None

    input_svc = MagicMock()
    input_svc.is_down.return_value = False

    mouse = MagicMock()
    mouse.position = (16.0, 32.0)
    mouse.is_pressed.return_value = False
    mouse.is_down.return_value = False
    mouse.is_released.return_value = False
    mouse.get_wheel_move.return_value = 0.0
    mouse.movement = (0.0, 0.0)

    viewport = MagicMock()
    viewport.viewport = _FakeViewportRect()

    chunk_cache = MagicMock()
    chunk_cache.prepare_bakes.return_value = 2

    canvas = make_map_canvas(
        project=project,
        history=MagicMock(),
        camera=camera,
        bus=bus,
        assets=assets,
        input_svc=input_svc,
        mouse=mouse,
        viewport=viewport,
        editor_state=EditorStateService(),
        grid=EditorGrid(),
        chunk_cache=chunk_cache,
    )
    return canvas, doc, camera, bus, assets, chunk_cache


def test_lifecycle_sync_and_reset_reverts_in_progress_edits(tmp_path: Path) -> None:
    canvas, doc, _, bus, _, chunk_cache = _setup(tmp_path)
    assert doc is not None

    canvas.set_active()
    canvas.set_active()
    assert bus.subscribe.call_count == 3
    assert {c.args[0] for c in bus.subscribe.call_args_list} == {
        events.MAP_FIT_REQUESTED,
        events.MAP_ZOOM_ACTUAL_REQUESTED,
        events.MAP_FOCUS_WORLD_POS,
    }

    # Simulate in-progress stroke and object drag
    layer_id = doc.ensure_active_layer()
    doc.set_tile(layer_id, 1, 1, 5)
    canvas._stroke_changes[(layer_id, 1, 1)] = (0, 5)
    doc.objects.append(MapObjectModel(type="spawn", world_x=99.0, world_y=88.0))
    canvas._obj_drag_origins[0] = (10.0, 20.0)
    canvas._painting_active = True
    canvas._obj_dragging = True
    canvas._rect_start = (0, 0)
    canvas._marquee_start = (1, 1)

    canvas.reset()
    assert doc.get_tile(layer_id, 1, 1) == 0
    assert (doc.objects[0].world_x, doc.objects[0].world_y) == (10.0, 20.0)
    assert not canvas._painting_active
    assert not canvas._obj_dragging
    assert canvas._rect_start is None
    assert canvas._marquee_start is None
    chunk_cache.clear.assert_called_once()

    canvas.disable()
    canvas.disable()
    assert bus.unsubscribe.call_count == 3
    chunk_cache.dispose.assert_called_once()

    canvas.on_detach(None)
    assert chunk_cache.dispose.call_count == 2


def test_fit_map_zoom_actual_and_focus_world_pos(tmp_path: Path) -> None:
    canvas, doc, camera, _, _, _ = _setup(tmp_path, with_doc=False)
    assert doc is None
    canvas.fit_map()
    camera.fit_to_rect.assert_called_once_with((0.0, 0.0, 256.0, 256.0), (800.0, 600.0))

    canvas2, doc2, camera2, _, _, _ = _setup(tmp_path, with_doc=True)
    assert doc2 is not None
    canvas2.fit_map()
    camera2.fit_to_rect.assert_called_once()

    canvas2.zoom_actual()
    camera2.zoom_to_actual_size.assert_called_once()

    canvas2.focus_world_pos(120.5, -45.0)
    camera2.center_on.assert_called_once_with(120.5, -45.0)


def test_update_dispatches_all_tools_and_skips_when_panning(tmp_path: Path) -> None:
    canvas, doc, _, _, _, _ = _setup(tmp_path)
    assert doc is not None
    canvas.mouse.is_pressed.return_value = True

    with patch("scripts.canvases.map_canvas.service._map_tools") as mock_tools:
        for tool in (
            "paint",
            "erase",
            "fill",
            "rect",
            "eyedropper",
            "select_tiles",
            "select_object",
        ):
            canvas.editor_state.active_tool = tool  # type: ignore[assignment]
            canvas.update(0.016)

        assert mock_tools._handle_paint_or_erase.call_count == 2
        mock_tools._apply_flood_fill.assert_called_once()
        mock_tools._handle_rect_tool.assert_called_once()
        mock_tools._apply_eyedropper.assert_called_once()
        mock_tools._handle_marquee_select.assert_called_once()
        mock_tools._handle_object_tool.assert_called_once()

        # Space down skips tool dispatch
        mock_tools.reset_mock()
        canvas.input.is_down.side_effect = lambda k: k == "space"
        canvas.update(0.016)
        mock_tools._handle_object_tool.assert_not_called()

    # No active doc -> update returns early
    canvas.project.workspace.active = None
    canvas.update(0.016)


def test_resolve_frame_textures_caching_and_oversized(tmp_path: Path) -> None:
    canvas, doc, _, _, assets, _ = _setup(tmp_path)
    assert doc is not None
    doc.tilesets[1] = TilesetEntryModel(gid=1, asset_id="normal")
    doc.tilesets[2] = TilesetEntryModel(gid=2, asset_id="tall")
    doc.tilesets[3] = TilesetEntryModel(gid=3, asset_id="missing")

    tex_normal = FakeTexture(width=16, height=16)
    tex_tall = FakeTexture(width=32, height=48)
    assets.try_get_asset.side_effect = lambda aid: {
        "normal": tex_normal,
        "tall": tex_tall,
    }.get(aid)

    g1, o1, oh1 = canvas._resolve_frame_textures(doc, 16, 16, 1)
    assert g1[1] is tex_normal
    assert g1[2] is tex_tall
    assert g1[3] is None
    assert o1 == {1: False, 2: True, 3: False}
    assert oh1 == (16.0, 32.0)

    # Cached call with same revision/gen/tile size does not re-query assets
    assets.try_get_asset.reset_mock()
    g2, o2, oh2 = canvas._resolve_frame_textures(doc, 16, 16, 1)
    assets.try_get_asset.assert_not_called()
    assert g2 is g1 and o2 is o1 and oh2 == oh1


def test_prepare_cache_collects_visible_chunks_and_render_submit(tmp_path: Path) -> None:
    canvas, doc, _, _, _, chunk_cache = _setup(tmp_path)
    assert doc is not None
    chunk = ChunkModel(chunk_x=0, chunk_y=0, layers={"0": [0] * 256})
    doc.chunks["0,0"] = chunk
    doc.chunks["50,50"] = ChunkModel(chunk_x=50, chunk_y=50, layers={"0": [0] * 256})

    baked = canvas.prepare_cache()
    assert baked == 2
    chunk_cache.prepare_bakes.assert_called_once()
    visible_arg = chunk_cache.prepare_bakes.call_args.args[1]
    assert [ck for ck, _ in visible_arg] == ["0,0"]

    # render_submit submits custom draw call
    renderer = MagicMock()
    canvas.render_submit(renderer)
    renderer.render_custom.assert_called_once()

    # No doc -> prepare_cache returns 0 and render_submit does nothing
    canvas.project.workspace.active = None
    assert canvas.prepare_cache() == 0
    renderer.reset_mock()
    canvas.render_submit(renderer)
    renderer.render_custom.assert_not_called()


def test_notify_context_and_delegate_methods(tmp_path: Path) -> None:
    canvas, doc, _, bus, _, _ = _setup(tmp_path)
    assert doc is not None

    canvas._notify_context("tile")
    assert doc.inspector_context == "tile"
    bus.publish.assert_called_once_with(events.MAP_SELECTION_CHANGED, "tile")

    with (
        patch("scripts.canvases.map_canvas.service._map_tools") as mock_tools,
        patch("scripts.canvases.map_canvas.service._map_render") as mock_render,
    ):
        canvas._stamp_cell(doc, (0, 0), erase=False)
        canvas._commit_brush_cells(doc, "0", [(0, 0)], label="L")
        canvas._commit_stroke(doc)
        canvas._apply_flood_fill(doc, (0, 0))
        canvas._handle_rect_tool(doc, left_pressed=False, left_released=False)
        canvas._apply_eyedropper(doc, (0, 0))
        canvas._handle_marquee_select(doc, left_pressed=False, left_released=False)
        canvas._pick_object(doc, (0.0, 0.0))
        canvas._handle_object_tool(
            doc, world_pos=(0.0, 0.0), pressed=False, down=False, released=False
        )
        canvas.create_object_at_center()
        assert mock_tools._stamp_cell.called
        assert mock_tools.create_object_at_center.called

        canvas._draw_map(MagicMock())
        canvas._draw_collision_overlay(doc, [], 16, 16, 16, 1.0)
        canvas._draw_objects_overlay(doc, 1.0, 1.0)
        canvas._draw_tool_preview(doc, 16, 16, 1.0)
        assert mock_render._draw_map.called
        assert mock_render._draw_collision_overlay.called
        assert mock_render._draw_objects_overlay.called
        assert mock_render._draw_tool_preview.called
