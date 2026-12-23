"""Tilemap tool interaction handlers extracted from ``map_canvas``."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from scripts.core.command import CompositeCommand
from scripts.core.commands.map_commands import (
    AddObjectCommand,
    AddTilesetEntriesCommand,
    MoveObjectsCommand,
    PaintTilesCommand,
)
from scripts.core.models.map_document import (
    MapDocument,
    MapObjectModel,
    TilesetEntryModel,
    flood_fill_cells,
    rect_cells,
)

if TYPE_CHECKING:
    from scripts.editor_nodes.map_canvas import MapCanvas

_OBJ_HIT_RADIUS = 10.0


def _handle_paint_or_erase(
    canvas: MapCanvas,
    doc: MapDocument,
    *,
    erasing_tool: bool,
    left_pressed: bool,
    left_down: bool,
    left_released: bool,
    right_pressed: bool,
    right_down: bool,
    right_released: bool,
) -> None:
    if not canvas._painting_active:
        if left_pressed:
            canvas._painting_active = True
            canvas._paint_erasing = erasing_tool
            canvas._stroke_changes.clear()
            canvas._pending_stroke_cells.clear()
        elif right_pressed and not erasing_tool:
            canvas._painting_active = True
            canvas._paint_erasing = True
            canvas._stroke_changes.clear()
            canvas._pending_stroke_cells.clear()

    if canvas._painting_active:
        active_down = (
            right_down if (canvas._paint_erasing and not erasing_tool) else left_down
        )
        active_rel = (
            right_released
            if (canvas._paint_erasing and not erasing_tool)
            else left_released
        )

        if active_down and canvas.hovered_cell is not None:
            _stamp_cell(canvas, doc, canvas.hovered_cell, erase=canvas._paint_erasing)
        if active_rel or not active_down:
            _commit_stroke(canvas, doc)


def _stamp_cell(
    canvas: MapCanvas, doc: MapDocument, cell: tuple[int, int], *, erase: bool
) -> None:
    layer_id = doc.ensure_active_layer()
    if not layer_id or layer_id not in doc.layers:
        return
    if not erase and doc.active_gid <= 0 and doc.pending_asset_id:
        canvas._pending_stroke_cells.add(cell)
        return
    new_gid = 0 if erase else doc.active_gid
    if not erase and new_gid <= 0:
        return
    gx, gy = cell
    key = (layer_id, gx, gy)
    current = doc.get_tile(layer_id, gx, gy)
    if current == new_gid:
        return
    orig_old = (
        canvas._stroke_changes[key][0] if key in canvas._stroke_changes else current
    )
    doc.set_tile(layer_id, gx, gy, new_gid)
    if orig_old == new_gid:
        canvas._stroke_changes.pop(key, None)
    else:
        canvas._stroke_changes[key] = (orig_old, new_gid)


def _commit_brush_cells(
    canvas: MapCanvas,
    doc: MapDocument,
    layer_id: str,
    cells: list[tuple[int, int]],
    *,
    label: str,
) -> None:
    if not cells or layer_id not in doc.layers:
        return
    pending_id = doc.pending_asset_id
    if pending_id:
        existing = doc.find_gid_for_asset(pending_id)
        if existing is not None:
            doc.pending_asset_id = None
            doc.active_gid = existing
            changes: dict[tuple[str, int, int], tuple[int, int]] = {}
            for gx, gy in cells:
                old_gid = doc.get_tile(layer_id, gx, gy)
                if old_gid != existing:
                    changes[(layer_id, gx, gy)] = (old_gid, existing)
            if changes and canvas.history is not None:
                canvas.history.execute(
                    PaintTilesCommand(doc=doc, changes=changes, label=label)
                )
            if canvas.editor_state is not None:
                canvas.editor_state.editing_physics_gid = existing
            canvas._notify_context("tile")
            return

        new_gid = max(
            doc.next_gid(),
            *(doc.get_tile(layer_id, gx, gy) + 1 for gx, gy in cells),
        )
        entry = TilesetEntryModel(gid=new_gid, asset_id=pending_id)
        changes = {}
        for gx, gy in cells:
            old_gid = doc.get_tile(layer_id, gx, gy)
            if old_gid != new_gid:
                changes[(layer_id, gx, gy)] = (old_gid, new_gid)
        if not changes or canvas.history is None:
            return
        doc.pending_asset_id = None
        cmd = CompositeCommand(
            label,
            [
                AddTilesetEntriesCommand(doc=doc, entries=[entry], label=label),
                PaintTilesCommand(doc=doc, changes=changes, label=label),
            ],
        )
        canvas.history.execute(cmd)
        if canvas.editor_state is not None:
            canvas.editor_state.editing_physics_gid = new_gid
        canvas._notify_context("tile")
        return

    if doc.active_gid <= 0:
        return
    changes = {}
    for gx, gy in cells:
        old_gid = doc.get_tile(layer_id, gx, gy)
        if old_gid != doc.active_gid:
            changes[(layer_id, gx, gy)] = (old_gid, doc.active_gid)
    if not changes or canvas.history is None:
        return
    canvas.history.execute(PaintTilesCommand(doc=doc, changes=changes, label=label))


def _commit_stroke(canvas: MapCanvas, doc: MapDocument) -> None:
    canvas._painting_active = False
    if canvas._pending_stroke_cells:
        cells = sorted(canvas._pending_stroke_cells)
        canvas._pending_stroke_cells.clear()
        layer_id = doc.ensure_active_layer()
        _commit_brush_cells(canvas, doc, layer_id, cells, label="Paint Tiles")
        return
    if not canvas._stroke_changes:
        return
    changes = dict(canvas._stroke_changes)
    canvas._stroke_changes.clear()
    label = "Erase Tiles" if canvas._paint_erasing else "Paint Tiles"
    if canvas.history is None:
        return
    # Revert preview writes first so History.execute applies cleanly once.
    for (layer_id, gx, gy), (old_gid, _new_gid) in changes.items():
        doc.set_tile(layer_id, gx, gy, old_gid)
    canvas.history.execute(PaintTilesCommand(doc=doc, changes=changes, label=label))


def _apply_flood_fill(
    canvas: MapCanvas, doc: MapDocument, cell: tuple[int, int] | None
) -> None:
    if cell is None:
        return
    layer_id = doc.ensure_active_layer()
    if layer_id not in doc.layers:
        return
    if doc.pending_asset_id:
        existing = doc.find_gid_for_asset(doc.pending_asset_id)
        fill_gid = existing if existing is not None else -1
    elif doc.active_gid > 0:
        fill_gid = doc.active_gid
    else:
        return
    cells = flood_fill_cells(doc, layer_id, cell[0], cell[1], fill_gid)
    if not cells:
        return
    _commit_brush_cells(canvas, doc, layer_id, cells, label="Flood Fill")


def _handle_rect_tool(
    canvas: MapCanvas, doc: MapDocument, *, left_pressed: bool, left_released: bool
) -> None:
    if left_pressed and canvas.hovered_cell is not None:
        canvas._rect_start = canvas.hovered_cell
    elif left_released and canvas._rect_start is not None:
        end_cell = canvas.hovered_cell or canvas._rect_start
        layer_id = doc.ensure_active_layer()
        if layer_id in doc.layers and (
            doc.active_gid > 0 or bool(doc.pending_asset_id)
        ):
            cells = rect_cells(
                canvas._rect_start[0],
                canvas._rect_start[1],
                end_cell[0],
                end_cell[1],
            )
            _commit_brush_cells(canvas, doc, layer_id, cells, label="Fill Rect")
        canvas._rect_start = None


def _apply_eyedropper(
    canvas: MapCanvas, doc: MapDocument, cell: tuple[int, int] | None
) -> None:
    if cell is None:
        return
    layer_id = doc.ensure_active_layer()
    gid = doc.get_tile(layer_id, cell[0], cell[1])
    if gid > 0 and gid in doc.tilesets:
        doc.pending_asset_id = None
        doc.active_gid = gid
        if canvas.editor_state is not None:
            canvas.editor_state.editing_physics_gid = gid
        canvas._notify_context("tile")


def _handle_marquee_select(
    canvas: MapCanvas, doc: MapDocument, *, left_pressed: bool, left_released: bool
) -> None:
    if left_pressed and canvas.hovered_cell is not None:
        canvas._marquee_start = canvas.hovered_cell
    elif left_released and canvas._marquee_start is not None:
        end_cell = canvas.hovered_cell or canvas._marquee_start
        x0 = min(canvas._marquee_start[0], end_cell[0])
        y0 = min(canvas._marquee_start[1], end_cell[1])
        w = abs(end_cell[0] - canvas._marquee_start[0]) + 1
        h = abs(end_cell[1] - canvas._marquee_start[1]) + 1
        doc.selected_tiles_rect = (x0, y0, w, h)
        canvas._marquee_start = None


def _pick_object(
    canvas: MapCanvas, doc: MapDocument, world_pos: tuple[float, float]
) -> int | None:
    wx, wy = world_pos
    zoom = max(0.25, canvas.camera.effective_zoom() if canvas.camera else 1.0)
    radius = _OBJ_HIT_RADIUS / zoom
    for idx in range(len(doc.objects) - 1, -1, -1):
        obj = doc.objects[idx]
        if math.hypot(wx - obj.world_x, wy - obj.world_y) <= radius:
            return idx
    return None


def _handle_object_tool(
    canvas: MapCanvas,
    doc: MapDocument,
    *,
    world_pos: tuple[float, float],
    pressed: bool,
    down: bool,
    released: bool,
) -> None:
    shift = (
        (canvas.input.is_down("left_shift") or canvas.input.is_down("right_shift"))
        if canvas.input is not None
        else False
    )
    if pressed:
        hit = _pick_object(canvas, doc, world_pos)
        if hit is not None:
            if shift:
                if hit in doc.selected_object_indices:
                    doc.selected_object_indices.remove(hit)
                else:
                    doc.selected_object_indices.append(hit)
            elif hit not in doc.selected_object_indices:
                doc.selected_object_indices = [hit]
            canvas._notify_context("object")
            canvas._obj_dragging = True
            canvas._obj_drag_start_world = world_pos
            canvas._obj_drag_origins = {
                i: (doc.objects[i].world_x, doc.objects[i].world_y)
                for i in doc.selected_object_indices
                if 0 <= i < len(doc.objects)
            }
        else:
            if not shift:
                doc.selected_object_indices = []
                canvas._notify_context("settings")
    elif canvas._obj_dragging and down:
        dx = world_pos[0] - canvas._obj_drag_start_world[0]
        dy = world_pos[1] - canvas._obj_drag_start_world[1]
        snap = (
            canvas.editor_state.snap_enabled
            if canvas.editor_state is not None
            else False
        )
        for idx, (ox, oy) in canvas._obj_drag_origins.items():
            if 0 <= idx < len(doc.objects):
                nx, ny = ox + dx, oy + dy
                if snap:
                    nx, ny = canvas.grid.snap(nx, ny)
                doc.objects[idx].world_x = nx
                doc.objects[idx].world_y = ny
        if canvas._obj_drag_origins:
            doc.invalidate_caches()
    elif canvas._obj_dragging and released:
        canvas._obj_dragging = False
        moves: dict[int, tuple[tuple[float, float], tuple[float, float]]] = {}
        for idx, (ox, oy) in canvas._obj_drag_origins.items():
            if 0 <= idx < len(doc.objects):
                nx, ny = doc.objects[idx].world_x, doc.objects[idx].world_y
                if (nx, ny) != (ox, oy):
                    moves[idx] = ((ox, oy), (nx, ny))
                    # Revert preview so MoveObjectsCommand applies cleanly.
                    doc.objects[idx].world_x = ox
                    doc.objects[idx].world_y = oy
        canvas._obj_drag_origins.clear()
        if moves and canvas.history is not None:
            canvas.history.begin_gesture()
            try:
                canvas.history.execute(
                    MoveObjectsCommand(doc=doc, moves=moves, label="Move Objects")
                )
            finally:
                canvas.history.end_gesture()


def create_object_at_center(canvas: MapCanvas) -> None:
    doc = canvas.document
    if doc is None or canvas.history is None:
        return
    cx, cy = (
        (float(canvas.camera.pos[0]), float(canvas.camera.pos[1]))
        if canvas.camera is not None
        else (0.0, 0.0)
    )
    if canvas.editor_state is not None and canvas.editor_state.snap_enabled:
        cx, cy = canvas.grid.snap(cx, cy)
    obj = MapObjectModel(type="object", world_x=cx, world_y=cy, properties={})
    canvas.history.execute(AddObjectCommand(doc=doc, obj=obj))
    canvas._notify_context("object")
