"""``NinePatchRenderer`` component expanding 9-slice / 3-slice in native Rust SoA."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from plyunit.core.components import Component
from plyunit.core.types import ColorType, NPatchInfo, RectType, SizeType, Vec2Type
from plyunit.utils.math import finite_float

if TYPE_CHECKING:
    from plyunit.handler import Texture2D
    from plyunit.rendering.render_context import RenderContext
    from plyunit.rendering.renderer import Renderer

__all__ = ("NinePatchRenderer",)


class NinePatchRenderer(Component):
    """Renders a resizable 9-slice or 3-slice texture via ``NativeFrameBuffer``."""

    renders = True
    render_kind = "nine_patch"

    def __init__(
        self,
        *,
        size: SizeType,
        npatch_info: NPatchInfo,
        asset_id: str | None = None,
        texture: Texture2D | None = None,
        pivot: Vec2Type = (0.0, 0.0),
        tint: ColorType = (255, 255, 255, 255),
        visible: bool = True,
        use_interpolation: bool = True,
        layer: int | None = None,
        z_index: int | None = None,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name)
        if asset_id is not None and texture is not None:
            raise ValueError("Provide either asset_id or texture, not both")
        if asset_id is not None and not asset_id.strip():
            raise ValueError("asset_id must be a non-empty string")
        self.size: SizeType = (
            finite_float(size[0], "size[0]"),
            finite_float(size[1], "size[1]"),
        )
        self.npatch_info: NPatchInfo = npatch_info
        self._asset_id: str | None = asset_id
        self._texture: Texture2D | None = texture
        self.pivot: Vec2Type = pivot
        self.tint: ColorType = tint
        self.visible: bool = bool(visible)
        self.use_interpolation: bool = bool(use_interpolation)
        self.layer: int | None = layer
        self.z_index: int | None = z_index

    def on_start(self) -> None:
        if self._asset_id is None and self._texture is None:
            raise ValueError("Either asset_id or texture must be provided")

    def texture(self) -> Texture2D:
        if self._asset_id is not None:
            return self.unit.one("@Assets").get_asset(self._asset_id)
        if self._texture is None:
            raise RuntimeError(
                "NinePatchRenderer requires an asset_id or texture handle"
            )
        return self._texture

    def set_texture(
        self,
        *,
        asset_id: str | None = None,
        texture: Texture2D | None = None,
    ) -> None:
        if asset_id is not None and texture is not None:
            raise ValueError("Provide either asset_id or texture, not both")
        if asset_id is not None:
            if not asset_id.strip():
                raise ValueError("asset_id must be a non-empty string")
            self._asset_id = asset_id
            self._texture = None
        elif texture is not None:
            self._texture = texture
            self._asset_id = None
        else:
            raise ValueError("Either asset_id or texture must be provided")

    def set_size(self, width: float, height: float) -> None:
        self.size = (finite_float(width, "width"), finite_float(height, "height"))

    def get_render_bounds(self) -> RectType | None:
        if (
            self.unit is None
            or not self.visible
            or self.size[0] <= 0.0
            or self.size[1] <= 0.0
        ):
            return None
        tf = (
            self.unit.world_transform_lerp()
            if self.use_interpolation and self.unit is not None
            else self.unit.transform.world
        )
        w, h = self.size
        ox, oy = self.pivot
        px, py = tf.position
        corners = (
            (-ox, -oy),
            (w - ox, -oy),
            (w - ox, h - oy),
            (-ox, h - oy),
        )
        if tf.rotation != 0.0:
            rad = math.radians(tf.rotation)
            cos_r = math.cos(rad)
            sin_r = math.sin(rad)
            xs = [cx * cos_r - cy * sin_r + px for cx, cy in corners]
            ys = [cx * sin_r + cy * cos_r + py for cx, cy in corners]
        else:
            xs = [cx + px for cx, _ in corners]
            ys = [cy + py for _, cy in corners]
        bx = min(xs)
        by = min(ys)
        return (bx, by, max(xs) - bx, max(ys) - by)

    def render_submit(
        self, renderer: Renderer, context: RenderContext | None = None
    ) -> None:
        if (
            self.unit is None
            or not self.visible
            or self.size[0] <= 0.0
            or self.size[1] <= 0.0
        ):
            return
        if context is not None and context.render_transform is not None:
            tf = context.render_transform
        elif self.use_interpolation and self.unit is not None:
            tf = self.unit.world_transform_lerp()
        else:
            tf = self.unit.transform.world

        layer = self.layer if self.layer is not None else self.unit.layer
        z = self.z_index if self.z_index is not None else self.unit.z_index
        pass_name = context.pass_name if context is not None else self.unit.pass_name
        state_id = context.state_id if context is not None else None
        y_sort = context.y_sort if context is not None else False
        y_sort_origin = context.y_sort_origin if context is not None else 0.0
        screen_space = (
            context.screen_space if context is not None else self.unit.screen_space
        )
        renderer.render_nine_patch(
            texture=self.texture(),
            npatch_info=self.npatch_info,
            dest_size=self.size,
            pass_name=pass_name,
            pos=tf.position,
            origin=self.pivot,
            rotation=tf.rotation,
            tint=self.tint,
            z=z,
            layer=layer,
            state_id=state_id,
            y_sort=y_sort,
            y_sort_origin=y_sort_origin,
            screen_space=screen_space,
        )

    def render_submit_fast(
        self,
        renderer: Renderer,
        transform,
        *,
        pass_name: str,
        state_id: int,
        y_sort: bool,
        y_sort_origin: float,
        screen_space: bool,
    ) -> None:
        if not self.visible or self.size[0] <= 0.0 or self.size[1] <= 0.0:
            return
        layer = self.layer if self.layer is not None else self.unit.layer
        z = self.z_index if self.z_index is not None else self.unit.z_index
        renderer.render_nine_patch(
            texture=self.texture(),
            npatch_info=self.npatch_info,
            dest_size=self.size,
            pass_name=pass_name,
            pos=transform.position,
            origin=self.pivot,
            rotation=transform.rotation,
            tint=self.tint,
            z=z,
            layer=layer,
            state_id=state_id,
            y_sort=y_sort,
            y_sort_origin=y_sort_origin,
            screen_space=screen_space,
        )
