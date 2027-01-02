"""``TextRenderer`` component rendering shaped glyphs via ``NativeFrameBuffer``."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Literal

from plyunit.core.components import Component
from plyunit.core.types import ColorType, RectType, SizeType, Vec2Type

if TYPE_CHECKING:
    from plyunit.handler import Font
    from plyunit.rendering.render_context import RenderContext
    from plyunit.rendering.renderer import Renderer
    from plyunit.services.text._models import ShapedText
    from plyunit.services.text.service import Text

__all__ = ("TextAlign", "TextRenderer", "TextVAlign")

type TextAlign = Literal["left", "center", "right"]
type TextVAlign = Literal["top", "middle", "bottom"]


class TextRenderer(Component):
    """Scene-tree component rendering cached shaped text quads via ``@Text``."""

    renders = True
    render_kind = "text"

    def __init__(
        self,
        text: str = "",
        *,
        font_name: str | None = None,
        font: Font | None = None,
        template_name: str | None = None,
        font_size: float | None = None,
        spacing: float | None = None,
        color: ColorType = (255, 255, 255, 255),
        align: TextAlign = "left",
        valign: TextVAlign = "top",
        pivot: Vec2Type = (0.0, 0.0),
        visible: bool = True,
        use_interpolation: bool = True,
        layer: int | None = None,
        z_index: int | None = None,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name)
        self._text: str = text
        self._font_name: str | None = font_name
        self._font: Font | None = font
        self._template_name: str | None = template_name
        self._font_size: float | None = font_size
        self._spacing: float | None = spacing
        self.color: ColorType = color
        self.align: TextAlign = align
        self.valign: TextVAlign = valign
        self.pivot: Vec2Type = pivot
        self.visible: bool = bool(visible)
        self.use_interpolation: bool = bool(use_interpolation)
        self.layer: int | None = layer
        self.z_index: int | None = z_index
        self._shaped: ShapedText | None = None
        self._shaped_font_key: tuple[str, int] | None = None
        self._dirty: bool = True

    @property
    def text(self) -> str:
        return self._text

    @text.setter
    def text(self, value: str) -> None:
        self.set_text(value)

    @property
    def font_size(self) -> float | None:
        return self._font_size

    @font_size.setter
    def font_size(self, value: float | None) -> None:
        if value != self._font_size:
            self._font_size = value
            self._dirty = True

    @property
    def spacing(self) -> float | None:
        return self._spacing

    @spacing.setter
    def spacing(self, value: float | None) -> None:
        if value != self._spacing:
            self._spacing = value
            self._dirty = True

    def on_start(self) -> None:
        if (
            self._template_name is None
            and self._font_name is None
            and self._font is None
        ):
            raise ValueError("TextRenderer requires template_name, font_name, or font")
        if self._template_name is None and self._font_size is None:
            raise ValueError(
                "TextRenderer requires font_size when template_name is not specified"
            )

    def set_text(self, text: str) -> None:
        if text != self._text:
            self._text = text
            self._dirty = True

    def set_style(
        self,
        *,
        font_name: str | None = None,
        font: Font | None = None,
        template_name: str | None = None,
        font_size: float | None = None,
        spacing: float | None = None,
    ) -> None:
        if font_name is not None:
            self._font_name = font_name
            self._font = None
        if font is not None:
            self._font = font
            self._font_name = None
        if template_name is not None:
            self._template_name = template_name
        if font_size is not None:
            self._font_size = font_size
        if spacing is not None:
            self._spacing = spacing
        self._dirty = True

    def _ensure_shaped(self) -> ShapedText | None:
        if not self._text:
            self._shaped = None
            self._shaped_font_key = None
            self._dirty = False
            return None
        text_svc: Text = self.unit.one("@Text")
        current_key: tuple[str, int] | None = None
        if self._font is not None:
            current_key = (self._font.asset_id, self._font.generation)
        elif self._font_name is not None:
            font = text_svc.get_font(self._font_name)
            current_key = (font.asset_id, font.generation)
        elif self._template_name is not None:
            tpl = text_svc.get_template(self._template_name)
            font = text_svc.get_font(tpl.font_name)
            current_key = (font.asset_id, font.generation)

        if (
            not self._dirty
            and self._shaped is not None
            and current_key == self._shaped_font_key
        ):
            return self._shaped

        shaped = text_svc.shape_for(
            self._text,
            template_name=self._template_name,
            font_name=self._font_name,
            font=self._font,
            font_size=self._font_size,
            spacing=self._spacing,
        )
        self._shaped = shaped
        self._shaped_font_key = current_key
        self._dirty = False
        return shaped

    def _effective_origin(self, shaped: ShapedText) -> Vec2Type:
        ox, oy = self.pivot
        w = float(shaped.total_width)
        h = float(shaped.total_height)
        if self.align == "center":
            ox += w * 0.5
        elif self.align == "right":
            ox += w
        if self.valign == "middle":
            oy += h * 0.5
        elif self.valign == "bottom":
            oy += h
        return (ox, oy)

    def measure(self) -> SizeType:
        shaped = self._ensure_shaped()
        if shaped is None:
            return (0.0, 0.0)
        return (float(shaped.total_width), float(shaped.total_height))

    def get_render_bounds(self) -> RectType | None:
        if not self.visible or not self._text or self.unit is None:
            return None
        shaped = self._ensure_shaped()
        if shaped is None:
            return None
        w = float(shaped.total_width)
        h = float(shaped.total_height)
        ox, oy = self._effective_origin(shaped)
        tf = (
            self.unit.world_transform_lerp()
            if self.use_interpolation and self.unit is not None
            else self.unit.transform.world
        )
        px, py = tf.position
        corners = ((-ox, -oy), (w - ox, -oy), (w - ox, h - oy), (-ox, h - oy))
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
        if not self.visible or self.unit is None:
            return
        shaped = self._ensure_shaped()
        if shaped is None:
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
        screen_space = (
            context.screen_space if context is not None else self.unit.screen_space
        )
        renderer.render_shaped_text(
            shaped,
            pos=tf.position,
            pass_name=pass_name,
            color=self.color,
            origin=self._effective_origin(shaped),
            rotation=tf.rotation,
            z=z,
            layer=layer,
            state_id=state_id,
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
        _ = (y_sort, y_sort_origin)
        if not self.visible:
            return
        shaped = self._ensure_shaped()
        if shaped is None:
            return
        layer = self.layer if self.layer is not None else self.unit.layer
        z = self.z_index if self.z_index is not None else self.unit.z_index
        renderer.render_shaped_text(
            shaped,
            pos=transform.position,
            pass_name=pass_name,
            color=self.color,
            origin=self._effective_origin(shaped),
            rotation=transform.rotation,
            z=z,
            layer=layer,
            state_id=state_id,
            screen_space=screen_space,
        )
