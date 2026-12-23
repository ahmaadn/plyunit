"""Interactive world-space viewport for image and spritesheet documents."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import pyray as pr

import plyunit
from scripts.core import events, limits
from scripts.core.commands.asset_commands import (
    ApplyTexturePropertyCommand,
    SetGridCommand,
)
from scripts.core.commands.region_commands import AddRegionCommand
from scripts.core.models.asset_document import GridParams, ImageDocument
from scripts.core.models.texture_params import TextureParams
from scripts.core.models.ui import StatusType
from scripts.editor_nodes.region_overlay import RegionOverlay

if TYPE_CHECKING:
    from plyunit import Image, Texture2D
    from plyunit.core.types import ColorType, SizeType
    from scripts.editor_nodes.editor_camera import CameraCanvas2D
    from scripts.editor_nodes.viewport_provider import ViewportProvider
    from scripts.services.asset_service import AssetService
    from scripts.services.history_service import HistoryService
    from scripts.services.project_service import ProjectService

__all__ = ("ImageCanvas",)

logger = logging.getLogger(__name__)


def _color(rgba: ColorType) -> pr.Color:
    return pr.Color(rgba[0], rgba[1], rgba[2], rgba[3])


def _truncate_text(text: str, max_width: float, font_size: int) -> str:
    if not text or max_width <= 0.0:
        return ""
    if pr.measure_text(text, font_size) <= max_width:
        return text
    trimmed = text
    while trimmed and pr.measure_text(f"{trimmed}...", font_size) > max_width:
        trimmed = trimmed[:-1]
    return f"{trimmed}..." if trimmed else ""


class ImageCanvas(plyunit.ServiceUnit):
    """Interactive viewport for image and spritesheet assets."""

    def __init__(self, region_overlay: RegionOverlay | None = None) -> None:
        super().__init__("ImageCanvas", tags={"service", "image_canvas", "canvas"})
        self.imgui_wants_mouse: bool = False
        self.imgui_wants_keyboard: bool = False

        self._panning = False
        self._event_active = False

        self._preview_asset_id: str | None = None
        self._preview_source_image: Image | None = None
        self._preview_texture: Texture2D | None = None
        self._preview_prop: TextureParams | None = None

        self.region_overlay: RegionOverlay = (
            region_overlay if region_overlay is not None else RegionOverlay()
        )
        self.project: ProjectService | None = None
        self.history: HistoryService | None = None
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
        history: HistoryService,
        camera: CameraCanvas2D,
        bus: plyunit.EventBus,
        assets: AssetService,
        input_svc: plyunit.Input,
        mouse: plyunit.Mouse,
        viewport: ViewportProvider,
    ) -> None:
        """Explicitly inject required editor dependencies."""
        self.project = project
        self.history = history
        self.camera = camera
        self.bus = bus
        self.assets = assets
        self.input = input_svc
        self.mouse = mouse
        self._viewport = viewport
        self.region_overlay.bind(
            project=project, history=history, camera=camera, mouse=mouse
        )

    def _get_bus(self) -> plyunit.EventBus:
        if self.bus is not None:
            return self.bus
        bus: plyunit.EventBus = self.one("@EventBus")  # type: ignore[assignment]
        return bus

    def set_active(self) -> None:
        if self._event_active:
            return
        self._event_active = True
        logger.info("Image Canvas Event Active")
        bus = self._get_bus()
        bus.subscribe(events.ASSET_GRID_CHANGE_REQUESTED, self.on_grid_change_request)
        bus.subscribe(events.ASSET_FIT_REQUESTED, self.fit_asset)
        bus.subscribe(events.REGION_SELECTED, self.on_region_selected)
        bus.subscribe(
            events.ASSET_TEXTURE_PREVIEW_REQUESTED, self.on_texture_preview_request
        )
        bus.subscribe(events.ASSET_TEXTURE_PREVIEW_CLEARED, self.clear_preview)
        bus.subscribe(
            events.ASSET_TEXTURE_APPLY_REQUESTED, self.on_texture_apply_request
        )

    def disable(self) -> None:
        if not self._event_active:
            return
        self._event_active = False
        self.clear_preview()
        logger.info("Image Canvas Event Disable")
        bus = self._get_bus()
        bus.unsubscribe(events.ASSET_GRID_CHANGE_REQUESTED, self.on_grid_change_request)
        bus.unsubscribe(events.ASSET_FIT_REQUESTED, self.fit_asset)
        bus.unsubscribe(events.REGION_SELECTED, self.on_region_selected)
        bus.unsubscribe(
            events.ASSET_TEXTURE_PREVIEW_REQUESTED, self.on_texture_preview_request
        )
        bus.unsubscribe(events.ASSET_TEXTURE_PREVIEW_CLEARED, self.clear_preview)
        bus.unsubscribe(
            events.ASSET_TEXTURE_APPLY_REQUESTED, self.on_texture_apply_request
        )

    def update(self, dt: float) -> None:
        if self.project is None or self.project.workspace.active is None:
            return
        self._handle_zoom()
        self._handle_pan()

        space_down = self.input.is_down("space") if self.input is not None else False
        overlay = self.region_overlay
        overlay.enabled = not (self.imgui_wants_mouse or self._panning or space_down)
        overlay.update(dt)

        if not overlay.is_interacting:
            self._handle_pick()

    def reset(self) -> None:
        self._panning = False

    @property
    def document(self) -> ImageDocument | None:
        if self.project is None:
            return None
        doc = self.project.workspace.active
        return doc if isinstance(doc, ImageDocument) else None

    def _active_texture(self) -> Texture2D | None:
        doc = self.document
        if doc is None or self.assets is None:
            return None
        if self._preview_texture is not None and self._preview_asset_id == doc.asset_id:
            return self._preview_texture
        return self.assets.try_get_asset(doc.asset_id)

    def image_size(self) -> SizeType | None:
        if self.document is None:
            return None
        texture_data = self._active_texture()
        if texture_data is None:
            return None
        (_x, _y, width, height) = texture_data.source_rect
        if width <= 0 or height <= 0:
            return None
        return float(width), float(height)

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

    def _handle_pick(self) -> None:
        if (
            self.imgui_wants_mouse
            or self._panning
            or self.mouse is None
            or self.input is None
            or self.camera is None
        ):
            return
        if not self.mouse.is_pressed("left") or self.input.is_down("space"):
            return

        doc = self.document
        if doc is None:
            return
        x, y = self.camera.screen_to_world(*self.mouse.position)
        size = self.image_size()
        if size is None or not (0 <= x < size[0] and 0 <= y < size[1]):
            return

        index = doc.region_at(x, y)
        if index < 0 and doc.is_spritesheet:
            cell = doc.grid.cell_at(x, y)
            if cell is not None:
                if self.history is not None:
                    cmd = AddRegionCommand(doc, cell[0], cell[1])
                    self.history.execute(cmd)
                    index = doc.selected_region
                else:
                    index = doc.add_region_at_cell(*cell)
                    doc.selected_region = index
                return

        doc.selected_region = index if index >= 0 else -1

    def render_submit(self, renderer: plyunit.Renderer) -> None:
        doc = self.document
        if doc is None:
            return
        texture_data = self._active_texture()
        if texture_data is None:
            renderer.render_custom(
                draw_func=self._draw_missing_asset,
                pass_name="world",
                z=0,
                layer=100,
                screen_space=False,
            )
            return
        (sx, sy, sw, sh) = texture_data.source_rect
        renderer.render_sprite(
            texture=texture_data,
            pass_name="world",
            z=0,
            layer=100,
            source=(float(sx), float(sy), float(sw), float(sh)),
            dest=(0.0, 0.0, float(sw), float(sh)),
            tint=(255, 255, 255, 255),
            screen_space=False,
        )
        renderer.render_custom(
            draw_func=self._draw_overlay,
            pass_name="world",
            z=9500,
            layer=200,
            screen_space=False,
        )
        if doc.regions:
            renderer.render_custom(
                draw_func=self._draw_region_labels,
                pass_name="ui",
                z=100,
                layer=850,
                screen_space=True,
            )

    def _draw_missing_asset(self, canvas: plyunit.Canvas2D) -> None:
        _ = canvas
        doc = self.document
        if doc is None or self.project is None:
            return
        pr.rl_set_texture(0)
        ui = self.project.global_.ui
        theme_name = self.project.global_.theme
        fill_col = _color(ui.color_u8(theme_name, "timeline_frame_missing"))
        border_col = _color(ui.color_u8(theme_name, "error"))
        label = f"Missing: {doc.asset_id}"
        label_w = float(pr.measure_text(label, 10))
        box_w = max(96.0, label_w + 16.0)
        box_h = 48.0
        rect = pr.Rectangle(-box_w * 0.5, -box_h * 0.5, box_w, box_h)
        pr.draw_rectangle_rec(rect, fill_col)
        pr.draw_rectangle_lines_ex(rect, 1.5, border_col)
        pr.draw_text(label, int(-label_w * 0.5), -5, 10, border_col)

    def _draw_overlay(self, canvas: plyunit.Canvas2D) -> None:
        _ = canvas
        doc = self.document
        size = self.image_size()
        if doc is None or size is None or self.project is None or self.camera is None:
            return

        pr.rl_set_texture(0)
        width, height = size
        zoom = max(0.001, self.camera.effective_zoom())
        thickness = max(0.02, 1.0 / zoom)

        if doc.is_spritesheet:
            self._draw_grid(doc, width, height, thickness)
        self._draw_regions(doc, thickness)

        pr.draw_rectangle_lines_ex(
            pr.Rectangle(0.0, 0.0, width, height),
            thickness,
            _color(
                self.project.global_.ui.color_u8(self.project.global_.theme, "accent")
            ),
        )

    def _draw_grid(
        self, doc: ImageDocument, width: float, height: float, thickness: float
    ) -> None:
        assert self.project is not None
        grid = doc.grid
        color = _color(
            self.project.global_.ui.color_u8(self.project.global_.theme, "canvas_grid")
        )
        start_x = grid.margin_x
        end_x = width - grid.margin_x
        start_y = grid.margin_y
        end_y = height - grid.margin_y

        curr_x = start_x + grid.eff_offset_x - grid.step_x
        while curr_x <= end_x:
            left_x = curr_x
            right_x = curr_x + grid.cell_width
            if start_x <= left_x <= end_x:
                pr.draw_line_ex(
                    pr.Vector2(left_x, start_y),
                    pr.Vector2(left_x, end_y),
                    thickness,
                    color,
                )
            if grid.spacing_x > 0 and start_x <= right_x <= end_x:
                pr.draw_line_ex(
                    pr.Vector2(right_x, start_y),
                    pr.Vector2(right_x, end_y),
                    thickness,
                    color,
                )
            curr_x += grid.step_x

        curr_y = start_y + grid.eff_offset_y - grid.step_y
        while curr_y <= end_y:
            top_y = curr_y
            bottom_y = curr_y + grid.cell_height
            if start_y <= top_y <= end_y:
                pr.draw_line_ex(
                    pr.Vector2(start_x, top_y),
                    pr.Vector2(end_x, top_y),
                    thickness,
                    color,
                )
            if grid.spacing_y > 0 and start_y <= bottom_y <= end_y:
                pr.draw_line_ex(
                    pr.Vector2(start_x, bottom_y),
                    pr.Vector2(end_x, bottom_y),
                    thickness,
                    color,
                )
            curr_y += grid.step_y

    def _draw_regions(self, doc: ImageDocument, thickness: float) -> None:
        for i, region in enumerate(doc.regions):
            self._draw_region(doc, i, region, thickness)

    def _draw_region(
        self, doc: ImageDocument, index: int, region: Texture2D, thickness: float
    ) -> None:
        assert self.project is not None
        x, y, w, h = region.source_rect
        selected = index == doc.selected_region
        token = "canvas_selection" if selected else "canvas_region"
        color = _color(
            self.project.global_.ui.color_u8(self.project.global_.theme, token)
        )
        pr.draw_rectangle_lines_ex(
            pr.Rectangle(x, y, w, h),
            thickness * (2.0 if selected else 1.0),
            color,
        )

    def _draw_region_labels(self, canvas: plyunit.Canvas2D) -> None:
        _ = canvas
        doc = self.document
        if doc is None or self.project is None or self.camera is None:
            return

        pr.rl_set_texture(0)
        ui = self.project.global_.ui
        theme_name = self.project.global_.theme
        bg_col = _color(ui.color_u8(theme_name, "canvas_region_name_bg"))
        text_col = _color(ui.color_u8(theme_name, "canvas_region_name_text"))
        font_size = max(10, ui.font.region_name_size + 2)
        pad_x = max(3.0, float(ui.spacing.region_name_padding) + 2.0)
        pad_y = max(1.0, float(ui.spacing.region_name_padding))

        vp = self._viewport.viewport if self._viewport is not None else None
        use_scissor = vp is not None and vp.width > 0 and vp.height > 0
        if use_scissor and vp is not None:
            pr.begin_scissor_mode(
                round(vp.x),
                round(vp.y),
                round(vp.width),
                round(vp.height),
            )
        try:
            for index, region in enumerate(doc.regions):
                x, y, w, h = region.source_rect
                sx0, sy0 = self.camera.world_to_screen(x, y)
                sx1, sy1 = self.camera.world_to_screen(x + w, y + h)
                left = min(sx0, sx1)
                top = min(sy0, sy1)
                screen_w = abs(sx1 - sx0)
                screen_h = abs(sy1 - sy0)
                selected = index == doc.selected_region

                if not selected and (screen_w < 28.0 or screen_h < 18.0):
                    continue

                if selected:
                    label = region.texture_id
                else:
                    avail_w = screen_w - (pad_x * 2.0 + 4.0)
                    label = _truncate_text(region.texture_id, avail_w, font_size)
                    if not label or label == "...":
                        continue

                label_w = float(pr.measure_text(label, font_size))
                pill_w = label_w + pad_x * 2.0
                pill_h = float(font_size) + pad_y * 2.0

                if selected and (pill_w + 4.0 > screen_w or pill_h + 4.0 > screen_h):
                    px = left
                    py = top - pill_h - 2.0
                else:
                    px = left + 2.0
                    py = top + 2.0

                if vp is not None and (
                    px + pill_w < vp.x
                    or px > vp.x + vp.width
                    or py + pill_h < vp.y
                    or py > vp.y + vp.height
                ):
                    continue

                pr.draw_rectangle(
                    round(px),
                    round(py),
                    round(pill_w),
                    round(pill_h),
                    bg_col,
                )
                pr.draw_text(
                    label,
                    round(px + pad_x),
                    round(py + pad_y),
                    font_size,
                    text_col,
                )
        finally:
            if use_scissor:
                pr.end_scissor_mode()

    def on_grid_change_request(self, grid: GridParams) -> None:
        doc = self.document
        if doc is None or grid == doc.grid:
            return
        if self.history is not None:
            self.history.execute(SetGridCommand(doc, doc.grid, grid))
        else:
            doc.set_grid(grid)

    @staticmethod
    def _requires_texture_reupload(
        previous: TextureParams, current: TextureParams
    ) -> bool:
        return (
            previous.mipmap != current.mipmap
            or previous.premultiply_alpha != current.premultiply_alpha
            or tuple(previous.color_key) != tuple(current.color_key)
        )

    def clear_preview(self) -> None:
        if self._preview_texture is not None and self.assets is not None:
            self.assets.unload_preview_texture(self._preview_texture)
            self._preview_texture = None
        if self._preview_source_image is not None:
            try:
                self._preview_source_image.unload()
            except Exception:
                logger.warning("Failed to unload preview CPU image", exc_info=True)
            self._preview_source_image = None
        self._preview_asset_id = None
        self._preview_prop = None

    def on_texture_preview_request(self, texture: TextureParams) -> None:
        doc = self.document
        if doc is None or self.assets is None or self.project is None:
            return
        try:
            if self._preview_asset_id != doc.asset_id:
                self.clear_preview()
                self._preview_source_image = self.assets.load_asset_preview_image(
                    doc.asset_id
                )
                self._preview_asset_id = doc.asset_id

            if (
                self._preview_texture is not None
                and self._preview_prop is not None
                and not self._requires_texture_reupload(self._preview_prop, texture)
            ):
                self._preview_texture = self.assets.update_preview_params(
                    self._preview_texture, texture
                )
                self._preview_prop = texture.copy()
                return

            if self._preview_source_image is None:
                self._preview_source_image = self.assets.load_asset_preview_image(
                    doc.asset_id
                )
            new_preview = self.assets.create_preview_texture(
                self._preview_source_image, doc.asset_id, texture=texture
            )
        except Exception as exc:
            logger.exception("Failed to preview texture for asset %r", doc.asset_id)
            self.project.ui.set_status(
                f"Failed to preview texture: {exc}", StatusType.ERROR
            )
            return

        if self._preview_texture is not None:
            self.assets.unload_preview_texture(self._preview_texture)
        self._preview_texture = new_preview
        self._preview_prop = texture.copy()

    def on_texture_apply_request(self, texture: TextureParams) -> None:
        doc = self.document
        if doc is None or self.assets is None or self.project is None:
            return
        old_props = doc.texture_property.copy()
        try:
            if self.history is not None:
                cmd = ApplyTexturePropertyCommand(
                    doc=doc,
                    old_props=old_props,
                    new_props=texture.copy(),
                    reload_fn=self.assets.reload_asset_texture,
                )
                self.history.execute(cmd)
            else:
                new_root = self.assets.reload_asset_texture(doc.asset_id, texture)
                doc.apply_texture_property(texture, new_root)
        except Exception as exc:
            logger.exception("Failed to reload texture for asset %r", doc.asset_id)
            self.project.ui.set_status(
                f"Failed to reload texture: {exc}", StatusType.ERROR
            )
            return

        self.clear_preview()
        self.reset()
        self.project.ui.set_status(
            f"Texture settings applied and '{doc.asset_id}' reloaded"
        )

    def fit_asset(self) -> None:
        doc = self.document
        if doc is None or self._viewport is None or self.camera is None:
            return
        (_x, _y, width, height) = doc.texture_data.source_rect
        rect = (0.0, 0.0, float(width), float(height))
        vp = self._viewport.viewport
        self.camera.fit_to_rect(rect, (vp.width, vp.height))

    def on_region_selected(self, index: int) -> None:
        doc = self.document
        if doc is None or self.project is None:
            return
        doc.selected_region = index
        if doc.error_message is not None and doc.error_message.strip():
            self.project.ui.set_status(doc.error_message, StatusType.ERROR)
            doc.error_message = None
