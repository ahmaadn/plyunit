"""Interactive viewport service for previewing and inspecting animations."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Final

import pyray as pr

import plyunit
from scripts.core import events, limits
from scripts.core.models.animation_document import (
    AnimationClipEntry,
    AnimationDocument,
    AnimationFrameEntry,
    clip_total_duration,
    effective_source_rect,
    frame_at_time,
)

if TYPE_CHECKING:
    from plyunit import Texture2D
    from plyunit.core.types import ColorType, RectType
    from scripts.editor_nodes.editor_camera import CameraCanvas2D
    from scripts.editor_nodes.viewport_provider import ViewportProvider
    from scripts.services.asset_service import AssetService
    from scripts.services.project_service import ProjectService

__all__ = (
    "CROSSHAIR_SCREEN_HALF_LEN",
    "CROSSHAIR_SCREEN_THICKNESS",
    "MIN_OVERLAY_ZOOM",
    "AnimationCanvas",
    "origin_overlay_metrics",
)

logger = logging.getLogger(__name__)

CHECKER_CELL_SIZE: Final[float] = 16.0
DEFAULT_CANVAS_EXTENT: Final[float] = 128.0
CROSSHAIR_SCREEN_HALF_LEN: Final[float] = 10.0
CROSSHAIR_SCREEN_THICKNESS: Final[float] = 1.25
MIN_OVERLAY_ZOOM: Final[float] = 0.01


def origin_overlay_metrics(effective_zoom: float) -> tuple[float, float]:
    """Return ``(arm_world_len, line_world_thickness)`` for overlays."""
    zoom = max(MIN_OVERLAY_ZOOM, effective_zoom)
    return (
        CROSSHAIR_SCREEN_HALF_LEN / zoom,
        CROSSHAIR_SCREEN_THICKNESS / zoom,
    )


def _color(rgba: ColorType) -> pr.Color:
    return pr.Color(rgba[0], rgba[1], rgba[2], rgba[3])


class AnimationCanvas(plyunit.ServiceUnit):
    """Interactive world-space viewport for :class:`AnimationDocument`."""

    def __init__(self) -> None:
        super().__init__(
            "AnimationCanvas", tags={"service", "animation_canvas", "canvas"}
        )
        self.imgui_wants_mouse: bool = False
        self.imgui_wants_keyboard: bool = False
        self._panning: bool = False
        self._event_active: bool = False
        self._pending_fit: bool = False

        self.ctx: ProjectService | None = None
        self.camera: CameraCanvas2D | None = None
        self.bus: plyunit.EventBus | None = None
        self.assets: AssetService | None = None
        self.input: plyunit.Input | None = None
        self.mouse: plyunit.Mouse | None = None
        self._viewport: ViewportProvider | None = None

    def bind(
        self,
        *,
        project: ProjectService,
        camera: CameraCanvas2D,
        bus: plyunit.EventBus,
        assets: AssetService,
        input_svc: plyunit.Input,
        mouse: plyunit.Mouse,
        viewport: ViewportProvider,
    ) -> None:
        """Explicitly inject required editor dependencies."""
        self.ctx = project
        self.camera = camera
        self.bus = bus
        self.assets = assets
        self.input = input_svc
        self.mouse = mouse
        self._viewport = viewport

    def _get_bus(self) -> plyunit.EventBus:
        if self.bus is not None:
            return self.bus
        bus: plyunit.EventBus = self.one("@EventBus")  # type: ignore[assignment]
        return bus

    @property
    def document(self) -> AnimationDocument | None:
        if self.ctx is None:
            return None
        doc = self.ctx.workspace.active
        return doc if isinstance(doc, AnimationDocument) else None

    def set_active(self) -> None:
        if self._event_active:
            return
        self._event_active = True
        bus = self._get_bus()
        bus.subscribe(events.ANIMATION_FIT_REQUESTED, self.fit_animation)
        bus.subscribe(events.ANIMATION_ZOOM_ACTUAL_REQUESTED, self.zoom_actual)
        bus.subscribe(events.ANIMATION_PLAY_TOGGLE, self.toggle_play)
        bus.subscribe(events.ANIMATION_STOP, self.stop_playback)
        bus.subscribe(events.ANIMATION_STEP_FRAME, self.step_frame)

    def disable(self) -> None:
        if not self._event_active:
            return
        self._event_active = False
        self._panning = False
        bus = self._get_bus()
        bus.unsubscribe(events.ANIMATION_FIT_REQUESTED, self.fit_animation)
        bus.unsubscribe(events.ANIMATION_ZOOM_ACTUAL_REQUESTED, self.zoom_actual)
        bus.unsubscribe(events.ANIMATION_PLAY_TOGGLE, self.toggle_play)
        bus.unsubscribe(events.ANIMATION_STOP, self.stop_playback)
        bus.unsubscribe(events.ANIMATION_STEP_FRAME, self.step_frame)

    def reset(self) -> None:
        self._panning = False
        self._pending_fit = False

    def toggle_play(self) -> None:
        doc = self.document
        if doc is None:
            return
        clip = doc.active_clip
        if clip is None or not clip.frames:
            doc.is_playing = False
            return
        if not doc.is_playing:
            total = clip_total_duration(clip)
            if not clip.loop and total > 0.0 and doc.playhead_time >= total:
                doc.set_playhead_time(0.0)
        doc.is_playing = not doc.is_playing

    def stop_playback(self) -> None:
        doc = self.document
        if doc is None:
            return
        doc.is_playing = False
        doc.set_playhead_time(0.0)

    def step_frame(self, delta: int) -> None:
        doc = self.document
        if doc is None:
            return
        clip = doc.active_clip
        if clip is None or not clip.frames:
            return
        doc.is_playing = False
        count = len(clip.frames)
        current = (
            doc.selected_frame_index if 0 <= doc.selected_frame_index < count else 0
        )
        next_idx = (
            (current + delta) % count
            if clip.loop
            else max(0, min(count - 1, current + delta))
        )
        doc.select_frame(next_idx, sync_playhead=True)

    def update(self, dt: float) -> None:
        doc = self.document
        if doc is None:
            return
        if (
            self._pending_fit
            and self._viewport is not None
            and self._viewport.show_bottom
            and self._viewport.viewport.height > 0.0
        ):
            self._pending_fit = False
            self.fit_animation()

        self._handle_zoom()
        self._handle_pan()
        self._update_playback(doc, dt)

    def _update_playback(self, doc: AnimationDocument, dt: float) -> None:
        if not doc.is_playing:
            return
        clip = doc.active_clip
        if clip is None or not clip.frames:
            doc.is_playing = False
            return
        if clip.paused:
            return

        total = clip_total_duration(clip)
        if total <= 0.0:
            doc.is_playing = False
            return

        next_time = doc.playhead_time + max(0.0, dt) * max(0.001, clip.speed)
        if clip.loop:
            next_time %= total
        elif next_time >= total:
            next_time = total
            doc.is_playing = False

        doc.playhead_time = next_time
        idx, _ = frame_at_time(clip, next_time)
        if idx >= 0:
            doc.selected_frame_index = idx

    def _handle_zoom(self) -> None:
        if self.imgui_wants_mouse or self.mouse is None or self.camera is None:
            return
        wheel = self.mouse.get_wheel_move()
        if wheel:
            self.camera.zoom_by(wheel * limits.ZOOM_STEP)

    def _handle_pan(self) -> None:
        if self.mouse is None or self.camera is None:
            return
        middle = self.mouse.is_down("middle")
        alt = pr.is_key_down(pr.KeyboardKey.KEY_LEFT_ALT) or pr.is_key_down(
            pr.KeyboardKey.KEY_RIGHT_ALT
        )
        left = self.mouse.is_down("left")

        if self._panning:
            if not (middle or (alt and left)):
                self._panning = False
                return
            mx, my = self.mouse.movement
            zoom = self.camera.effective_zoom()
            if zoom > 0.0:
                self.camera.pan_by(-mx / zoom, -my / zoom)
            return

        if (middle or (alt and left)) and not self.imgui_wants_mouse:
            self._panning = True

    def _resolve_frame_draw_info(
        self, clip: AnimationClipEntry, frame: AnimationFrameEntry
    ) -> tuple[Texture2D | None, RectType, float, float]:
        override_rect = effective_source_rect(clip, frame)
        if self.assets is None:
            return (None, (0.0, 0.0, 64.0, 64.0), 64.0, 64.0)
        try:
            tex = self.assets.get_asset(frame.asset_id)
        except KeyError:
            if override_rect is not None:
                _, _, rw, rh = override_rect
                return (
                    None,
                    (0.0, 0.0, float(max(1, rw)), float(max(1, rh))),
                    float(max(16, abs(rw))),
                    float(max(16, abs(rh))),
                )
            return (None, (0.0, 0.0, 64.0, 64.0), 64.0, 64.0)

        if override_rect is not None:
            sx, sy, sw, sh = override_rect
        else:
            sx, sy, sw, sh = tex.source_rect

        w = float(max(1, abs(sw)))
        h = float(max(1, abs(sh)))
        return (tex, (float(sx), float(sy), float(sw), float(sh)), w, h)

    def _active_bounds_size(self, doc: AnimationDocument) -> tuple[float, float]:
        clip = doc.active_clip
        if clip is None or not clip.frames:
            return (64.0, 64.0)
        frame = doc.selected_frame or clip.frames[0]
        _, _, w, h = self._resolve_frame_draw_info(clip, frame)
        return (max(16.0, w), max(16.0, h))

    def _center_origin_in_viewport(self) -> None:
        if self.camera is None or self._viewport is None:
            return
        vp = self._viewport.viewport
        if vp.width <= 0.0 or vp.height <= 0.0:
            self.camera.center_on(0.0, 0.0)
            return

        win_w = float(max(1, pr.get_screen_width()))
        win_h = float(max(1, pr.get_screen_height()))
        vp_cx = vp.x + vp.width * 0.5
        vp_cy = vp.y + vp.height * 0.5
        win_cx = win_w * 0.5
        win_cy = win_h * 0.5

        eff_zoom = self.camera.effective_zoom()
        if eff_zoom <= 0.0:
            self.camera.center_on(0.0, 0.0)
            return

        self.camera.center_on(
            (win_cx - vp_cx) / eff_zoom,
            (win_cy - vp_cy) / eff_zoom,
        )

    def fit_animation(self) -> None:
        doc = self.document
        if doc is None or self._viewport is None or self.camera is None:
            return
        if not self._viewport.show_bottom:
            self._pending_fit = True
        w, h = self._active_bounds_size(doc)
        vp = self._viewport.viewport
        if vp.width <= 0.0 or vp.height <= 0.0:
            self._pending_fit = True
            return
        self.camera.fit_to_rect(
            (-w * 0.5, -h * 0.5, w, h),
            (vp.width, vp.height),
            padding=0.78,
        )
        self._center_origin_in_viewport()

    def zoom_actual(self) -> None:
        if self.camera is None:
            return
        self.camera.zoom_to_actual_size()
        self._center_origin_in_viewport()

    def render_submit(self, renderer: plyunit.Renderer) -> None:
        doc = self.document
        if doc is None:
            return
        if doc.show_checkerboard:
            renderer.render_custom(
                draw_func=self._draw_checkerboard,
                pass_name="world",
                z=-100,
                layer=50,
                screen_space=False,
            )

        clip = doc.active_clip
        if clip is not None and clip.frames:
            active_idx = (
                doc.selected_frame_index
                if 0 <= doc.selected_frame_index < len(clip.frames)
                else 0
            )
            if doc.onion_skin and len(clip.frames) > 1:
                self._submit_onion_skins(renderer, doc, clip, active_idx)

            active_frame = clip.frames[active_idx]
            tex, src, w, h = self._resolve_frame_draw_info(clip, active_frame)
            if tex is not None:
                renderer.render_sprite(
                    texture=tex,
                    pass_name="world",
                    z=0,
                    layer=100,
                    source=src,
                    dest=(-w * 0.5, -h * 0.5, w, h),
                    tint=(255, 255, 255, 255),
                    screen_space=False,
                )
            else:
                renderer.render_custom(
                    draw_func=self._draw_missing_frame,
                    pass_name="world",
                    z=0,
                    layer=100,
                    screen_space=False,
                )

        if doc.show_origin:
            renderer.render_custom(
                draw_func=self._draw_origin_and_bounds,
                pass_name="world",
                z=9500,
                layer=200,
                screen_space=False,
            )

    def _submit_onion_skins(
        self,
        renderer: plyunit.Renderer,
        doc: AnimationDocument,
        clip: AnimationClipEntry,
        active_idx: int,
    ) -> None:
        assert self.ctx is not None
        ui = self.ctx.global_.ui
        theme_name = self.ctx.global_.theme
        prev_tint = ui.color_u8(theme_name, "canvas_onion_prev")
        next_tint = ui.color_u8(theme_name, "canvas_onion_next")
        count = len(clip.frames)

        for step in range(1, max(0, doc.onion_prev_count) + 1):
            idx = active_idx - step
            if idx < 0:
                if not clip.loop:
                    continue
                idx %= count
            if idx == active_idx:
                continue
            tex, src, w, h = self._resolve_frame_draw_info(clip, clip.frames[idx])
            if tex is not None:
                fade = max(0.35, 1.0 - (step - 1) * 0.3)
                tint = (
                    prev_tint[0],
                    prev_tint[1],
                    prev_tint[2],
                    int(prev_tint[3] * fade),
                )
                renderer.render_sprite(
                    texture=tex,
                    pass_name="world",
                    z=-step,
                    layer=90,
                    source=src,
                    dest=(-w * 0.5, -h * 0.5, w, h),
                    tint=tint,
                    screen_space=False,
                )

        for step in range(1, max(0, doc.onion_next_count) + 1):
            idx = active_idx + step
            if idx >= count:
                if not clip.loop:
                    continue
                idx %= count
            if idx == active_idx:
                continue
            tex, src, w, h = self._resolve_frame_draw_info(clip, clip.frames[idx])
            if tex is not None:
                fade = max(0.35, 1.0 - (step - 1) * 0.3)
                tint = (
                    next_tint[0],
                    next_tint[1],
                    next_tint[2],
                    int(next_tint[3] * fade),
                )
                renderer.render_sprite(
                    texture=tex,
                    pass_name="world",
                    z=-step,
                    layer=95,
                    source=src,
                    dest=(-w * 0.5, -h * 0.5, w, h),
                    tint=tint,
                    screen_space=False,
                )

    def _draw_checkerboard(self, canvas: plyunit.Canvas2D) -> None:
        _ = canvas
        pr.rl_set_texture(0)
        doc = self.document
        if doc is None or self.ctx is None:
            return
        w, h = self._active_bounds_size(doc)
        extent_x = max(DEFAULT_CANVAS_EXTENT, w * 0.5 + CHECKER_CELL_SIZE * 2.0)
        extent_y = max(DEFAULT_CANVAS_EXTENT, h * 0.5 + CHECKER_CELL_SIZE * 2.0)

        cols = int((extent_x * 2.0) // CHECKER_CELL_SIZE) + 1
        rows = int((extent_y * 2.0) // CHECKER_CELL_SIZE) + 1
        start_x = -cols * CHECKER_CELL_SIZE * 0.5
        start_y = -rows * CHECKER_CELL_SIZE * 0.5

        ui = self.ctx.global_.ui
        theme_name = self.ctx.global_.theme
        col_a = _color(ui.color_u8(theme_name, "canvas_checker_a"))
        col_b = _color(ui.color_u8(theme_name, "canvas_checker_b"))

        for row in range(rows):
            y = start_y + row * CHECKER_CELL_SIZE
            for col in range(cols):
                x = start_x + col * CHECKER_CELL_SIZE
                color = col_a if (row + col) % 2 == 0 else col_b
                pr.draw_rectangle_rec(
                    pr.Rectangle(x, y, CHECKER_CELL_SIZE, CHECKER_CELL_SIZE), color
                )

    def _draw_missing_frame(self, canvas: plyunit.Canvas2D) -> None:
        _ = canvas
        pr.rl_set_texture(0)
        doc = self.document
        if doc is None or doc.selected_frame is None or self.ctx is None:
            return
        ui = self.ctx.global_.ui
        theme_name = self.ctx.global_.theme
        fill_col = _color(ui.color_u8(theme_name, "timeline_frame_missing"))
        border_col = _color(ui.color_u8(theme_name, "error"))
        w, h = self._active_bounds_size(doc)
        rect = pr.Rectangle(-w * 0.5, -h * 0.5, w, h)
        pr.draw_rectangle_rec(rect, fill_col)
        pr.draw_rectangle_lines_ex(rect, 1.5, border_col)
        label = f"Missing: {doc.selected_frame.asset_id}"
        pr.draw_text(label, int(-w * 0.5 + 4), -6, 10, border_col)

    def _draw_origin_and_bounds(self, canvas: plyunit.Canvas2D) -> None:
        _ = canvas
        pr.rl_set_texture(0)
        doc = self.document
        if doc is None or self.ctx is None or self.camera is None:
            return
        ui = self.ctx.global_.ui
        theme_name = self.ctx.global_.theme
        origin_col = _color(ui.color_u8(theme_name, "canvas_origin"))
        bounds_col = _color(ui.color_u8(theme_name, "canvas_selection"))

        arm, thickness = origin_overlay_metrics(self.camera.effective_zoom())
        pr.draw_line_ex((-arm, 0.0), (arm, 0.0), thickness, origin_col)
        pr.draw_line_ex((0.0, -arm), (0.0, arm), thickness, origin_col)

        clip = doc.active_clip
        if clip is not None and clip.frames:
            w, h = self._active_bounds_size(doc)
            pr.draw_rectangle_lines_ex(
                pr.Rectangle(-w * 0.5, -h * 0.5, w, h),
                thickness,
                bounds_col,
            )
