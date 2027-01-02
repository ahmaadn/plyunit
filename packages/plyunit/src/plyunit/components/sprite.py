"""SpriteRenderer component (binds texture + source rect + blend mode)."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from plyunit.core.components import Component
from plyunit.core.types import ColorType, RectType, Vec2Type
from plyunit.rendering.render_context import RenderContext

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from plyunit.handler import Texture2D
    from plyunit.rendering.renderer import Renderer


class SpriteRenderer(Component):
    """Component that renders a sprite (2D image) on a unit.

    Manages texture, frame animation, flipping, scaling, and render order.
    Supports transform interpolation for smooth motion and source rects for
    sprite sheets.

    Attributes:
        layer: Render layer that determines draw order (lower values are drawn
            first).
        pivot: Pivot point for rotation, relative to the unit position (0,0 = top-left).
        visible: Whether the sprite is drawn during rendering.
        flip_x: Flip the sprite horizontally (mirror-x).
        flip_y: Flip the sprite vertically (mirror-y).
        use_interpolation: Use the interpolated transform for smooth motion.
        tint: RGBA filter color (0-255) applied to the sprite.
        source_rect: Region of the texture to draw, for sprite sheets.
    """

    renders = True
    render_kind = "sprite"

    def __init__(
        self,
        asset_id: str | None = None,
        texture: Texture2D | None = None,
        *,
        source_rect: RectType | None = None,
        pivot: Vec2Type = (0.0, 0.0),
        visible: bool = True,
        name: str | None = None,
        flip_x: bool = False,
        flip_y: bool = False,
        use_interpolation: bool = True,
        tint: ColorType = (255, 255, 255, 255),
        scale: float = 1.0,
        layer: int | None = None,
        z_index: int | None = None,
    ) -> None:
        """Initializes the SpriteRenderer component.

        Args:
            asset_id: Canonical ID (or ``sheet#region`` / ``uid://``) in ``Assets``.
            texture: Borrowed texture handle (mutually exclusive with ``asset_id``).
            source_rect: Region (x, y, w, h), or ``None`` for the handle's region.
            layer: Render layer (default WORLD). Lower values are drawn first.
            pivot: Rotation pivot point (default top-left).
            visible: Whether the sprite is visible (default True).
            name: Component name (optional).
            flip_x: Flip horizontally (default False).
            flip_y: Flip vertically (default False).
            use_interpolation: Use transform interpolation (default True).
            tint: RGBA filter color (default white = no tint).
            scale: Uniform scale multiplier applied to the sprite (default 1.0).
            z_index: Render order within the layer (default None). Lower values
                are drawn first.

        Raises:
            ValueError: If both ``asset_id`` and ``texture`` are provided, or
                if ``asset_id`` is an empty string.
        """
        super().__init__(name=name)
        if asset_id is not None and texture is not None:
            raise ValueError("Provide either asset_id or texture, not both")
        if asset_id is not None and not asset_id.strip():
            raise ValueError("asset_id must be a non-empty string")
        self._asset_id = asset_id
        self._texture = texture
        self.layer = layer
        self.pivot = pivot
        self.visible = visible
        self.flip_x = flip_x
        self.flip_y = flip_y
        self.use_interpolation = use_interpolation
        self.tint = tint
        self.source_rect = source_rect if source_rect else None
        self.scale = scale
        self.z_index = z_index

    def on_start(self):
        if self._asset_id is None and self._texture is None:
            raise ValueError("Either asset_id or texture must be provided")

    def texture(self) -> Texture2D:
        """Gets the current texture handle."""
        if self._asset_id is not None:
            return self.unit.one("@Assets").get_asset(self._asset_id)

        if self._texture is None:
            raise RuntimeError("SpriteRenderer requires an asset_id or texture handle")
        return self._texture

    def set_texture(
        self, *, asset_id: str | None = None, texture: Texture2D | None = None
    ) -> None:
        """Changes the sprite's texture."""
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

    def set_source_rect(
        self, rect: tuple[float, float, float, float] | None = None
    ) -> None:
        """Changes the source rect for a sprite sheet.

        Args:
            rect: Region (x, y, w, h), or ``None`` for the handle's region.
        """
        if rect is not None:
            self.source_rect = (
                rect[0],
                rect[1],
                rect[2],
                rect[3],
            )
        else:
            self.source_rect = None

    def render_submit(
        self, renderer: Renderer, context: RenderContext | None = None
    ) -> None:
        """Submits the sprite to the render queue to be drawn.

        Called by the render system. Uses the interpolated transform for
        smooth motion if use_interpolation=True, otherwise uses the world
        transform.

        Args:
            renderer: Renderer instance.
        """
        if not self.visible:
            return

        if context is not None and context.render_transform is not None:
            transform = context.render_transform
        elif self.use_interpolation and self.unit:
            transform = self.unit.world_transform_lerp()
        else:
            transform = self.unit.transform.world

        texture = self.texture()

        z_index = self.z_index if self.z_index is not None else self.unit.z_index
        layer = self.layer if self.layer is not None else self.unit.layer

        pass_name = context.pass_name if context is not None else self.unit.pass_name
        state_id = context.state_id if context is not None else None
        y_sort = context.y_sort if context is not None else False
        y_sort_origin = context.y_sort_origin if context is not None else 0.0
        screen_space = (
            context.screen_space if context is not None else self.unit.screen_space
        )

        renderer.render_sprite(
            z=z_index,
            layer=layer,
            texture=texture,
            pos=transform.position,
            tint=self.tint,
            scale=self.scale,
            rotation=transform.rotation,
            origin=self.pivot,
            source=self._compute_flipped_source_rect(),
            pass_name=pass_name,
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
        """Submit without allocating a RenderContext for common scene traversal."""
        if not self.visible:
            return

        layer = self.layer if self.layer is not None else self.unit.layer
        z_index = self.z_index if self.z_index is not None else self.unit.z_index

        renderer.render_sprite(
            z=z_index,
            layer=layer,
            texture=self.texture(),
            pos=transform.position,
            tint=self.tint,
            scale=self.scale,
            rotation=transform.rotation,
            origin=self.pivot,
            source=self._compute_flipped_source_rect(),
            pass_name=pass_name,
            state_id=state_id,
            y_sort=y_sort,
            y_sort_origin=y_sort_origin,
            screen_space=screen_space,
        )

    def get_render_bounds(self) -> tuple[float, float, float, float] | None:
        """Return world-space bounds for frustum culling."""
        if not self.visible:
            return None

        if self.use_interpolation and self.unit:
            transform = self.unit.world_transform_lerp()
        else:
            transform = self.unit.transform.world

        texture = self.texture()
        if texture.width <= 0 or texture.height <= 0:
            return None

        src = self.source_rect if self.source_rect is not None else texture.source_rect
        w = abs(src[2] * self.scale)
        h = abs(src[3] * self.scale)

        px, py = transform.position
        ox, oy = self.pivot

        if transform.rotation != 0.0:
            import math

            rad = math.radians(transform.rotation)
            cos_r = math.cos(rad)
            sin_r = math.sin(rad)
            corners = (
                (-ox, -oy),
                (w - ox, -oy),
                (w - ox, h - oy),
                (-ox, h - oy),
            )
            xs = [cx * cos_r - cy * sin_r + px for cx, cy in corners]
            ys = [cx * sin_r + cy * cos_r + py for cx, cy in corners]
            bx = min(xs)
            by = min(ys)
            return (bx, by, max(xs) - bx, max(ys) - by)

        return (px - ox, py - oy, w, h)

    def _compute_flipped_source_rect(self) -> RectType:
        """Return the handle's region with signed sizes for mirrored UVs.

        Returns:
            Source rectangle in whole-texture pixel coordinates. An explicit
            source rectangle overrides the handle's region.
        """
        source = self.source_rect
        if source is None:
            source = self.texture().source_rect
        x, y, w, h = source
        if self.flip_x:
            x += w
            w = -w
        if self.flip_y:
            y += h
            h = -h
        return (x, y, w, h)
