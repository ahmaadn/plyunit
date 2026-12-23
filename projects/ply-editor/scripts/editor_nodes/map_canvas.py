"""Interactive world-space viewport for editing tilemap ``MapDocument`` files."""

from __future__ import annotations

import logging
import math
from typing import TYPE_CHECKING, Any

import pyray as pr

import plyunit
from scripts.core import events, limits
from scripts.core.command import CompositeCommand
from scripts.core.commands.map_commands import (
    AddObjectCommand,
    AddTilesetEntriesCommand,
    MoveObjectsCommand,
    PaintTilesCommand,
)
from scripts.core.models.map_document import (
    ChunkModel,
    MapDocument,
    MapObjectModel,
    TilesetEntryModel,
    flood_fill_cells,
    layer_sort_key,
    rect_cells,
)
from scripts.editor_nodes.grid import EditorGrid
from scripts.editor_nodes.map_chunk_cache import (
    MapChunkCache,
    TierName,
    compute_layer_order_and_tiers,
    visible_chunk_range,
)
from scripts.services.map_io_service import (
    tile_dest_rect,
    tile_is_oversized,
    tile_overhang,
)

if TYPE_CHECKING:
    from scripts.editor_nodes.editor_camera import CameraCanvas2D
    from scripts.editor_nodes.viewport_provider import ViewportProvider
    from scripts.services.asset_service import AssetService
    from scripts.services.editor_state_service import EditorStateService
    from scripts.services.history_service import HistoryService
    from scripts.services.project_service import ProjectService

__all__ = ("MapCanvas",)

logger = logging.getLogger(__name__)

_SOLID_COL = (34, 211, 238, 220)
_SOLID_FILL = (34, 211, 238, 48)
_ONEWAY_COL = (245, 158, 11, 230)
_ONEWAY_FILL = (245, 158, 11, 56)
_BAKED_COL = (16, 185, 129, 220)
_BAKED_FILL = (16, 185, 129, 52)
_OBJ_COL = (148, 163, 184, 240)
_OBJ_SEL_COL = (34, 197, 94, 255)
_MARQUEE_COL = (56, 189, 248, 230)
_MARQUEE_FILL = (56, 189, 248, 45)
_OBJ_HIT_RADIUS = 10.0


class MapCanvas(plyunit.ServiceUnit):
    """Interactive tilemap viewport mirroring ``TileMapNode`` runtime semantics."""

    def __init__(
        self,
        *,
        grid: EditorGrid | None = None,
        chunk_cache: MapChunkCache | None = None,
    ) -> None:
        super().__init__("MapCanvas", tags={"service", "map_canvas", "canvas"})
        self.imgui_wants_mouse: bool = False
        self.imgui_wants_keyboard: bool = False

        self.grid: EditorGrid = grid if grid is not None else EditorGrid()
        self.chunk_cache: MapChunkCache = (
            chunk_cache if chunk_cache is not None else MapChunkCache()
        )
        self.hovered_cell: tuple[int, int] | None = None
        self.hovered_world: tuple[float, float] | None = None

        self._frame_tex_cache: (
            tuple[
                MapDocument,
                int,
                int,
                int,
                int,
                dict[int, Any],
                dict[int, bool],
                tuple[float, float],
            ]
            | None
        ) = None

        self._panning: bool = False
        self._event_active: bool = False

        # Active stroke / drag state
        self._painting_active: bool = False
        self._paint_erasing: bool = False
        self._stroke_changes: dict[tuple[str, int, int], tuple[int, int]] = {}
        self._pending_stroke_cells: set[tuple[int, int]] = set()

        self._rect_start: tuple[int, int] | None = None
        self._marquee_start: tuple[int, int] | None = None

        self._obj_dragging: bool = False
        self._obj_drag_start_world: tuple[float, float] = (0.0, 0.0)
        self._obj_drag_origins: dict[int, tuple[float, float]] = {}

        self.project: ProjectService | None = None
        self.history: HistoryService | None = None
        self.camera: CameraCanvas2D | None = None
        self.bus: plyunit.EventBus | None = None
        self.assets: AssetService | None = None
        self.input: plyunit.Input | None = None
        self.mouse: plyunit.Mouse | None = None
        self._viewport: ViewportProvider | None = None
        self.editor_state: EditorStateService | None = None

    def bind(
        self,
        *,
        project: ProjectService,
        history: HistoryService,
        camera: CameraCanvas2D,
        bus: plyunit.EventBus,
        assets: AssetService,
        input_svc: plyunit.Input,
        mouse: plyunit.Mouse,
        viewport: ViewportProvider,
        editor_state: EditorStateService,
    ) -> None:
        self.project = project
        self.history = history
        self.camera = camera
        self.bus = bus
        self.assets = assets
        self.input = input_svc
        self.mouse = mouse
        self._viewport = viewport
        self.editor_state = editor_state

    @property
    def document(self) -> MapDocument | None:
        if self.project is None:
            return None
        doc = self.project.workspace.active
        return doc if isinstance(doc, MapDocument) else None

    @property
    def active_tool(self) -> str:
        if self.editor_state is not None:
            return self.editor_state.active_tool
        return "paint"

    def _grid_toggles(self):
        if self.project is not None:
            return self.project.editor.grid
        return None

    def sync_from_document(self, doc: MapDocument) -> None:
        self.grid.cell_size = (
            max(1, int(doc.settings.tile_size[0])),
            max(1, int(doc.settings.tile_size[1])),
        )
        self.grid.chunk_size = max(1, int(doc.settings.chunk_size))
        toggles = self._grid_toggles()
        if toggles is not None:
            self.grid.visible = toggles.tile or toggles.chunk or toggles.origin
            self.grid.show_tile = toggles.tile
            self.grid.show_chunk = toggles.chunk
            self.grid.show_origin = toggles.origin

    def set_active(self) -> None:
        if self._event_active or self.bus is None:
            return
        self._event_active = True
        self.bus.subscribe(events.MAP_FIT_REQUESTED, self.fit_map)
        self.bus.subscribe(events.MAP_ZOOM_ACTUAL_REQUESTED, self.zoom_actual)
        self.bus.subscribe(events.MAP_FOCUS_WORLD_POS, self.focus_world_pos)

    def disable(self) -> None:
        if not self._event_active:
            return
        self._event_active = False
        self.reset()
        self.chunk_cache.dispose()
        self._frame_tex_cache = None
        if self.bus is not None:
            self.bus.unsubscribe(events.MAP_FIT_REQUESTED, self.fit_map)
            self.bus.unsubscribe(events.MAP_ZOOM_ACTUAL_REQUESTED, self.zoom_actual)
            self.bus.unsubscribe(
                events.MAP_FOCUS_WORLD_POS,
                self.focus_world_pos,  # pyrefly: ignore [bad-argument-type]
            )

    def on_detach(self, app: Any) -> None:
        _ = app
        self.chunk_cache.dispose()
        self._frame_tex_cache = None

    def reset(self) -> None:
        doc = self.document
        if doc is not None:
            if self._stroke_changes:
                for (layer_id, gx, gy), (
                    old_gid,
                    _new_gid,
                ) in self._stroke_changes.items():
                    doc.set_tile(layer_id, gx, gy, old_gid)
            if self._obj_drag_origins:
                for idx, (ox, oy) in self._obj_drag_origins.items():
                    if 0 <= idx < len(doc.objects):
                        doc.objects[idx].world_x = ox
                        doc.objects[idx].world_y = oy
                doc.invalidate_caches()
        self.chunk_cache.clear()
        self._frame_tex_cache = None
        self._panning = False
        self._painting_active = False
        self._stroke_changes.clear()
        self._pending_stroke_cells.clear()
        self._rect_start = None
        self._marquee_start = None
        self._obj_dragging = False
        self._obj_drag_origins.clear()

    def fit_map(self) -> None:
        if self.camera is None or self._viewport is None:
            return
        vp = self._viewport.viewport
        doc = self.document
        if doc is None:
            self.camera.fit_to_rect((0.0, 0.0, 256.0, 256.0), (vp.width, vp.height))
            return
        bx, by, bw, bh = doc.map_world_bounds()
        pad_x = max(16.0, bw * 0.1)
        pad_y = max(16.0, bh * 0.1)
        self.camera.fit_to_rect(
            (bx - pad_x, by - pad_y, bw + pad_x * 2.0, bh + pad_y * 2.0),
            (vp.width, vp.height),
        )

    def zoom_actual(self) -> None:
        if self.camera is not None:
            self.camera.zoom_to_actual_size()

    def focus_world_pos(self, world_x: float, world_y: float) -> None:
        if self.camera is not None:
            self.camera.center_on(float(world_x), float(world_y))

    def _notify_context(self, context: str) -> None:
        doc = self.document
        if doc is not None:
            doc.inspector_context = context  # type: ignore[assignment]
        if self.bus is not None:
            self.bus.publish(events.MAP_SELECTION_CHANGED, context)

    def update(self, dt: float) -> None:
        _ = dt
        doc = self.document
        if doc is None:
            return
        self.sync_from_document(doc)
        self._handle_zoom()
        self._handle_pan()

        space_down = self.input.is_down("space") if self.input is not None else False
        if self.mouse is None or self.camera is None:
            return

        world_pos = self.camera.screen_to_world(*self.mouse.position)
        self.hovered_world = world_pos
        self.hovered_cell = doc.world_to_grid(*world_pos)

        if self._panning or space_down:
            return

        left_pressed = self.mouse.is_pressed("left") and not self.imgui_wants_mouse
        left_down = self.mouse.is_down("left")
        left_released = self.mouse.is_released("left")
        right_pressed = self.mouse.is_pressed("right") and not self.imgui_wants_mouse
        right_down = self.mouse.is_down("right")
        right_released = self.mouse.is_released("right")

        tool = self.active_tool

        if tool in ("paint", "erase"):
            self._handle_paint_or_erase(
                doc,
                erasing_tool=(tool == "erase"),
                left_pressed=left_pressed,
                left_down=left_down,
                left_released=left_released,
                right_pressed=right_pressed,
                right_down=right_down,
                right_released=right_released,
            )
        elif tool == "fill":
            if left_pressed:
                self._apply_flood_fill(doc, self.hovered_cell)
        elif tool == "rect":
            self._handle_rect_tool(
                doc, left_pressed=left_pressed, left_released=left_released
            )
        elif tool == "eyedropper":
            if left_pressed:
                self._apply_eyedropper(doc, self.hovered_cell)
        elif tool == "select_tiles":
            self._handle_marquee_select(
                doc, left_pressed=left_pressed, left_released=left_released
            )
        elif tool == "select_object":
            self._handle_object_tool(
                doc,
                world_pos=world_pos,
                pressed=left_pressed,
                down=left_down,
                released=left_released,
            )

    def _handle_zoom(self) -> None:
        if self.imgui_wants_mouse or self.mouse is None or self.camera is None:
            return
        wheel = self.mouse.get_wheel_move()
        if wheel:
            self.camera.zoom_by(wheel * limits.ZOOM_STEP)

    def _handle_pan(self) -> None:
        if self.mouse is None or self.input is None or self.camera is None:
            return
        middle = self.mouse.is_down("middle")
        space = self.input.is_down("space")
        left = self.mouse.is_down("left")

        if self._panning:
            if not (middle or left):
                self._panning = False
                return
            mx, my = self.mouse.movement
            zoom = self.camera.effective_zoom()
            if zoom > 0:
                self.camera.pan_by(-mx / zoom, -my / zoom)
            return

        if (middle or (left and space)) and not self.imgui_wants_mouse:
            self._panning = True

    def _handle_paint_or_erase(
        self,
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
        if not self._painting_active:
            if left_pressed:
                self._painting_active = True
                self._paint_erasing = erasing_tool
                self._stroke_changes.clear()
                self._pending_stroke_cells.clear()
            elif right_pressed and not erasing_tool:
                self._painting_active = True
                self._paint_erasing = True
                self._stroke_changes.clear()
                self._pending_stroke_cells.clear()

        if self._painting_active:
            active_down = (
                right_down if (self._paint_erasing and not erasing_tool) else left_down
            )
            active_rel = (
                right_released
                if (self._paint_erasing and not erasing_tool)
                else left_released
            )

            if active_down and self.hovered_cell is not None:
                self._stamp_cell(doc, self.hovered_cell, erase=self._paint_erasing)
            if active_rel or not active_down:
                self._commit_stroke(doc)

    def _stamp_cell(
        self, doc: MapDocument, cell: tuple[int, int], *, erase: bool
    ) -> None:
        layer_id = doc.ensure_active_layer()
        if not layer_id or layer_id not in doc.layers:
            return
        if not erase and doc.active_gid <= 0 and doc.pending_asset_id:
            self._pending_stroke_cells.add(cell)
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
            self._stroke_changes[key][0] if key in self._stroke_changes else current
        )
        doc.set_tile(layer_id, gx, gy, new_gid)
        if orig_old == new_gid:
            self._stroke_changes.pop(key, None)
        else:
            self._stroke_changes[key] = (orig_old, new_gid)

    def _commit_brush_cells(
        self,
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
                if changes:
                    if self.history is not None:
                        self.history.execute(
                            PaintTilesCommand(doc=doc, changes=changes, label=label)
                        )
                    else:
                        for (lid, gx, gy), (_old, new_gid) in changes.items():
                            doc.set_tile(lid, gx, gy, new_gid)
                        doc.mark_dirty()
                if self.editor_state is not None:
                    self.editor_state.editing_physics_gid = existing
                self._notify_context("tile")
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
            if not changes:
                return
            doc.pending_asset_id = None
            if self.history is not None:
                cmd = CompositeCommand(
                    label,
                    [
                        AddTilesetEntriesCommand(doc=doc, entries=[entry], label=label),
                        PaintTilesCommand(doc=doc, changes=changes, label=label),
                    ],
                )
                self.history.execute(cmd)
            else:
                doc.tilesets[entry.gid] = entry
                doc.active_gid = entry.gid
                for (lid, gx, gy), (_old, gid) in changes.items():
                    doc.set_tile(lid, gx, gy, gid)
                doc.mark_dirty()
            if self.editor_state is not None:
                self.editor_state.editing_physics_gid = new_gid
            self._notify_context("tile")
            return

        if doc.active_gid <= 0:
            return
        changes = {}
        for gx, gy in cells:
            old_gid = doc.get_tile(layer_id, gx, gy)
            if old_gid != doc.active_gid:
                changes[(layer_id, gx, gy)] = (old_gid, doc.active_gid)
        if not changes:
            return
        if self.history is not None:
            self.history.execute(
                PaintTilesCommand(doc=doc, changes=changes, label=label)
            )
        else:
            for (lid, gx, gy), (_old, new_gid) in changes.items():
                doc.set_tile(lid, gx, gy, new_gid)
            doc.mark_dirty()

    def _commit_stroke(self, doc: MapDocument) -> None:
        self._painting_active = False
        if self._pending_stroke_cells:
            cells = sorted(self._pending_stroke_cells)
            self._pending_stroke_cells.clear()
            layer_id = doc.ensure_active_layer()
            self._commit_brush_cells(doc, layer_id, cells, label="Paint Tiles")
            return
        if not self._stroke_changes:
            return
        changes = dict(self._stroke_changes)
        self._stroke_changes.clear()
        label = "Erase Tiles" if self._paint_erasing else "Paint Tiles"
        if self.history is not None:
            # Revert preview writes first so History.execute applies cleanly once.
            for (layer_id, gx, gy), (old_gid, _new_gid) in changes.items():
                doc.set_tile(layer_id, gx, gy, old_gid)
            self.history.execute(
                PaintTilesCommand(doc=doc, changes=changes, label=label)
            )
        else:
            doc.mark_dirty()

    def _apply_flood_fill(self, doc: MapDocument, cell: tuple[int, int] | None) -> None:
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
        self._commit_brush_cells(doc, layer_id, cells, label="Flood Fill")

    def _handle_rect_tool(
        self, doc: MapDocument, *, left_pressed: bool, left_released: bool
    ) -> None:
        if left_pressed and self.hovered_cell is not None:
            self._rect_start = self.hovered_cell
        elif left_released and self._rect_start is not None:
            end_cell = self.hovered_cell or self._rect_start
            layer_id = doc.ensure_active_layer()
            if layer_id in doc.layers and (
                doc.active_gid > 0 or bool(doc.pending_asset_id)
            ):
                cells = rect_cells(
                    self._rect_start[0],
                    self._rect_start[1],
                    end_cell[0],
                    end_cell[1],
                )
                self._commit_brush_cells(doc, layer_id, cells, label="Fill Rect")
            self._rect_start = None

    def _apply_eyedropper(self, doc: MapDocument, cell: tuple[int, int] | None) -> None:
        if cell is None:
            return
        layer_id = doc.ensure_active_layer()
        gid = doc.get_tile(layer_id, cell[0], cell[1])
        if gid > 0 and gid in doc.tilesets:
            doc.pending_asset_id = None
            doc.active_gid = gid
            if self.editor_state is not None:
                self.editor_state.editing_physics_gid = gid
            self._notify_context("tile")

    def _handle_marquee_select(
        self, doc: MapDocument, *, left_pressed: bool, left_released: bool
    ) -> None:
        if left_pressed and self.hovered_cell is not None:
            self._marquee_start = self.hovered_cell
        elif left_released and self._marquee_start is not None:
            end_cell = self.hovered_cell or self._marquee_start
            x0 = min(self._marquee_start[0], end_cell[0])
            y0 = min(self._marquee_start[1], end_cell[1])
            w = abs(end_cell[0] - self._marquee_start[0]) + 1
            h = abs(end_cell[1] - self._marquee_start[1]) + 1
            doc.selected_tiles_rect = (x0, y0, w, h)
            self._marquee_start = None

    def _pick_object(
        self, doc: MapDocument, world_pos: tuple[float, float]
    ) -> int | None:
        wx, wy = world_pos
        zoom = max(0.25, self.camera.effective_zoom() if self.camera else 1.0)
        radius = _OBJ_HIT_RADIUS / zoom
        for idx in range(len(doc.objects) - 1, -1, -1):
            obj = doc.objects[idx]
            if math.hypot(wx - obj.world_x, wy - obj.world_y) <= radius:
                return idx
        return None

    def _handle_object_tool(
        self,
        doc: MapDocument,
        *,
        world_pos: tuple[float, float],
        pressed: bool,
        down: bool,
        released: bool,
    ) -> None:
        shift = (
            (self.input.is_down("left_shift") or self.input.is_down("right_shift"))
            if self.input is not None
            else False
        )
        if pressed:
            hit = self._pick_object(doc, world_pos)
            if hit is not None:
                if shift:
                    if hit in doc.selected_object_indices:
                        doc.selected_object_indices.remove(hit)
                    else:
                        doc.selected_object_indices.append(hit)
                elif hit not in doc.selected_object_indices:
                    doc.selected_object_indices = [hit]
                self._notify_context("object")
                self._obj_dragging = True
                self._obj_drag_start_world = world_pos
                self._obj_drag_origins = {
                    i: (doc.objects[i].world_x, doc.objects[i].world_y)
                    for i in doc.selected_object_indices
                    if 0 <= i < len(doc.objects)
                }
            else:
                if not shift:
                    doc.selected_object_indices = []
                    self._notify_context("settings")
        elif self._obj_dragging and down:
            dx = world_pos[0] - self._obj_drag_start_world[0]
            dy = world_pos[1] - self._obj_drag_start_world[1]
            snap = (
                self.editor_state.snap_enabled
                if self.editor_state is not None
                else False
            )
            for idx, (ox, oy) in self._obj_drag_origins.items():
                if 0 <= idx < len(doc.objects):
                    nx, ny = ox + dx, oy + dy
                    if snap:
                        nx, ny = self.grid.snap(nx, ny)
                    doc.objects[idx].world_x = nx
                    doc.objects[idx].world_y = ny
            if self._obj_drag_origins:
                doc.invalidate_caches()
        elif self._obj_dragging and released:
            self._obj_dragging = False
            moves: dict[int, tuple[tuple[float, float], tuple[float, float]]] = {}
            for idx, (ox, oy) in self._obj_drag_origins.items():
                if 0 <= idx < len(doc.objects):
                    nx, ny = doc.objects[idx].world_x, doc.objects[idx].world_y
                    if (nx, ny) != (ox, oy):
                        moves[idx] = ((ox, oy), (nx, ny))
            self._obj_drag_origins.clear()
            if moves and self.history is not None:
                self.history.execute(
                    MoveObjectsCommand(doc=doc, moves=moves, label="Move Objects")
                )

    def create_object_at_center(self) -> None:
        doc = self.document
        if doc is None or self.history is None:
            return
        cx, cy = (
            (float(self.camera.pos[0]), float(self.camera.pos[1]))
            if self.camera is not None
            else (0.0, 0.0)
        )
        if self.editor_state is not None and self.editor_state.snap_enabled:
            cx, cy = self.grid.snap(cx, cy)
        obj = MapObjectModel(type="object", world_x=cx, world_y=cy, properties={})
        self.history.execute(AddObjectCommand(doc=doc, obj=obj))
        self._notify_context("object")

    def _assets_generation(self) -> int:
        if self.assets is None:
            return 0
        return int(getattr(self.assets, "generation", 0))

    def _resolve_frame_textures(
        self, doc: MapDocument, tw: int, th: int, assets_gen: int
    ) -> tuple[dict[int, Any], dict[int, bool], tuple[float, float]]:
        cached = self._frame_tex_cache
        if (
            cached is not None
            and cached[0] is doc
            and cached[1] == doc.revision
            and cached[2] == assets_gen
            and cached[3] == tw
            and cached[4] == th
        ):
            return cached[5], cached[6], cached[7]

        gid_textures: dict[int, Any] = {}
        gid_oversized: dict[int, bool] = {}
        max_over_x = 0.0
        max_over_y = 0.0
        ts = (tw, th)
        if self.assets is not None:
            try_get = self.assets.try_get_asset
            for gid, entry in doc.tilesets.items():
                tex = try_get(entry.asset_id)
                gid_textures[gid] = tex
                if tex is not None:
                    _sx, _sy, sw, sh = tex.source_rect
                    if tile_is_oversized(ts, sw, sh):
                        gid_oversized[gid] = True
                        ox, oy = tile_overhang(ts, sw, sh)
                        if ox > max_over_x:
                            max_over_x = ox
                        if oy > max_over_y:
                            max_over_y = oy
                    else:
                        gid_oversized[gid] = False
                else:
                    gid_oversized[gid] = False
        overhang = (max_over_x, max_over_y)
        self._frame_tex_cache = (
            doc,
            doc.revision,
            assets_gen,
            tw,
            th,
            gid_textures,
            gid_oversized,
            overhang,
        )
        return gid_textures, gid_oversized, overhang

    @staticmethod
    def _collect_visible_chunks(
        doc: MapDocument,
        view_rect: tuple[float, float, float, float],
        px_w: int,
        px_h: int,
        overhang: tuple[float, float],
    ) -> list[tuple[str, ChunkModel]]:
        chunk_range = visible_chunk_range(view_rect, px_w, px_h, overhang=overhang)
        if chunk_range is None:
            return []
        min_cx, max_cx, min_cy, max_cy = chunk_range
        chunks_get = doc.chunks.get
        visible: list[tuple[str, ChunkModel]] = []
        for cy in range(min_cy, max_cy + 1):
            for cx in range(min_cx, max_cx + 1):
                ck = f"{cx},{cy}"
                chunk = chunks_get(ck)
                if chunk is not None:
                    visible.append((ck, chunk))
        return visible

    def prepare_cache(self) -> int:
        """Bake dirty visible chunk render textures outside the main draw pass.

        Call this before ``window.begin_drawing()`` so Raylib's
        ``begin_texture_mode`` / ``end_texture_mode`` never disrupts the active
        camera or main framebuffer.
        """
        doc = self.document
        if doc is None or self.camera is None:
            return 0
        self.sync_from_document(doc)
        tw = max(1, int(doc.settings.tile_size[0]))
        th = max(1, int(doc.settings.tile_size[1]))
        cs = max(1, int(doc.settings.chunk_size))
        px_w = cs * tw
        px_h = cs * th
        assets_gen = self._assets_generation()
        gid_textures, _gid_oversized, overhang = self._resolve_frame_textures(
            doc, tw, th, assets_gen
        )
        view_rect = self.camera.get_view_rect()
        visible_pairs = self._collect_visible_chunks(
            doc, view_rect, px_w, px_h, overhang
        )
        cam_center = (
            (view_rect[0] + view_rect[2]) * 0.5,
            (view_rect[1] + view_rect[3]) * 0.5,
        )
        return self.chunk_cache.prepare_bakes(
            doc,
            visible_pairs,
            cam_center,
            gid_textures,
            assets_generation=assets_gen,
        )

    def render_submit(self, renderer: plyunit.Renderer) -> None:
        if self.document is None:
            return
        renderer.render_custom(
            draw_func=self._draw_map,
            pass_name="world",
            z=100,
            layer=100,
            screen_space=False,
        )

    def _draw_map(self, canvas: plyunit.Canvas2D) -> None:
        _ = canvas
        doc = self.document
        if self.camera is None or doc is None:
            return
        pr.rl_set_texture(0)
        tw = max(1, int(doc.settings.tile_size[0]))
        th = max(1, int(doc.settings.tile_size[1]))
        cs = max(1, int(doc.settings.chunk_size))
        px_w = cs * tw
        px_h = cs * th

        # Subtle map background bounds fill
        bg = doc.settings.background_color
        bx, by, bw, bh = doc.map_world_bounds()
        pr.draw_rectangle(
            round(bx),
            round(by),
            max(1, round(bw)),
            max(1, round(bh)),
            pr.Color(bg[0], bg[1], bg[2], bg[3]),
        )

        # Resolve tileset textures and overhang once per frame.
        assets_gen = self._assets_generation()
        gid_textures, gid_oversized, overhang = self._resolve_frame_textures(
            doc, tw, th, assets_gen
        )
        # Invalidate any stale RTs without touching begin_texture_mode / unload here.
        self.chunk_cache.sync(doc, assets_generation=assets_gen, defer_unload=True)

        # O(visible) integer chunk culling using math.floor
        view_rect = self.camera.get_view_rect()
        visible_pairs = self._collect_visible_chunks(
            doc, view_rect, px_w, px_h, overhang
        )
        visible_chunks = [chunk for _ck, chunk in visible_pairs]

        origin = pr.Vector2(0.0, 0.0)
        white = pr.Color(255, 255, 255, 255)
        has_oversized = overhang[0] > 0.0 or overhang[1] > 0.0
        if self.chunk_cache.mode == "per_layer":
            self._draw_layers_per_layer_mode(
                doc,
                visible_pairs,
                tw,
                th,
                cs,
                px_w,
                px_h,
                gid_textures=gid_textures,
                gid_oversized=gid_oversized,
                has_oversized=has_oversized,
                origin=origin,
            )
        else:
            self._draw_layers_three_tier_mode(
                doc,
                visible_pairs,
                tw,
                th,
                cs,
                px_w,
                px_h,
                gid_textures=gid_textures,
                gid_oversized=gid_oversized,
                has_oversized=has_oversized,
                origin=origin,
                white=white,
            )

        view_size = (
            (self._viewport.viewport.width, self._viewport.viewport.height)
            if self._viewport is not None
            else (640.0, 400.0)
        )
        self.grid.draw(self.camera, view_size)

        zoom = max(0.001, self.camera.effective_zoom())
        thickness = max(0.15, 1.3 / zoom)
        toggles = self._grid_toggles()

        if toggles is not None and toggles.collision:
            self._draw_collision_overlay(doc, visible_chunks, tw, th, cs, thickness)
        if toggles is None or toggles.objects:
            self._draw_objects_overlay(doc, zoom, thickness, view_rect=view_rect)

        self._draw_tool_preview(doc, tw, th, thickness, gid_textures=gid_textures)
        self._frame_tex_cache = None

    def _draw_rt_quad(
        self,
        rt: Any,
        world_x: int,
        world_y: int,
        px_w: int,
        px_h: int,
        tint: pr.Color,
        origin: pr.Vector2,
    ) -> None:
        tex = rt.texture
        tw_rt = float(tex.width)
        th_rt = float(tex.height)
        pr.draw_texture_pro(
            tex,
            pr.Rectangle(0.0, th_rt, tw_rt, -th_rt),
            pr.Rectangle(float(world_x), float(world_y), float(px_w), float(px_h)),
            origin,
            0.0,
            tint,
        )

    def _draw_chunk_layer_tiles(
        self,
        arr: list[int],
        world_x: int,
        world_y: int,
        tw: int,
        th: int,
        cs: int,
        tint: pr.Color,
        *,
        gid_textures: dict[int, Any],
        gid_oversized: dict[int, bool],
        origin: pr.Vector2,
        oversized_mode: str = "all",
    ) -> None:
        placeholder: Any = None
        ph_checked = False
        ts = (tw, th)
        draw_tex_pro = pr.draw_texture_pro
        rect_cls = pr.Rectangle
        oversized_only = oversized_mode == "oversized_only"
        normal_only = oversized_mode == "normal_only"

        for idx, gid in enumerate(arr):
            if gid == 0:
                continue
            is_over = gid_oversized.get(gid, False)
            if oversized_only and not is_over:
                continue
            if normal_only and is_over:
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
                    rect_cls(
                        float(world_x + dx),
                        float(world_y + dy),
                        float(dw),
                        float(dh),
                    ),
                    origin,
                    0.0,
                    tint,
                )
                continue
            if oversized_only:
                continue
            if not ph_checked:
                placeholder = self.chunk_cache.get_placeholder_texture()
                ph_checked = True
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
                        float(world_x + col * tw),
                        float(world_y + row * th),
                        float(tw),
                        float(th),
                    ),
                    origin,
                    0.0,
                    tint,
                )

    def _draw_ysort_layer(
        self,
        layer_id: str,
        visible_pairs: list[tuple[str, ChunkModel]],
        tw: int,
        th: int,
        cs: int,
        px_w: int,
        px_h: int,
        tint: pr.Color,
        *,
        gid_textures: dict[int, Any],
        origin: pr.Vector2,
    ) -> None:
        ts = (tw, th)
        # Collect visible tiles and sort by bottom-row Y (matching TileMapNode).
        items: list[tuple[int, int, int, int, int, int, int]] = []
        for _ck, chunk in visible_pairs:
            arr = chunk.layers.get(layer_id)
            if not arr:
                continue
            world_x = chunk.chunk_x * px_w
            world_y = chunk.chunk_y * px_h
            for idx, gid in enumerate(arr):
                if gid == 0:
                    continue
                col = idx % cs
                row = idx // cs
                sort_y = world_y + row * th
                items.append((
                    sort_y,
                    world_x + col * tw,
                    world_x,
                    world_y,
                    col,
                    row,
                    gid,
                ))

        if not items:
            return
        items.sort(key=lambda t: (t[0], t[1]))

        placeholder: Any = None
        ph_checked = False
        draw_tex_pro = pr.draw_texture_pro
        rect_cls = pr.Rectangle

        for _sort_y, _sx_key, world_x, world_y, col, row, gid in items:
            tex = gid_textures.get(gid)
            if tex is not None:
                sx, sy, sw, sh = tex.source_rect
                dx, dy, dw, dh = tile_dest_rect(col, row, ts, sw, sh)
                draw_tex_pro(
                    tex.raw_texture,  # pyrefly: ignore [bad-argument-type]
                    rect_cls(float(sx), float(sy), float(sw), float(sh)),
                    rect_cls(
                        float(world_x + dx),
                        float(world_y + dy),
                        float(dw),
                        float(dh),
                    ),
                    origin,
                    0.0,
                    tint,
                )
                continue
            if not ph_checked:
                placeholder = self.chunk_cache.get_placeholder_texture()
                ph_checked = True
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
                        float(world_x + col * tw),
                        float(world_y + row * th),
                        float(tw),
                        float(th),
                    ),
                    origin,
                    0.0,
                    tint,
                )

    def _draw_layers_per_layer_mode(
        self,
        doc: MapDocument,
        visible_pairs: list[tuple[str, ChunkModel]],
        tw: int,
        th: int,
        cs: int,
        px_w: int,
        px_h: int,
        *,
        gid_textures: dict[int, Any],
        gid_oversized: dict[int, bool],
        has_oversized: bool,
        origin: pr.Vector2,
    ) -> None:
        ordered = sorted(
            doc.layers.keys(),
            key=lambda lid: (int(doc.layers[lid].z_offset), *layer_sort_key(lid)),
        )
        cache = self.chunk_cache
        fallback_mode = "normal_only" if has_oversized else "all"
        for layer_id in ordered:
            meta = doc.layers[layer_id]
            if not meta.visible:
                continue
            alpha = round(max(0.0, min(1.0, meta.opacity)) * 255.0)
            if alpha <= 0:
                continue
            tint = pr.Color(255, 255, 255, alpha)
            if meta.y_sort_enabled:
                self._draw_ysort_layer(
                    layer_id,
                    visible_pairs,
                    tw,
                    th,
                    cs,
                    px_w,
                    px_h,
                    tint,
                    gid_textures=gid_textures,
                    origin=origin,
                )
                continue
            oversized_chunks: list[tuple[int, int, list[int]]] = []
            for ck, chunk in visible_pairs:
                arr = chunk.layers.get(layer_id)
                if not arr:
                    continue
                world_x = chunk.chunk_x * px_w
                world_y = chunk.chunk_y * px_h
                rt = cache.get_rt((ck, layer_id))
                if rt is not None:
                    self._draw_rt_quad(rt, world_x, world_y, px_w, px_h, tint, origin)
                else:
                    self._draw_chunk_layer_tiles(
                        arr,
                        world_x,
                        world_y,
                        tw,
                        th,
                        cs,
                        tint,
                        gid_textures=gid_textures,
                        gid_oversized=gid_oversized,
                        origin=origin,
                        oversized_mode=fallback_mode,
                    )
                if has_oversized:
                    oversized_chunks.append((world_x, world_y, arr))
            # Pass 2: draw oversized tiles after all chunk RTs so neighbor RTs
            # never overwrite overhanging tiles extending right or upward.
            for world_x, world_y, arr in oversized_chunks:
                self._draw_chunk_layer_tiles(
                    arr,
                    world_x,
                    world_y,
                    tw,
                    th,
                    cs,
                    tint,
                    gid_textures=gid_textures,
                    gid_oversized=gid_oversized,
                    origin=origin,
                    oversized_mode="oversized_only",
                )

    def _draw_tier(
        self,
        doc: MapDocument,
        tier: TierName,
        tier_layers: tuple[str, ...],
        visible_pairs: list[tuple[str, ChunkModel]],
        tw: int,
        th: int,
        cs: int,
        px_w: int,
        px_h: int,
        *,
        gid_textures: dict[int, Any],
        gid_oversized: dict[int, bool],
        has_oversized: bool,
        origin: pr.Vector2,
        rt_tint: pr.Color,
    ) -> None:
        if not tier_layers:
            return
        cache = self.chunk_cache
        layer_tints: dict[str, pr.Color] = {}
        for lid in tier_layers:
            alpha = round(max(0.0, min(1.0, doc.layers[lid].opacity)) * 255.0)
            if alpha > 0:
                layer_tints[lid] = (
                    rt_tint if tier == "active" else pr.Color(255, 255, 255, alpha)
                )
        fallback_mode = "normal_only" if has_oversized else "all"
        oversized_chunks: list[tuple[int, int, ChunkModel]] = []
        for ck, chunk in visible_pairs:
            if not any(lid in chunk.layers for lid in tier_layers):
                continue
            world_x = chunk.chunk_x * px_w
            world_y = chunk.chunk_y * px_h
            rt = cache.get_rt((ck, tier))
            if rt is not None:
                self._draw_rt_quad(rt, world_x, world_y, px_w, px_h, rt_tint, origin)
            else:
                for lid in tier_layers:
                    arr = chunk.layers.get(lid)
                    tint = layer_tints.get(lid)
                    if arr and tint is not None:
                        self._draw_chunk_layer_tiles(
                            arr,
                            world_x,
                            world_y,
                            tw,
                            th,
                            cs,
                            tint,
                            gid_textures=gid_textures,
                            gid_oversized=gid_oversized,
                            origin=origin,
                            oversized_mode=fallback_mode,
                        )
            if has_oversized:
                oversized_chunks.append((world_x, world_y, chunk))
        # Pass 2: draw oversized tiles after all chunk RTs in this tier so
        # neighbor RTs never overwrite overhanging tiles.
        for world_x, world_y, chunk in oversized_chunks:
            for lid in tier_layers:
                arr = chunk.layers.get(lid)
                tint = layer_tints.get(lid)
                if arr and tint is not None:
                    self._draw_chunk_layer_tiles(
                        arr,
                        world_x,
                        world_y,
                        tw,
                        th,
                        cs,
                        tint,
                        gid_textures=gid_textures,
                        gid_oversized=gid_oversized,
                        origin=origin,
                        oversized_mode="oversized_only",
                    )

    def _draw_ysort_list(
        self,
        doc: MapDocument,
        layer_ids: tuple[str, ...],
        visible_pairs: list[tuple[str, ChunkModel]],
        tw: int,
        th: int,
        cs: int,
        px_w: int,
        px_h: int,
        *,
        gid_textures: dict[int, Any],
        origin: pr.Vector2,
    ) -> None:
        for lid in layer_ids:
            alpha = round(max(0.0, min(1.0, doc.layers[lid].opacity)) * 255.0)
            if alpha > 0:
                self._draw_ysort_layer(
                    lid,
                    visible_pairs,
                    tw,
                    th,
                    cs,
                    px_w,
                    px_h,
                    pr.Color(255, 255, 255, alpha),
                    gid_textures=gid_textures,
                    origin=origin,
                )

    def _draw_layers_three_tier_mode(
        self,
        doc: MapDocument,
        visible_pairs: list[tuple[str, ChunkModel]],
        tw: int,
        th: int,
        cs: int,
        px_w: int,
        px_h: int,
        *,
        gid_textures: dict[int, Any],
        gid_oversized: dict[int, bool],
        has_oversized: bool,
        origin: pr.Vector2,
        white: pr.Color,
    ) -> None:
        plan = self.chunk_cache.tier_plan or compute_layer_order_and_tiers(doc)
        self._draw_ysort_list(
            doc,
            plan.below_ysort_before,
            visible_pairs,
            tw,
            th,
            cs,
            px_w,
            px_h,
            gid_textures=gid_textures,
            origin=origin,
        )
        self._draw_tier(
            doc,
            "below",
            plan.below_layers,
            visible_pairs,
            tw,
            th,
            cs,
            px_w,
            px_h,
            gid_textures=gid_textures,
            gid_oversized=gid_oversized,
            has_oversized=has_oversized,
            origin=origin,
            rt_tint=white,
        )
        self._draw_ysort_list(
            doc,
            plan.below_ysort_after,
            visible_pairs,
            tw,
            th,
            cs,
            px_w,
            px_h,
            gid_textures=gid_textures,
            origin=origin,
        )

        if plan.active_id:
            active_meta = doc.layers[plan.active_id]
            active_alpha = round(max(0.0, min(1.0, active_meta.opacity)) * 255.0)
            if active_meta.visible and active_alpha > 0:
                active_tint = (
                    white
                    if active_alpha == 255
                    else pr.Color(255, 255, 255, active_alpha)
                )
                if plan.active_ysort:
                    self._draw_ysort_layer(
                        plan.active_id,
                        visible_pairs,
                        tw,
                        th,
                        cs,
                        px_w,
                        px_h,
                        active_tint,
                        gid_textures=gid_textures,
                        origin=origin,
                    )
                else:
                    self._draw_tier(
                        doc,
                        "active",
                        plan.active_layers,
                        visible_pairs,
                        tw,
                        th,
                        cs,
                        px_w,
                        px_h,
                        gid_textures=gid_textures,
                        gid_oversized=gid_oversized,
                        has_oversized=has_oversized,
                        origin=origin,
                        rt_tint=active_tint,
                    )

        self._draw_ysort_list(
            doc,
            plan.above_ysort_before,
            visible_pairs,
            tw,
            th,
            cs,
            px_w,
            px_h,
            gid_textures=gid_textures,
            origin=origin,
        )
        self._draw_tier(
            doc,
            "above",
            plan.above_layers,
            visible_pairs,
            tw,
            th,
            cs,
            px_w,
            px_h,
            gid_textures=gid_textures,
            gid_oversized=gid_oversized,
            has_oversized=has_oversized,
            origin=origin,
            rt_tint=white,
        )
        self._draw_ysort_list(
            doc,
            plan.above_ysort_after,
            visible_pairs,
            tw,
            th,
            cs,
            px_w,
            px_h,
            gid_textures=gid_textures,
            origin=origin,
        )

    def _draw_tile(
        self,
        doc: MapDocument,
        gid: int,
        chunk_wx: int,
        chunk_wy: int,
        col: int,
        row: int,
        tw: int,
        th: int,
        tint: pr.Color,
        *,
        gid_textures: dict[int, Any] | None = None,
    ) -> None:
        tex: Any = None
        if gid_textures is not None:
            tex = gid_textures.get(gid)
        else:
            entry = doc.tilesets.get(gid)
            if entry is not None and self.assets is not None:
                tex = self.assets.try_get_asset(entry.asset_id)

        if tex is not None:
            sx, sy, sw, sh = tex.source_rect
            dx, dy, dw, dh = tile_dest_rect(col, row, (tw, th), sw, sh)
            pr.draw_texture_pro(
                tex.raw_texture,  # pyrefly: ignore [bad-argument-type]
                pr.Rectangle(float(sx), float(sy), float(sw), float(sh)),
                pr.Rectangle(
                    float(chunk_wx + dx),
                    float(chunk_wy + dy),
                    float(dw),
                    float(dh),
                ),
                pr.Vector2(0.0, 0.0),
                0.0,
                tint,
            )
            return

        # Single lazily-created placeholder texture so batching is preserved.
        placeholder = self.chunk_cache.get_placeholder_texture()
        if placeholder is not None:
            pr.draw_texture_pro(
                placeholder,
                pr.Rectangle(
                    0.0,
                    0.0,
                    float(placeholder.width),
                    float(placeholder.height),
                ),
                pr.Rectangle(
                    float(chunk_wx + col * tw),
                    float(chunk_wy + row * th),
                    float(tw),
                    float(th),
                ),
                pr.Vector2(0.0, 0.0),
                0.0,
                tint,
            )

    def _draw_collision_overlay(
        self,
        doc: MapDocument,
        visible_chunks: list[Any],
        tw: int,
        th: int,
        cs: int,
        thickness: float,
    ) -> None:
        for chunk in visible_chunks:
            px_w = chunk.chunk_x * cs * tw
            px_h = chunk.chunk_y * cs * th
            baked_layers: set[str] = set()

            # Prefer merged baked physics outlines (skip inner per-tile boxes)
            for layer_id, baked_chunk in chunk.baked_physics.items():
                meta = doc.layers.get(layer_id)
                if meta is not None and (not meta.visible or not meta.physics_enabled):
                    baked_layers.add(layer_id)
                    continue
                bodies = baked_chunk.get("bodies", [])
                if not bodies:
                    continue
                baked_layers.add(layer_id)
                for body in bodies:
                    shape = body.get("shape")
                    wpos = body.get("world_pos", (0.0, 0.0))
                    if isinstance(shape, dict):
                        self._draw_shape(
                            shape,
                            float(wpos[0]),
                            float(wpos[1]),
                            is_one_way=bool(body.get("is_one_way", False)),
                            thickness=thickness * 1.3,
                            baked=True,
                        )

            # Fallback to per-tile physics outlines only for unbaked layers
            for layer_id, arr in chunk.layers.items():
                if layer_id in baked_layers:
                    continue
                meta = doc.layers.get(layer_id)
                if meta is not None and (not meta.visible or not meta.physics_enabled):
                    continue
                for idx, gid in enumerate(arr):
                    if gid == 0:
                        continue
                    entry = doc.tilesets.get(gid)
                    if entry is None or entry.physics is None:
                        continue
                    col = idx % cs
                    row = idx // cs
                    wx = float(px_w + col * tw)
                    wy = float(px_h + row * th)
                    self._draw_shape(
                        entry.physics.shape,
                        wx,
                        wy,
                        is_one_way=entry.physics.is_one_way,
                        thickness=thickness,
                        baked=False,
                    )

    @staticmethod
    def _draw_shape(
        shape: dict[str, Any],
        wx: float,
        wy: float,
        *,
        is_one_way: bool,
        thickness: float,
        baked: bool,
    ) -> None:
        line_col = pr.Color(
            *(_ONEWAY_COL if is_one_way else (_BAKED_COL if baked else _SOLID_COL))
        )
        fill_col = pr.Color(
            *(_ONEWAY_FILL if is_one_way else (_BAKED_FILL if baked else _SOLID_FILL))
        )
        kind = shape.get("kind")
        if kind == "box":
            ox, oy = shape.get("offset", (0.0, 0.0))
            sw, sh = shape.get("size", (16.0, 16.0))
            rect = pr.Rectangle(wx + float(ox), wy + float(oy), float(sw), float(sh))
            pr.draw_rectangle_rec(rect, fill_col)
            pr.draw_rectangle_lines_ex(rect, thickness, line_col)
        elif kind == "circle":
            ox, oy = shape.get("offset", (8.0, 8.0))
            rad = float(shape.get("radius", 4.0))
            cx, cy = wx + float(ox), wy + float(oy)
            pr.draw_circle(round(cx), round(cy), rad, fill_col)
            pr.draw_circle_lines(round(cx), round(cy), rad, line_col)
        elif kind == "polygon":
            verts = shape.get("vertices", [])
            if len(verts) >= 3:
                for i in range(len(verts)):
                    a = verts[i]
                    b = verts[(i + 1) % len(verts)]
                    pr.draw_line_ex(
                        pr.Vector2(wx + float(a[0]), wy + float(a[1])),
                        pr.Vector2(wx + float(b[0]), wy + float(b[1])),
                        thickness,
                        line_col,
                    )

    def _draw_objects_overlay(
        self,
        doc: MapDocument,
        zoom: float,
        thickness: float,
        *,
        view_rect: tuple[float, float, float, float] | None = None,
    ) -> None:
        radius = max(3.0, 5.5 / zoom)
        font_size = max(8, round(11 / max(0.5, zoom)))
        left = top = right = bottom = 0.0
        offscreen_left_margin = offscreen_right_margin = margin_y = 0.0
        if view_rect is not None:
            left, top, right, bottom = view_rect
            # Generous margins so right-extending labels (offscreen left) and
            # circles (offscreen right) never pop at viewport edges.
            offscreen_left_margin = max(160.0, radius * 4.0 + font_size * 12.0)
            offscreen_right_margin = max(48.0, radius * 4.0)
            margin_y = max(48.0, radius * 4.0 + font_size * 2.0)
        selected_set = set(doc.selected_object_indices)
        sel_col = pr.Color(*_OBJ_SEL_COL)
        sel_fill = pr.Color(sel_col.r, sel_col.g, sel_col.b, 140)
        obj_col = pr.Color(*_OBJ_COL)
        obj_fill = pr.Color(obj_col.r, obj_col.g, obj_col.b, 140)
        for idx, obj in enumerate(doc.objects):
            x, y = float(obj.world_x), float(obj.world_y)
            if view_rect is not None and (
                x < left - offscreen_left_margin
                or x > right + offscreen_right_margin
                or y < top - margin_y
                or y > bottom + margin_y
            ):
                continue
            is_sel = idx in selected_set
            col = sel_col if is_sel else obj_col
            fill = sel_fill if is_sel else obj_fill
            pr.draw_circle(round(x), round(y), radius * 0.65, fill)
            pr.draw_circle_lines(round(x), round(y), radius, col)
            if is_sel:
                pr.draw_circle_lines(round(x), round(y), radius + thickness * 2.0, col)
            pr.draw_text(
                obj.type,
                round(x + radius + 3.0),
                round(y - font_size * 0.5),
                font_size,
                col,
            )

    def _draw_texture_ghost(
        self,
        tex: Any,
        gx: int,
        gy: int,
        tw: int,
        th: int,
        tint: pr.Color,
    ) -> None:
        if tex is not None:
            sx, sy, sw, sh = tex.source_rect
            dx, dy, dw, dh = tile_dest_rect(gx, gy, (tw, th), sw, sh)
            pr.draw_texture_pro(
                tex.raw_texture,  # pyrefly: ignore [bad-argument-type]
                pr.Rectangle(float(sx), float(sy), float(sw), float(sh)),
                pr.Rectangle(float(dx), float(dy), float(dw), float(dh)),
                pr.Vector2(0.0, 0.0),
                0.0,
                tint,
            )
            return
        placeholder = self.chunk_cache.get_placeholder_texture()
        if placeholder is not None:
            pr.draw_texture_pro(
                placeholder,
                pr.Rectangle(
                    0.0,
                    0.0,
                    float(placeholder.width),
                    float(placeholder.height),
                ),
                pr.Rectangle(float(gx * tw), float(gy * th), float(tw), float(th)),
                pr.Vector2(0.0, 0.0),
                0.0,
                tint,
            )

    def _draw_tool_preview(
        self,
        doc: MapDocument,
        tw: int,
        th: int,
        thickness: float,
        *,
        gid_textures: dict[int, Any] | None = None,
    ) -> None:
        if doc.selected_tiles_rect is not None:
            sx, sy, sw, sh = doc.selected_tiles_rect
            rect = pr.Rectangle(
                float(sx * tw), float(sy * th), float(sw * tw), float(sh * th)
            )
            pr.draw_rectangle_rec(rect, pr.Color(*_MARQUEE_FILL))
            pr.draw_rectangle_lines_ex(rect, thickness * 1.4, pr.Color(*_MARQUEE_COL))

        pending_tex: Any = None
        if doc.pending_asset_id and self.assets is not None:
            pending_tex = self.assets.try_get_asset(doc.pending_asset_id)

        ghost_tint = pr.Color(255, 255, 255, 140)
        if doc.pending_asset_id and self._pending_stroke_cells:
            for pgx, pgy in self._pending_stroke_cells:
                self._draw_texture_ghost(pending_tex, pgx, pgy, tw, th, ghost_tint)

        cell = self.hovered_cell
        if cell is None or self.imgui_wants_mouse:
            return
        tool = self.active_tool
        if tool == "rect" and self._rect_start is not None:
            x0 = min(self._rect_start[0], cell[0])
            y0 = min(self._rect_start[1], cell[1])
            w = abs(cell[0] - self._rect_start[0]) + 1
            h = abs(cell[1] - self._rect_start[1]) + 1
            if doc.pending_asset_id and w * h <= 256:
                for pgx, pgy in rect_cells(x0, y0, x0 + w - 1, y0 + h - 1):
                    self._draw_texture_ghost(pending_tex, pgx, pgy, tw, th, ghost_tint)
            pr.draw_rectangle_lines_ex(
                pr.Rectangle(
                    float(x0 * tw), float(y0 * th), float(w * tw), float(h * th)
                ),
                thickness * 1.5,
                pr.Color(245, 158, 11, 255)
                if doc.pending_asset_id
                else pr.Color(56, 189, 248, 255),
            )
        elif tool == "select_tiles" and self._marquee_start is not None:
            x0 = min(self._marquee_start[0], cell[0])
            y0 = min(self._marquee_start[1], cell[1])
            w = abs(cell[0] - self._marquee_start[0]) + 1
            h = abs(cell[1] - self._marquee_start[1]) + 1
            rect = pr.Rectangle(
                float(x0 * tw), float(y0 * th), float(w * tw), float(h * th)
            )
            pr.draw_rectangle_rec(rect, pr.Color(*_MARQUEE_FILL))
            pr.draw_rectangle_lines_ex(rect, thickness * 1.4, pr.Color(*_MARQUEE_COL))
        elif tool in ("paint", "erase", "fill", "rect", "eyedropper"):
            gx, gy = cell
            if tool in ("paint", "fill", "rect") and doc.pending_asset_id:
                self._draw_texture_ghost(pending_tex, gx, gy, tw, th, ghost_tint)
            elif tool == "paint" and doc.active_gid > 0:
                self._draw_tile(
                    doc,
                    doc.active_gid,
                    0,
                    0,
                    gx,
                    gy,
                    tw,
                    th,
                    ghost_tint,
                    gid_textures=gid_textures,
                )
            if tool == "erase":
                outline = pr.Color(239, 68, 68, 220)
            elif doc.pending_asset_id and tool in ("paint", "fill", "rect"):
                outline = pr.Color(245, 158, 11, 220)
            else:
                outline = pr.Color(56, 189, 248, 220)
            pr.draw_rectangle_lines_ex(
                pr.Rectangle(float(gx * tw), float(gy * th), float(tw), float(th)),
                thickness * 1.2,
                outline,
            )
