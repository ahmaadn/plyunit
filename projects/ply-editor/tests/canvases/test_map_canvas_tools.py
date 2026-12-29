"""Flow-oriented unit tests for map_canvas._tools."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from scripts.canvases.map_canvas import _tools
from scripts.core.models.editor_state import EditorStateService
from scripts.core.models.map_document import (
    MapDocument,
    MapObjectModel,
    TilesetEntryModel,
)
from scripts.services.history import HistoryService
from scripts.services.project import ProjectService
from tests.conftest import make_map_canvas


def _setup(tmp_path: Path) -> tuple[MagicMock, MapDocument, HistoryService]:
    doc = MapDocument.new_empty()
    doc.file_path = tmp_path / "map.json"
    doc.settings.tile_size = (16, 16)
    doc.settings.chunk_size = 16
    doc.tilesets[1] = TilesetEntryModel(gid=1, asset_id="grass")
    doc.tilesets[2] = TilesetEntryModel(gid=2, asset_id="stone")
    doc.active_gid = 1

    project = ProjectService(global_config_path=tmp_path / "settings.json")
    project.workspace.add(doc)
    history = HistoryService(project=project)

    camera = MagicMock()
    camera.effective_zoom.return_value = 1.0
    camera.pos = (32.0, 48.0)

    input_svc = MagicMock()
    input_svc.is_down.return_value = False

    state = EditorStateService()
    canvas = make_map_canvas(
        project=project,
        history=history,
        camera=camera,
        input_svc=input_svc,
        editor_state=state,
    )
    return canvas, doc, history  # type: ignore[return-value]


def test_paint_stroke_coalesces_and_supports_undo_redo(tmp_path: Path) -> None:
    canvas, doc, history = _setup(tmp_path)
    layer_id = doc.ensure_active_layer()

    # Begin stroke at (0, 0)
    canvas.hovered_cell = (0, 0)
    _tools._handle_paint_or_erase(
        canvas,
        doc,
        erasing_tool=False,
        left_pressed=True,
        left_down=True,
        left_released=False,
        right_pressed=False,
        right_down=False,
        right_released=False,
    )
    assert canvas._painting_active
    assert doc.get_tile(layer_id, 0, 0) == 1

    # Drag to (1, 0) and repeat (0, 0)
    canvas.hovered_cell = (1, 0)
    _tools._handle_paint_or_erase(
        canvas,
        doc,
        erasing_tool=False,
        left_pressed=False,
        left_down=True,
        left_released=False,
        right_pressed=False,
        right_down=False,
        right_released=False,
    )
    canvas.hovered_cell = (0, 0)
    _tools._handle_paint_or_erase(
        canvas,
        doc,
        erasing_tool=False,
        left_pressed=False,
        left_down=True,
        left_released=False,
        right_pressed=False,
        right_down=False,
        right_released=False,
    )

    # Release commits one PaintTilesCommand
    _tools._handle_paint_or_erase(
        canvas,
        doc,
        erasing_tool=False,
        left_pressed=False,
        left_down=False,
        left_released=True,
        right_pressed=False,
        right_down=False,
        right_released=False,
    )
    assert not canvas._painting_active
    assert history.undo_count == 1
    assert doc.get_tile(layer_id, 0, 0) == 1
    assert doc.get_tile(layer_id, 1, 0) == 1

    history.undo()
    assert doc.get_tile(layer_id, 0, 0) == 0
    assert doc.get_tile(layer_id, 1, 0) == 0

    history.redo()
    assert doc.get_tile(layer_id, 0, 0) == 1
    assert doc.get_tile(layer_id, 1, 0) == 1


def test_right_click_erase_and_pending_asset_commit(tmp_path: Path) -> None:
    canvas, doc, history = _setup(tmp_path)
    layer_id = doc.ensure_active_layer()
    doc.set_tile(layer_id, 2, 2, 1)

    # Right-click erase while on paint tool
    canvas.hovered_cell = (2, 2)
    _tools._handle_paint_or_erase(
        canvas,
        doc,
        erasing_tool=False,
        left_pressed=False,
        left_down=False,
        left_released=False,
        right_pressed=True,
        right_down=True,
        right_released=False,
    )
    assert doc.get_tile(layer_id, 2, 2) == 0
    _tools._handle_paint_or_erase(
        canvas,
        doc,
        erasing_tool=False,
        left_pressed=False,
        left_down=False,
        left_released=False,
        right_pressed=False,
        right_down=False,
        right_released=True,
    )
    assert history.undo_count == 1

    # Pending brand-new asset buffers cells and commits CompositeCommand
    doc.active_gid = 0
    doc.pending_asset_id = "new_brick"
    canvas.hovered_cell = (3, 3)
    _tools._handle_paint_or_erase(
        canvas,
        doc,
        erasing_tool=False,
        left_pressed=True,
        left_down=True,
        left_released=True,
        right_pressed=False,
        right_down=False,
        right_released=False,
    )
    assert doc.pending_asset_id is None
    assert doc.find_gid_for_asset("new_brick") is not None
    assert history.undo_count == 2
    assert history.can_undo

    # Pending asset that already exists reuses existing gid
    doc.pending_asset_id = "stone"
    _tools._commit_brush_cells(
        canvas, doc, layer_id, [(4, 4)], label="Paint Existing"
    )
    assert doc.pending_asset_id is None
    assert doc.active_gid == 2
    assert doc.get_tile(layer_id, 4, 4) == 2


def test_stamp_cell_noop_and_revert_to_original(tmp_path: Path) -> None:
    canvas, doc, history = _setup(tmp_path)
    layer_id = doc.ensure_active_layer()

    # No active_gid and no pending asset -> no-op
    doc.active_gid = 0
    doc.pending_asset_id = None
    _tools._stamp_cell(canvas, doc, (0, 0), erase=False)
    assert not canvas._stroke_changes

    # Setting a cell then erasing it in same stroke cancels out
    doc.active_gid = 1
    _tools._stamp_cell(canvas, doc, (0, 0), erase=False)
    assert (layer_id, 0, 0) in canvas._stroke_changes
    _tools._stamp_cell(canvas, doc, (0, 0), erase=True)
    assert (layer_id, 0, 0) not in canvas._stroke_changes
    _tools._commit_stroke(canvas, doc)
    assert history.undo_count == 0


def test_flood_fill_rect_eyedropper_and_marquee(tmp_path: Path) -> None:
    canvas, doc, history = _setup(tmp_path)
    layer_id = doc.ensure_active_layer()
    doc.set_tile(layer_id, 1, 1, 2)

    # Flood fill ignores None cell
    _tools._apply_flood_fill(canvas, doc, None)
    assert history.undo_count == 0

    # Flood fill replaces contiguous region
    doc.active_gid = 1
    _tools._apply_flood_fill(canvas, doc, (1, 1))
    assert doc.get_tile(layer_id, 1, 1) == 1
    assert history.undo_count == 1
    assert history.can_undo

    # Rect tool fills rectangle
    canvas.hovered_cell = (0, 0)
    _tools._handle_rect_tool(canvas, doc, left_pressed=True, left_released=False)
    canvas.hovered_cell = (1, 1)
    _tools._handle_rect_tool(canvas, doc, left_pressed=False, left_released=True)
    assert canvas._rect_start is None
    assert doc.get_tile(layer_id, 0, 1) == 1

    # Eyedropper picks valid gid
    doc.active_gid = 0
    doc.set_tile(layer_id, 2, 2, 2)
    _tools._apply_eyedropper(canvas, doc, None)
    assert doc.active_gid == 0
    _tools._apply_eyedropper(canvas, doc, (2, 2))
    assert doc.active_gid == 2
    assert canvas.editor_state.editing_physics_gid == 2

    # Marquee selection
    canvas.hovered_cell = (3, 4)
    _tools._handle_marquee_select(canvas, doc, left_pressed=True, left_released=False)
    canvas.hovered_cell = (1, 2)
    _tools._handle_marquee_select(canvas, doc, left_pressed=False, left_released=True)
    assert doc.selected_tiles_rect == (1, 2, 3, 3)
    assert canvas._marquee_start is None


def test_object_pick_shift_select_drag_snap_and_create(tmp_path: Path) -> None:
    canvas, doc, history = _setup(tmp_path)

    # Create object at camera center with snap enabled
    canvas.editor_state.snap_enabled = True
    canvas.grid.cell_size = (16, 16)
    _tools.create_object_at_center(canvas)
    assert len(doc.objects) == 1
    assert history.undo_count == 1
    assert (doc.objects[0].world_x, doc.objects[0].world_y) == (32.0, 48.0)

    # Add a second object directly
    doc.objects.append(MapObjectModel(type="npc", world_x=100.0, world_y=100.0))

    # Pick returns topmost matching object
    assert _tools._pick_object(canvas, doc, (35.0, 50.0)) == 0
    assert _tools._pick_object(canvas, doc, (500.0, 500.0)) is None

    # Click selects object 0
    _tools._handle_object_tool(
        canvas, doc, world_pos=(32.0, 48.0), pressed=True, down=True, released=False
    )
    assert doc.selected_object_indices == [0]
    assert canvas._obj_dragging

    # Drag with snap to (50, 62) -> snapped to (48, 64)
    _tools._handle_object_tool(
        canvas, doc, world_pos=(50.0, 62.0), pressed=False, down=True, released=False
    )
    assert (doc.objects[0].world_x, doc.objects[0].world_y) == (48.0, 64.0)

    # Release commits MoveObjectsCommand
    _tools._handle_object_tool(
        canvas, doc, world_pos=(50.0, 62.0), pressed=False, down=False, released=True
    )
    assert not canvas._obj_dragging
    assert history.undo_count == 2
    history.undo()
    assert (doc.objects[0].world_x, doc.objects[0].world_y) == (32.0, 48.0)

    # Shift-click adds second object, shift-click again deselects it
    canvas.input.is_down.side_effect = lambda k: k == "left_shift"
    _tools._handle_object_tool(
        canvas, doc, world_pos=(100.0, 100.0), pressed=True, down=True, released=False
    )
    assert doc.selected_object_indices == [0, 1]
    _tools._handle_object_tool(
        canvas, doc, world_pos=(100.0, 100.0), pressed=True, down=True, released=False
    )
    assert doc.selected_object_indices == [0]

    # Clicking empty space without shift clears selection
    canvas.input.is_down.side_effect = lambda _k: False
    _tools._handle_object_tool(
        canvas, doc, world_pos=(500.0, 500.0), pressed=True, down=False, released=True
    )
    assert doc.selected_object_indices == []
    assert doc.inspector_context == "settings"
