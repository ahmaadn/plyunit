"""``Line2D``: polyline scene node tessellated via ``plyunit._native.mesh``."""

from __future__ import annotations

import array
import math
from collections.abc import Buffer, Sequence
from typing import TYPE_CHECKING, Literal

from plyunit.core.types import ColorType, RectType, Vec2Type
from plyunit.core.units.node_unit import NodeUnit
from plyunit.native import NativeMeshGeometry, load_buffer, load_mesh
from plyunit.utils.math import finite_float

if TYPE_CHECKING:
    from plyunit.handler import Texture2D
    from plyunit.rendering.render_context import RenderContext
    from plyunit.rendering.renderer import Renderer

__all__ = ("Line2D", "LineCapMode", "LineJointMode", "LineTextureMode")

type LineJointMode = Literal["sharp", "bevel", "round"]
type LineCapMode = Literal["none", "box", "round"]
type LineTextureMode = Literal["none", "tile", "stretch"]

_JOINT_CODES: dict[str, int] = {"sharp": 0, "bevel": 1, "round": 2}
_CAP_CODES: dict[str, int] = {"none": 0, "box": 1, "round": 2}
_TEX_CODES: dict[str, int] = {"none": 0, "tile": 1, "stretch": 2}


def _normalize_points(points: Sequence[Vec2Type] | Buffer) -> list[Vec2Type]:
    if isinstance(points, (bytes, bytearray)):
        raise TypeError(
            "points must be a sequence of (x, y) pairs or a non-bytes buffer"
        )
    if isinstance(points, Buffer):
        buf = load_buffer().NativeBuffer.from_buffer("f32", points)
        if buf.ndim == 2:
            if buf.cols != 2:
                raise ValueError(f"points buffer must have 2 columns, got {buf.cols}")
            return [
                (float(buf.get_2d(i, 0)), float(buf.get_2d(i, 1)))
                for i in range(buf.rows)
            ]
        flat = list(buf)
        if len(flat) % 2 != 0:
            raise ValueError("flat points buffer length must be even")
        return [(float(flat[i]), float(flat[i + 1])) for i in range(0, len(flat), 2)]
    out: list[Vec2Type] = []
    for p in points:
        out.append((finite_float(p[0], "point[0]"), finite_float(p[1], "point[1]")))
    return out


class Line2D(NodeUnit):
    """World-space polyline node with thickness, joins, caps, gradient, and AA."""

    def __init__(
        self,
        name: str | None = None,
        *,
        points: Sequence[Vec2Type] | Buffer = (),
        width: float,
        color: ColorType = (255, 255, 255, 255),
        closed: bool = False,
        joint_mode: LineJointMode = "sharp",
        cap_mode: LineCapMode = "none",
        sharp_limit: float = 2.0,
        asset_key: str | None = None,
        texture: Texture2D | None = None,
        texture_mode: LineTextureMode = "none",
        gradient: Sequence[ColorType] | None = None,
        antialiased: bool = False,
        use_interpolation: bool = True,
        layer: int | None = None,
        z_index: int | None = None,
        tags: set[str] | None = None,
    ) -> None:
        super().__init__(name=name, tags=tags)
        if joint_mode not in _JOINT_CODES:
            raise ValueError(f"invalid joint_mode {joint_mode!r}")
        if cap_mode not in _CAP_CODES:
            raise ValueError(f"invalid cap_mode {cap_mode!r}")
        if texture_mode not in _TEX_CODES:
            raise ValueError(f"invalid texture_mode {texture_mode!r}")

        w = finite_float(width, "width")
        if w < 0.0:
            raise ValueError("Line2D width must be >= 0")
        sl = finite_float(sharp_limit, "sharp_limit")
        if sl < 1.0:
            raise ValueError("Line2D sharp_limit must be >= 1.0")

        self._points: list[Vec2Type] = _normalize_points(points)
        self._width: float = w
        self.color: ColorType = color
        self._closed: bool = bool(closed)
        self._joint_mode: LineJointMode = joint_mode
        self._cap_mode: LineCapMode = cap_mode
        self._sharp_limit: float = sl
        self._asset_key: str | None = asset_key
        self._texture: Texture2D | None = texture
        self._texture_mode: LineTextureMode = texture_mode
        self._gradient: tuple[ColorType, ...] | None = (
            tuple(gradient) if gradient is not None else None
        )
        self._antialiased: bool = bool(antialiased)
        self.use_interpolation: bool = bool(use_interpolation)
        if layer is not None:
            self.layer = layer
        if z_index is not None:
            self.z_index = z_index

        self._geometry: NativeMeshGeometry | None = None
        self._dirty: bool = True

    @property
    def width(self) -> float:
        return self._width

    @width.setter
    def width(self, value: float) -> None:
        w = finite_float(value, "width")
        if w < 0.0:
            raise ValueError("Line2D width must be >= 0")
        if w != self._width:
            self._width = w
            self._dirty = True

    @property
    def closed(self) -> bool:
        return self._closed

    @closed.setter
    def closed(self, value: bool) -> None:
        flag = bool(value)
        if flag != self._closed:
            self._closed = flag
            self._dirty = True

    @property
    def joint_mode(self) -> LineJointMode:
        return self._joint_mode

    @joint_mode.setter
    def joint_mode(self, value: LineJointMode) -> None:
        if value not in _JOINT_CODES:
            raise ValueError(f"invalid joint_mode {value!r}")
        if value != self._joint_mode:
            self._joint_mode = value
            self._dirty = True

    @property
    def cap_mode(self) -> LineCapMode:
        return self._cap_mode

    @cap_mode.setter
    def cap_mode(self, value: LineCapMode) -> None:
        if value not in _CAP_CODES:
            raise ValueError(f"invalid cap_mode {value!r}")
        if value != self._cap_mode:
            self._cap_mode = value
            self._dirty = True

    @property
    def texture_mode(self) -> LineTextureMode:
        return self._texture_mode

    @texture_mode.setter
    def texture_mode(self, value: LineTextureMode) -> None:
        if value not in _TEX_CODES:
            raise ValueError(f"invalid texture_mode {value!r}")
        if value != self._texture_mode:
            self._texture_mode = value
            self._dirty = True

    @property
    def sharp_limit(self) -> float:
        return self._sharp_limit

    @sharp_limit.setter
    def sharp_limit(self, value: float) -> None:
        sl = finite_float(value, "sharp_limit")
        if sl < 1.0:
            raise ValueError("Line2D sharp_limit must be >= 1.0")
        if sl != self._sharp_limit:
            self._sharp_limit = sl
            self._dirty = True

    @property
    def antialiased(self) -> bool:
        return self._antialiased

    @antialiased.setter
    def antialiased(self, value: bool) -> None:
        flag = bool(value)
        if flag != self._antialiased:
            self._antialiased = flag
            self._dirty = True

    @property
    def points(self) -> tuple[Vec2Type, ...]:
        return tuple(self._points)

    def set_points(self, points: Sequence[Vec2Type] | Buffer) -> None:
        self._points = _normalize_points(points)
        self._dirty = True

    def add_point(self, point: Vec2Type, index: int = -1) -> None:
        pt = (
            finite_float(point[0], "point[0]"),
            finite_float(point[1], "point[1]"),
        )
        if index < 0 or index >= len(self._points):
            self._points.append(pt)
        else:
            self._points.insert(index, pt)
        self._dirty = True

    def remove_point(self, index: int) -> None:
        del self._points[index]
        self._dirty = True

    def clear_points(self) -> None:
        self._points.clear()
        self._dirty = True

    def get_point_count(self) -> int:
        return len(self._points)

    def set_point_position(self, index: int, point: Vec2Type) -> None:
        self._points[index] = (
            finite_float(point[0], "point[0]"),
            finite_float(point[1], "point[1]"),
        )
        self._dirty = True

    def set_texture(
        self,
        *,
        asset_key: str | None = None,
        texture: Texture2D | None = None,
    ) -> None:
        if asset_key is not None:
            self._asset_key = asset_key
            self._texture = None
        elif texture is not None:
            self._texture = texture
            self._asset_key = None
        else:
            self._asset_key = None
            self._texture = None

    def _resolve_texture(self) -> Texture2D | None:
        if self._asset_key is not None:
            return self.one("@Assets").get_asset(self._asset_key)
        return self._texture

    def _ensure_geometry(self) -> NativeMeshGeometry | None:
        if len(self._points) < 2 or self._width <= 0.0:
            return None
        if not self._dirty and self._geometry is not None:
            return self._geometry
        flat_pts = array.array("f")
        for x, y in self._points:
            flat_pts.append(x)
            flat_pts.append(y)
        grad_buf: array.array[int] | None = None
        grad_count = 0
        if self._gradient:
            grad_buf = array.array("B")
            for r, g, b, a in self._gradient:
                grad_buf.extend((int(r), int(g), int(b), int(a)))
            grad_count = len(self._gradient)
        self._geometry = load_mesh().build_line_strip(
            flat_pts,
            len(self._points),
            self._width,
            self._closed,
            _JOINT_CODES[self._joint_mode],
            _CAP_CODES[self._cap_mode],
            self._sharp_limit,
            _TEX_CODES[self._texture_mode],
            grad_buf,
            grad_count,
            self._geometry,
            self._antialiased,
        )
        self._dirty = False
        return self._geometry

    def _local_bounds(self) -> RectType | None:
        if len(self._points) < 2 or self._width <= 0.0:
            return None
        if self._geometry is not None and not self._dirty and self._geometry.bounds:
            min_x, min_y, max_x, max_y = self._geometry.bounds
            return (min_x, min_y, max_x - min_x, max_y - min_y)
        pad = self._width * 0.5 + (1.0 if self._antialiased else 0.0)
        xs = [p[0] for p in self._points]
        ys = [p[1] for p in self._points]
        min_x = min(xs) - pad
        min_y = min(ys) - pad
        return (min_x, min_y, max(xs) + pad - min_x, max(ys) + pad - min_y)

    def get_render_bounds(self) -> RectType | None:
        lb = self._local_bounds()
        if lb is None:
            return None
        tf = (
            self.world_transform_lerp()
            if self.use_interpolation
            else self.transform.world
        )
        bx, by, bw, bh = lb
        sx, sy = tf.scale
        px, py = tf.position
        corners = (
            (bx * sx, by * sy),
            ((bx + bw) * sx, by * sy),
            ((bx + bw) * sx, (by + bh) * sy),
            (bx * sx, (by + bh) * sy),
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
        min_x = min(xs)
        min_y = min(ys)
        return (min_x, min_y, max(xs) - min_x, max(ys) - min_y)

    def render_submit(
        self, renderer: Renderer, context: RenderContext | None = None
    ) -> None:
        geom = self._ensure_geometry()
        if geom is None or geom.vertex_count == 0:
            return
        if context is not None and context.render_transform is not None:
            tf = context.render_transform
        elif self.use_interpolation:
            tf = self.world_transform_lerp()
        else:
            tf = self.transform.world
        pass_name = context.pass_name if context is not None else self.pass_name
        layer = context.layer if context is not None else self.layer
        z = context.z if context is not None else self.z_index
        state_id = context.state_id if context is not None else None
        y_sort = context.y_sort if context is not None else False
        y_sort_origin = context.y_sort_origin if context is not None else 0.0
        screen_space = (
            context.screen_space if context is not None else self.screen_space
        )
        renderer.render_mesh(
            geom,
            pass_name=pass_name,
            pos=tf.position,
            origin=(0.0, 0.0),
            scale=tf.scale,
            rotation=tf.rotation,
            tint=self.color,
            texture=self._resolve_texture(),
            z=z,
            layer=layer,
            state_id=state_id,
            y_sort=y_sort,
            y_sort_origin=y_sort_origin,
            screen_space=screen_space,
        )
