"""Interactive world-space viewport for MapDocument scene editing."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import pyray as pr

import plyunit
from scripts.core import events, limits
from scripts.core.models.map_document import MapDocument
from scripts.core.models.scene_components import Label, Sprite, Transform2D
from scripts.core.node_ref import NodeRef
from scripts.editor_nodes.gizmos.base import Gizmo
from scripts.editor_nodes.gizmos.resize import ResizeGizmo
from scripts.editor_nodes.gizmos.translate import TranslateGizmo
from scripts.editor_nodes.grid import EditorGrid

if TYPE_CHECKING:
    from scripts.core.engine_port import EditorNodePort
    from scripts.editor_nodes.editor_camera import CameraCanvas2D
    from scripts.editor_nodes.viewport_provider import ViewportProvider
    from scripts.services.asset_service import AssetService
    from scripts.services.editor_state_service import EditorStateService
    from scripts.services.history_service import HistoryService
    from scripts.services.project_service import ProjectService
    from scripts.services.scene_gateway import SceneGateway
    from scripts.services.selection_service import SelectionService

__all__ = ("MapCanvas",)

logger = logging.getLogger(__name__)


def _node_layer(node: EditorNodePort) -> int:
    sprite = node.get_component(Sprite)
    return sprite.layer if sprite is not None else 0


def _node_world_bounds(
    node: EditorNodePort,
) -> tuple[float, float, float, float] | None:
    transform = node.get_component(Transform2D)
    if transform is None:
        return None
    sprite = node.get_component(Sprite)
    if sprite is not None:
        w = max(8.0, float(sprite.width) * abs(float(transform.scale_x)))
        h = max(8.0, float(sprite.height) * abs(float(transform.scale_y)))
        return (float(transform.x), float(transform.y), w, h)
    label = node.get_component(Label)
    if label is not None:
        font_size = max(6, label.font_size)
        w = max(24.0, float(pr.measure_text(label.text or node.name, font_size)))
        h = float(font_size) + 4.0
        return (float(transform.x), float(transform.y), w, h)
    size = 16.0
    return (
        float(transform.x) - size * 0.5,
        float(transform.y) - size * 0.5,
        size,
        size,
    )


class MapCanvas(plyunit.ServiceUnit):
    """Interactive scene viewport rendering grid, sprites, labels, and gizmos."""

    def __init__(
        self,
        *,
        grid: EditorGrid | None = None,
        translate_gizmo: TranslateGizmo | None = None,
        resize_gizmo: ResizeGizmo | None = None,
    ) -> None:
        super().__init__("MapCanvas", tags={"service", "map_canvas", "canvas"})
        self.imgui_wants_mouse: bool = False
        self.imgui_wants_keyboard: bool = False

        self.grid: EditorGrid = grid if grid is not None else EditorGrid()
        self.translate_gizmo: TranslateGizmo = (
            translate_gizmo if translate_gizmo is not None else TranslateGizmo()
        )
        self.resize_gizmo: ResizeGizmo = (
            resize_gizmo if resize_gizmo is not None else ResizeGizmo()
        )

        self._panning: bool = False
        self._event_active: bool = False

        self.project: ProjectService | None = None
        self.gateway: SceneGateway | None = None
        self.selection: SelectionService | None = None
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
        gateway: SceneGateway,
        selection: SelectionService,
        history: HistoryService,
        camera: CameraCanvas2D,
        bus: plyunit.EventBus,
        assets: AssetService,
        input_svc: plyunit.Input,
        mouse: plyunit.Mouse,
        viewport: ViewportProvider,
        editor_state: EditorStateService | None = None,
    ) -> None:
        self.project = project
        self.gateway = gateway
        self.selection = selection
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

    def active_gizmo(self) -> Gizmo:
        doc = self.document
        if doc is not None and doc.active_gizmo == "resize":
            return self.resize_gizmo
        return self.translate_gizmo

    def sync_from_document(self, doc: MapDocument) -> None:
        self.grid.visible = doc.grid_visible
        self.grid.cell_size = max(1, doc.grid_cell_size)

    def set_active(self) -> None:
        if self._event_active or self.bus is None:
            return
        self._event_active = True
        self.bus.subscribe(events.SCENE_FIT_REQUESTED, self.fit_scene)
        self.bus.subscribe(events.SCENE_ZOOM_ACTUAL_REQUESTED, self.zoom_actual)

    def disable(self) -> None:
        if not self._event_active:
            return
        self._event_active = False
        self.translate_gizmo.cancel()
        self.resize_gizmo.cancel()
        if self.bus is not None:
            self.bus.unsubscribe(events.SCENE_FIT_REQUESTED, self.fit_scene)
            self.bus.unsubscribe(events.SCENE_ZOOM_ACTUAL_REQUESTED, self.zoom_actual)

    def reset(self) -> None:
        self._panning = False
        self.translate_gizmo.cancel()
        self.resize_gizmo.cancel()

    def fit_scene(self) -> None:
        if self.camera is None or self._viewport is None:
            return
        vp = self._viewport.viewport
        if self.gateway is None:
            self.camera.fit_to_rect(
                (-200.0, -150.0, 400.0, 300.0), (vp.width, vp.height)
            )
            return

        min_x: float | None = None
        min_y: float | None = None
        max_x: float | None = None
        max_y: float | None = None
        for node in self.gateway.iter_all():
            bounds = _node_world_bounds(node)
            if bounds is None:
                continue
            bx, by, bw, bh = bounds
            min_x = bx if min_x is None else min(min_x, bx)
            min_y = by if min_y is None else min(min_y, by)
            max_x = bx + bw if max_x is None else max(max_x, bx + bw)
            max_y = by + bh if max_y is None else max(max_y, by + bh)

        if min_x is None or min_y is None or max_x is None or max_y is None:
            self.camera.center_on(0.0, 0.0)
            self.camera.set_zoom(1.0)
            return
        self.camera.fit_to_rect(
            (min_x, min_y, max(64.0, max_x - min_x), max(64.0, max_y - min_y)),
            (vp.width, vp.height),
        )

    def zoom_actual(self) -> None:
        if self.camera is not None:
            self.camera.zoom_to_actual_size()

    def update(self, dt: float) -> None:
        doc = self.document
        if doc is None:
            return
        self.sync_from_document(doc)
        self._handle_zoom()
        self._handle_pan()

        gizmo = self.active_gizmo()
        other_gizmo = (
            self.translate_gizmo if gizmo is self.resize_gizmo else self.resize_gizmo
        )
        if other_gizmo.is_dragging:
            other_gizmo.cancel()
        gizmo.update(dt)

        space_down = self.input.is_down("space") if self.input is not None else False
        if self._panning or space_down or self.mouse is None or self.camera is None:
            if gizmo.is_dragging:
                gizmo.cancel()
            return

        world_pos = self.camera.screen_to_world(*self.mouse.position)
        pressed = self.mouse.is_pressed("left") and not self.imgui_wants_mouse
        down = self.mouse.is_down("left")
        released = self.mouse.is_released("left")

        if (
            self.selection is not None
            and self.history is not None
            and self.gateway is not None
        ):
            primary = self.selection.primary()
            if primary is not None:
                editor_node = self.gateway.find_editor(primary.uid)
                if editor_node is not None:
                    snap_fn = (
                        self.grid.snap
                        if (
                            self.editor_state is not None
                            and self.editor_state.snap_enabled
                        )
                        else None
                    )
                    consumed = gizmo.handle_pointer(
                        world_pos,
                        pressed=pressed,
                        down=down,
                        released=released,
                        node=editor_node,
                        history=self.history,
                        snap_fn=snap_fn,
                    )
                    if consumed:
                        return

        if pressed and self.gateway is not None and self.selection is not None:
            self._handle_pick(world_pos)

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

    def _handle_pick(self, world_pos: tuple[float, float]) -> None:
        assert self.gateway is not None and self.selection is not None
        wx, wy = world_pos
        nodes = list(self.gateway.iter_all())
        nodes.sort(key=_node_layer)
        for node in reversed(nodes):
            transform = node.get_component(Transform2D)
            if transform is not None and not transform.visible:
                continue
            bounds = _node_world_bounds(node)
            if bounds is None:
                continue
            bx, by, bw, bh = bounds
            if bx <= wx <= bx + bw and by <= wy <= by + bh:
                self.selection.set([NodeRef(node.uid)])
                return
        self.selection.clear()

    def render_submit(self, renderer: plyunit.Renderer) -> None:
        if self.document is None:
            return
        renderer.render_custom(
            draw_func=self._draw_scene,
            pass_name="world",
            z=100,
            layer=100,
            screen_space=False,
        )

    def _draw_scene(self, canvas: plyunit.Canvas2D) -> None:
        _ = canvas
        if self.camera is None or self.gateway is None:
            return
        pr.rl_set_texture(0)
        view_size = (
            (self._viewport.viewport.width, self._viewport.viewport.height)
            if self._viewport is not None
            else (640.0, 400.0)
        )
        self.grid.draw(self.camera, view_size)

        zoom = max(0.001, self.camera.effective_zoom())
        thickness = max(0.1, 1.5 / zoom)
        primary = self.selection.primary() if self.selection is not None else None
        selected_uid = primary.uid if primary is not None else None

        nodes = list(self.gateway.iter_all())
        nodes.sort(key=_node_layer)
        for node in nodes:
            transform = node.get_component(Transform2D)
            if transform is None or not transform.visible:
                continue
            self._draw_node(node, transform, thickness)

        if selected_uid is not None:
            selected_node = self.gateway.find_editor(selected_uid)
            if selected_node is not None:
                bounds = _node_world_bounds(selected_node)
                if bounds is not None:
                    bx, by, bw, bh = bounds
                    pr.draw_rectangle_lines_ex(
                        pr.Rectangle(bx, by, bw, bh),
                        thickness * 1.6,
                        pr.Color(90, 175, 255, 255),
                    )
                self.active_gizmo().draw(selected_node, zoom)

    def _draw_node(
        self, node: EditorNodePort, transform: Transform2D, thickness: float
    ) -> None:
        x, y = float(transform.x), float(transform.y)
        sprite = node.get_component(Sprite)
        if sprite is not None:
            w = max(1.0, float(sprite.width) * abs(float(transform.scale_x)))
            h = max(1.0, float(sprite.height) * abs(float(transform.scale_y)))
            tint = pr.Color(*sprite.tint)
            drew_texture = False
            if sprite.asset_id and self.assets is not None:
                try:
                    tex = self.assets.get_asset(sprite.asset_id)
                    sx, sy, sw, sh = tex.source_rect
                    src_w = -float(sw) if sprite.flip_x else float(sw)
                    src_h = -float(sh) if sprite.flip_y else float(sh)
                    pr.draw_texture_pro(
                        tex.raw_texture,  # pyrefly: ignore [bad-argument-type]
                        pr.Rectangle(float(sx), float(sy), src_w, src_h),
                        pr.Rectangle(x, y, w, h),
                        pr.Vector2(0.0, 0.0),
                        float(transform.rotation),
                        tint,
                    )
                    drew_texture = True
                except KeyError:
                    drew_texture = False
            if not drew_texture:
                pr.draw_rectangle(
                    round(x),
                    round(y),
                    max(1, round(w)),
                    max(1, round(h)),
                    pr.Color(75, 110, 165, 165),
                )
                pr.draw_rectangle_lines_ex(
                    pr.Rectangle(x, y, w, h),
                    thickness,
                    tint,
                )
                pr.draw_text(
                    node.name,
                    round(x + 3),
                    round(y + 3),
                    10,
                    pr.Color(240, 240, 245, 255),
                )

        label = node.get_component(Label)
        if label is not None:
            pr.draw_text(
                label.text or node.name,
                round(x),
                round(y),
                max(6, label.font_size),
                pr.Color(*label.color),
            )

        if sprite is not None or label is not None:
            return

        # Plain empty node marker
        r = 5.0
        pr.draw_line_ex(
            pr.Vector2(x - r, y),
            pr.Vector2(x + r, y),
            thickness,
            pr.Color(220, 220, 230, 200),
        )
        pr.draw_line_ex(
            pr.Vector2(x, y - r),
            pr.Vector2(x, y + r),
            thickness,
            pr.Color(220, 220, 230, 200),
        )
