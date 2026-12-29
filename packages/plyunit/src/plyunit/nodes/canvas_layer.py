"""``CanvasLayer``: independent overlay/HUD/background render layer subtree root."""

from __future__ import annotations

import math

from plyunit.components.transform import Transform2D
from plyunit.core.types import Vec2Type
from plyunit.core.units.node_unit import NodeUnit
from plyunit.utils.math import finite_float

__all__ = ("CanvasLayer",)


class CanvasLayer(NodeUnit):
    """Groups a subtree under an independent render layer, pass, and transform.

    When ``follow_viewport`` is ``False`` (default), descendants render in
    screen space (unaffected by the world ``Camera2D`` and world frustum
    culling) using this layer's own ``(offset, rotation, scale)`` transform.
    Descendants inherit ``self.layer + child.layer`` as their effective render
    layer and ``self.pass_name`` (when non-empty) unless overridden locally.
    """

    _is_canvas_layer: bool = True

    def __init__(
        self,
        name: str | None = None,
        *,
        layer: int,
        offset: Vec2Type = (0.0, 0.0),
        rotation: float = 0.0,
        scale: Vec2Type = (1.0, 1.0),
        follow_viewport: bool = False,
        pass_name: str = "",
        tags: set[str] | None = None,
    ) -> None:
        if isinstance(layer, bool) or not isinstance(layer, int):
            raise TypeError("CanvasLayer layer must be an int")
        super().__init__(name=name, tags=tags)
        self.layer = layer
        self.offset: Vec2Type = (
            finite_float(offset[0], "offset[0]"),
            finite_float(offset[1], "offset[1]"),
        )
        self.rotation: float = finite_float(rotation, "rotation")
        self.scale: Vec2Type = (
            finite_float(scale[0], "scale[0]"),
            finite_float(scale[1], "scale[1]"),
        )
        self.follow_viewport: bool = bool(follow_viewport)
        self.pass_name: str = pass_name

    def layer_transform(self) -> Transform2D:
        """Return the ``Transform2D`` defined by ``(offset, rotation, scale)``."""
        return Transform2D(
            position=(float(self.offset[0]), float(self.offset[1])),
            rotation=float(self.rotation),
            scale=(float(self.scale[0]), float(self.scale[1])),
        )

    def layer_to_screen(self, layer_x: float, layer_y: float) -> Vec2Type:
        """Convert coordinates in this ``CanvasLayer`` to screen/world target coords."""
        sx = float(self.scale[0])
        sy = float(self.scale[1])
        ox = float(self.offset[0])
        oy = float(self.offset[1])
        px = float(layer_x) * sx
        py = float(layer_y) * sy
        if self.rotation != 0.0:
            rad = math.radians(self.rotation)
            cos_r = math.cos(rad)
            sin_r = math.sin(rad)
            rx = px * cos_r - py * sin_r
            ry = px * sin_r + py * cos_r
            return (rx + ox, ry + oy)
        return (px + ox, py + oy)

    def screen_to_layer(self, screen_x: float, screen_y: float) -> Vec2Type:
        """Convert screen coordinates into this ``CanvasLayer``'s local space.

        Raises:
            ValueError: If either component of ``scale`` is zero.
        """
        sx = float(self.scale[0])
        sy = float(self.scale[1])
        if sx == 0.0 or sy == 0.0:
            raise ValueError("CanvasLayer scale cannot be zero in screen_to_layer")
        dx = float(screen_x) - float(self.offset[0])
        dy = float(screen_y) - float(self.offset[1])
        if self.rotation != 0.0:
            rad = math.radians(self.rotation)
            cos_r = math.cos(rad)
            sin_r = math.sin(rad)
            ux = dx * cos_r + dy * sin_r
            uy = -dx * sin_r + dy * cos_r
        else:
            ux, uy = dx, dy
        return (ux / sx, uy / sy)
