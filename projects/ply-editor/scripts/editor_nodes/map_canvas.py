"""Interactive world-space viewport for editing tilemap ``MapDocument`` files."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import plyunit
from scripts.core import events
from scripts.core.models.map_document import ChunkModel, MapDocument
from scripts.editor_nodes import _map_render, _map_tools
from scripts.editor_nodes._canvas_input import handle_pan, handle_zoom
from scripts.editor_nodes.grid import EditorGrid
from scripts.editor_nodes.map_chunk_cache import (
    MapChunkCache,
    visible_chunk_range,
)
from scripts.services.map_io_service import tile_is_oversized, tile_overhang

if TYPE_CHECKING:
    from scripts.editor_nodes.editor_camera import CameraCanvas2D
    from scripts.editor_nodes.viewport_provider import ViewportProvider
    from scripts.services.asset_service import AssetService
    from scripts.services.editor_state_service import EditorStateService
    from scripts.services.history_service import HistoryService
    from scripts.services.project_service import ProjectService

__all__ = ("MapCanvas",)

logger = logging.getLogger(__name__)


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
            max(1, doc.settings.tile_size[0]),
            max(1, doc.settings.tile_size[1]),
        )
        self.grid.chunk_size = max(1, doc.settings.chunk_size)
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
        handle_zoom(self.camera, self.mouse, imgui_wants_mouse=self.imgui_wants_mouse)

    def _handle_pan(self) -> None:
        space = self.input.is_down("space") if self.input is not None else False
        self._panning = handle_pan(
            self.camera,
            self.mouse,
            panning=self._panning,
            imgui_wants_mouse=self.imgui_wants_mouse,
            modifier_down=space,
        )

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
        _map_tools._handle_paint_or_erase(
            self,
            doc,
            erasing_tool=erasing_tool,
            left_pressed=left_pressed,
            left_down=left_down,
            left_released=left_released,
            right_pressed=right_pressed,
            right_down=right_down,
            right_released=right_released,
        )

    def _stamp_cell(
        self, doc: MapDocument, cell: tuple[int, int], *, erase: bool
    ) -> None:
        _map_tools._stamp_cell(self, doc, cell, erase=erase)

    def _commit_brush_cells(
        self,
        doc: MapDocument,
        layer_id: str,
        cells: list[tuple[int, int]],
        *,
        label: str,
    ) -> None:
        _map_tools._commit_brush_cells(self, doc, layer_id, cells, label=label)

    def _commit_stroke(self, doc: MapDocument) -> None:
        _map_tools._commit_stroke(self, doc)

    def _apply_flood_fill(self, doc: MapDocument, cell: tuple[int, int] | None) -> None:
        _map_tools._apply_flood_fill(self, doc, cell)

    def _handle_rect_tool(
        self,
        doc: MapDocument,
        *,
        left_pressed: bool,
        left_released: bool,
    ) -> None:
        _map_tools._handle_rect_tool(
            self, doc, left_pressed=left_pressed, left_released=left_released
        )

    def _apply_eyedropper(self, doc: MapDocument, cell: tuple[int, int] | None) -> None:
        _map_tools._apply_eyedropper(self, doc, cell)

    def _handle_marquee_select(
        self,
        doc: MapDocument,
        *,
        left_pressed: bool,
        left_released: bool,
    ) -> None:
        _map_tools._handle_marquee_select(
            self, doc, left_pressed=left_pressed, left_released=left_released
        )

    def _pick_object(
        self, doc: MapDocument, world_pos: tuple[float, float]
    ) -> int | None:
        return _map_tools._pick_object(self, doc, world_pos)

    def _handle_object_tool(
        self,
        doc: MapDocument,
        *,
        world_pos: tuple[float, float],
        pressed: bool,
        down: bool,
        released: bool,
    ) -> None:
        _map_tools._handle_object_tool(
            self,
            doc,
            world_pos=world_pos,
            pressed=pressed,
            down=down,
            released=released,
        )

    def create_object_at_center(self) -> None:
        _map_tools.create_object_at_center(self)

    def _assets_generation(self) -> int:
        if self.assets is None:
            return 0
        return getattr(self.assets, "generation", 0)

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
        tw = max(1, doc.settings.tile_size[0])
        th = max(1, doc.settings.tile_size[1])
        cs = max(1, doc.settings.chunk_size)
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
        _map_render._draw_map(self, canvas)

    def _draw_collision_overlay(
        self,
        doc: MapDocument,
        visible_chunks: list[ChunkModel],
        tw: int,
        th: int,
        cs: int,
        zoom: float,
    ) -> None:
        _map_render._draw_collision_overlay(self, doc, visible_chunks, tw, th, cs, zoom)

    def _draw_objects_overlay(
        self,
        doc: MapDocument,
        zoom: float,
        inv_zoom: float,
        *,
        view_rect: tuple[float, float, float, float] | None = None,
    ) -> None:
        _map_render._draw_objects_overlay(
            self, doc, zoom, inv_zoom, view_rect=view_rect
        )

    def _draw_tool_preview(
        self, doc: MapDocument, tw: int, th: int, inv_zoom: float
    ) -> None:
        _map_render._draw_tool_preview(self, doc, tw, th, inv_zoom)
