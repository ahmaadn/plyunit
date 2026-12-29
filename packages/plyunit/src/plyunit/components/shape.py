"""``ShapeRenderer``: native tessellated 2D primitive component."""

from __future__ import annotations

import array
import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

from plyunit.core.components import Component
from plyunit.core.types import ColorType, RectType, Vec2Type
from plyunit.native import NativeMeshGeometry, load_mesh
from plyunit.utils.math import finite_float

if TYPE_CHECKING:
    from plyunit.rendering.render_context import RenderContext
    from plyunit.rendering.renderer import Renderer

__all__ = (
    "CircleShapeSpec",
    "EllipseShapeSpec",
    "LineShapeSpec",
    "PolygonShapeSpec",
    "RectShapeSpec",
    "RingShapeSpec",
    "ShapeRenderer",
    "ShapeSpec",
)


@dataclass(frozen=True, slots=True)
class RectShapeSpec:
    width: float
    height: float
    roundness: float = 0.0
    segments: int = 4


@dataclass(frozen=True, slots=True)
class CircleShapeSpec:
    radius: float
    segments: int = 24


@dataclass(frozen=True, slots=True)
class EllipseShapeSpec:
    radius_x: float
    radius_y: float
    segments: int = 24


@dataclass(frozen=True, slots=True)
class PolygonShapeSpec:
    points: tuple[Vec2Type, ...]


@dataclass(frozen=True, slots=True)
class RingShapeSpec:
    inner_radius: float
    outer_radius: float
    start_angle: float = 0.0
    end_angle: float = 360.0
    segments: int = 24


@dataclass(frozen=True, slots=True)
class LineShapeSpec:
    start: Vec2Type
    end: Vec2Type


type ShapeSpec = (
    RectShapeSpec
    | CircleShapeSpec
    | EllipseShapeSpec
    | PolygonShapeSpec
    | RingShapeSpec
    | LineShapeSpec
)


def _validate_shape(shape: ShapeSpec) -> None:
    if isinstance(shape, RectShapeSpec):
        if (
            finite_float(shape.width, "width") < 0.0
            or finite_float(shape.height, "height") < 0.0
        ):
            raise ValueError("RectShapeSpec width and height must be >= 0")
        if finite_float(shape.roundness, "roundness") < 0.0:
            raise ValueError("RectShapeSpec roundness must be >= 0")
        if shape.segments < 1:
            raise ValueError("RectShapeSpec segments must be >= 1")
    elif isinstance(shape, CircleShapeSpec):
        if finite_float(shape.radius, "radius") < 0.0:
            raise ValueError("CircleShapeSpec radius must be >= 0")
        if shape.segments < 3:
            raise ValueError("CircleShapeSpec segments must be >= 3")
    elif isinstance(shape, EllipseShapeSpec):
        if (
            finite_float(shape.radius_x, "radius_x") < 0.0
            or finite_float(shape.radius_y, "radius_y") < 0.0
        ):
            raise ValueError("EllipseShapeSpec radii must be >= 0")
        if shape.segments < 3:
            raise ValueError("EllipseShapeSpec segments must be >= 3")
    elif isinstance(shape, PolygonShapeSpec):
        if len(shape.points) < 3:
            raise ValueError("PolygonShapeSpec requires at least 3 points")
        for x, y in shape.points:
            finite_float(x, "point[0]")
            finite_float(y, "point[1]")
    elif isinstance(shape, RingShapeSpec):
        ir = finite_float(shape.inner_radius, "inner_radius")
        or_ = finite_float(shape.outer_radius, "outer_radius")
        if ir < 0.0 or or_ < 0.0 or ir > or_:
            raise ValueError("RingShapeSpec requires 0 <= inner_radius <= outer_radius")
        finite_float(shape.start_angle, "start_angle")
        finite_float(shape.end_angle, "end_angle")
        if shape.segments < 3:
            raise ValueError("RingShapeSpec segments must be >= 3")
    elif isinstance(shape, LineShapeSpec):
        finite_float(shape.start[0], "start[0]")
        finite_float(shape.start[1], "start[1]")
        finite_float(shape.end[0], "end[0]")
        finite_float(shape.end[1], "end[1]")
    else:
        raise TypeError(f"unsupported shape spec: {type(shape).__name__}")


def _local_shape_bounds(shape: ShapeSpec, stroke_width: float) -> RectType:
    pad = stroke_width * 0.5
    if isinstance(shape, RectShapeSpec):
        return (-pad, -pad, shape.width + pad * 2.0, shape.height + pad * 2.0)
    if isinstance(shape, CircleShapeSpec):
        r = shape.radius + pad
        return (-r, -r, r * 2.0, r * 2.0)
    if isinstance(shape, EllipseShapeSpec):
        rx = shape.radius_x + pad
        ry = shape.radius_y + pad
        return (-rx, -ry, rx * 2.0, ry * 2.0)
    if isinstance(shape, PolygonShapeSpec):
        xs = [p[0] for p in shape.points]
        ys = [p[1] for p in shape.points]
        min_x = min(xs) - pad
        min_y = min(ys) - pad
        return (min_x, min_y, max(xs) + pad - min_x, max(ys) + pad - min_y)
    if isinstance(shape, RingShapeSpec):
        r = shape.outer_radius + pad
        return (-r, -r, r * 2.0, r * 2.0)
    # LineShapeSpec
    x0, y0 = shape.start
    x1, y1 = shape.end
    min_x = min(x0, x1) - pad
    min_y = min(y0, y1) - pad
    return (min_x, min_y, max(x0, x1) + pad - min_x, max(y0, y1) + pad - min_y)


class ShapeRenderer(Component):
    """Renders 2D primitives tessellated into one cached ``NativeMeshGeometry``."""

    renders = True
    render_kind = "shape"

    def __init__(
        self,
        shape: ShapeSpec,
        *,
        fill_color: ColorType | None = None,
        stroke_color: ColorType | None = None,
        stroke_width: float = 1.0,
        offset: Vec2Type = (0.0, 0.0),
        pivot: Vec2Type = (0.0, 0.0),
        visible: bool = True,
        use_interpolation: bool = True,
        layer: int | None = None,
        z_index: int | None = None,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name)
        _validate_shape(shape)
        sw = finite_float(stroke_width, "stroke_width")
        if sw < 0.0:
            raise ValueError("ShapeRenderer stroke_width must be >= 0")

        self._shape: ShapeSpec = shape
        self._fill_color: ColorType | None = fill_color
        self._stroke_color: ColorType | None = stroke_color
        self._stroke_width: float = sw
        self.offset: Vec2Type = offset
        self.pivot: Vec2Type = pivot
        self.visible: bool = bool(visible)
        self.use_interpolation: bool = bool(use_interpolation)
        self.layer: int | None = layer
        self.z_index: int | None = z_index
        self._geometry: NativeMeshGeometry | None = None
        self._dirty: bool = True

    @property
    def shape(self) -> ShapeSpec:
        return self._shape

    @shape.setter
    def shape(self, value: ShapeSpec) -> None:
        self.set_shape(value)

    @property
    def fill_color(self) -> ColorType | None:
        return self._fill_color

    @fill_color.setter
    def fill_color(self, value: ColorType | None) -> None:
        if value != self._fill_color:
            self._fill_color = value
            self._dirty = True

    @property
    def stroke_color(self) -> ColorType | None:
        return self._stroke_color

    @stroke_color.setter
    def stroke_color(self, value: ColorType | None) -> None:
        if value != self._stroke_color:
            self._stroke_color = value
            self._dirty = True

    @property
    def stroke_width(self) -> float:
        return self._stroke_width

    @stroke_width.setter
    def stroke_width(self, value: float) -> None:
        sw = finite_float(value, "stroke_width")
        if sw < 0.0:
            raise ValueError("ShapeRenderer stroke_width must be >= 0")
        if sw != self._stroke_width:
            self._stroke_width = sw
            self._dirty = True

    def set_shape(self, shape: ShapeSpec) -> None:
        _validate_shape(shape)
        self._shape = shape
        self._dirty = True

    def _ensure_geometry(self) -> NativeMeshGeometry | None:
        if self._fill_color is None and self._stroke_color is None:
            return None
        if not self._dirty and self._geometry is not None:
            return self._geometry

        shape = self._shape
        pts_buf: array.array[float] | None = None
        pt_count = 0
        if isinstance(shape, RectShapeSpec):
            kind = 0
            params = (
                float(shape.width),
                float(shape.height),
                float(shape.roundness),
                0.0,
                int(shape.segments),
            )
        elif isinstance(shape, CircleShapeSpec):
            kind = 1
            params = (float(shape.radius), 0.0, 0.0, 0.0, int(shape.segments))
        elif isinstance(shape, EllipseShapeSpec):
            kind = 2
            params = (
                float(shape.radius_x),
                float(shape.radius_y),
                0.0,
                0.0,
                int(shape.segments),
            )
        elif isinstance(shape, PolygonShapeSpec):
            kind = 3
            params = (0.0, 0.0, 0.0, 0.0, 0)
            pts_buf = array.array("f")
            for x, y in shape.points:
                pts_buf.append(float(x))
                pts_buf.append(float(y))
            pt_count = len(shape.points)
        elif isinstance(shape, RingShapeSpec):
            kind = 4
            params = (
                float(shape.inner_radius),
                float(shape.outer_radius),
                float(shape.start_angle),
                float(shape.end_angle),
                int(shape.segments),
            )
        else:
            kind = 5
            params = (
                float(shape.start[0]),
                float(shape.start[1]),
                float(shape.end[0]),
                float(shape.end[1]),
                0,
            )

        self._geometry = load_mesh().build_shape_mesh(
            kind,
            params,
            points=pts_buf,
            point_count=pt_count,
            fill_rgba=self._fill_color,
            stroke_rgba=self._stroke_color,
            stroke_width=self._stroke_width,
            target=self._geometry,
        )
        self._dirty = False
        return self._geometry

    def get_render_bounds(self) -> RectType | None:
        if (
            self.unit is None
            or not self.visible
            or (self._fill_color is None and self._stroke_color is None)
        ):
            return None
        lb = _local_shape_bounds(self._shape, self._stroke_width)
        tf = (
            self.unit.world_transform_lerp()
            if self.use_interpolation and self.unit is not None
            else self.unit.transform.world
        )
        bx, by, bw, bh = lb
        ox, oy = self.pivot
        off_x, off_y = self.offset
        sx, sy = tf.scale
        px = tf.position[0] + off_x
        py = tf.position[1] + off_y
        corners = (
            ((bx - ox) * sx, (by - oy) * sy),
            ((bx + bw - ox) * sx, (by - oy) * sy),
            ((bx + bw - ox) * sx, (by + bh - oy) * sy),
            ((bx - ox) * sx, (by + bh - oy) * sy),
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
        rx = min(xs)
        ry = min(ys)
        return (rx, ry, max(xs) - rx, max(ys) - ry)

    def render_submit(
        self, renderer: Renderer, context: RenderContext | None = None
    ) -> None:
        if self.unit is None or not self.visible:
            return
        geom = self._ensure_geometry()
        if geom is None or geom.vertex_count == 0:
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
        pos = (tf.position[0] + self.offset[0], tf.position[1] + self.offset[1])
        renderer.render_mesh(
            geom,
            pass_name=pass_name,
            pos=pos,
            origin=self.pivot,
            scale=tf.scale,
            rotation=tf.rotation,
            tint=(255, 255, 255, 255),
            texture=None,
            z=z,
            layer=layer,
            state_id=state_id,
            y_sort=y_sort,
            y_sort_origin=y_sort_origin,
            screen_space=screen_space,
        )
