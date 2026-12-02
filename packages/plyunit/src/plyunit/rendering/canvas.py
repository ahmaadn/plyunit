"""Raylib 2D drawing canvas (primitives, text, textures, render textures).

Provides immediate-mode primitives, GPU state modes (scissor/blend/shader/
texture), stencil mask entry points, streaming-texture helpers, batched draws,
and primitive baking to ``Texture2D``, exposed both as module-level functions
and via the :class:`Canvas2D` surface class.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Any, TypeIs, cast

import raylib as rl
from raylib.enums import TextureFilter

from plyunit.core.types import ColorType, NPatchInfo, RectType, Vec2Type
from plyunit.handler import Font, Image, RenderTexture, Shader, Texture2D
from plyunit.utils.text import bstr

from .gl_ffi import ctype_of
from .stencil import (
    begin_stencil_mask,
    end_stencil_mask,
    end_stencil_mask_inverse,
    end_stencil_mode,
    init_stencil,
)
from .streaming_texture import (
    create_streaming_texture,
    destroy_streaming_texture,
    init_streaming,
)

__all__ = (
    "Canvas2D",
    "begin_blend_mode",
    "begin_scissor_mode",
    "begin_shader_mode",
    "begin_stencil_mask",
    "begin_texture_mode",
    "clear_background",
    "color",
    "create_circle",
    "create_circles",
    "create_line",
    "create_lines",
    "create_poly",
    "create_polys",
    "create_rect",
    "create_rects",
    "create_streaming_texture",
    "create_triangle",
    "create_triangles",
    "destroy_streaming_texture",
    "draw_circle",
    "draw_circle_batch",
    "draw_ellipse",
    "draw_line",
    "draw_line_batch",
    "draw_pixel",
    "draw_poly",
    "draw_rectangle",
    "draw_rectangle_batch",
    "draw_ring",
    "draw_text",
    "draw_texture",
    "draw_texture_region",
    "draw_triangle",
    "draw_triangle_batch",
    "end_blend_mode",
    "end_scissor_mode",
    "end_shader_mode",
    "end_stencil_mask",
    "end_stencil_mask_inverse",
    "end_stencil_mode",
    "end_texture_mode",
    "gen_mipmaps",
    "init_stencil",
    "init_streaming",
    "load_render_texture",
    "rgb",
    "rgba",
    "set_texture_filter",
    "to_color",
    "to_rect",
    "to_vec2",
    "unload_render_texture",
)


type Vec2Like = rl.Vector2 | Vec2Type
type RectLike = rl.Rectangle | RectType
type ColorLike = rl.Color | ColorType

# Cache ctype identities for O(1) native checks (tuple/list short-circuit first).
_VEC2_T = rl.ffi.typeof("struct Vector2")
_COLOR_T = rl.ffi.typeof("struct Color")
_RECT_T = rl.ffi.typeof("struct Rectangle")

_BLACK: ColorType = (0, 0, 0, 255)


def _ptr(value: Any) -> Any:
    """Return a cffi pointer to a struct value (pass-through if already a pointer)."""
    try:
        return rl.ffi.addressof(value)
    except (AttributeError, TypeError):
        return value


def is_vec2(value: object) -> TypeIs[rl.Vector2]:
    """Check whether the value is a native/duck-typed Vector2 (not a sequence)."""
    t = type(value)
    if t is tuple or t is list:
        return False
    try:
        return ctype_of(value) is _VEC2_T
    except TypeError:
        return (
            getattr(value, "x", None) is not None
            and getattr(value, "y", None) is not None
        )


def is_color(value: object) -> TypeIs[rl.Color]:
    """Check whether the value is a native/duck-typed Color (not a sequence)."""
    t = type(value)
    if t is tuple or t is list:
        return False
    try:
        return ctype_of(value) is _COLOR_T
    except TypeError:
        return (
            getattr(value, "r", None) is not None
            and getattr(value, "g", None) is not None
            and getattr(value, "b", None) is not None
            and getattr(value, "a", None) is not None
        )


def is_rect(value: object) -> TypeIs[rl.Rectangle]:
    """Check whether the value is a native/duck-typed Rectangle (not a sequence)."""
    t = type(value)
    if t is tuple or t is list:
        return False
    try:
        return ctype_of(value) is _RECT_T
    except TypeError:
        return (
            getattr(value, "x", None) is not None
            and getattr(value, "y", None) is not None
            and getattr(value, "width", None) is not None
            and getattr(value, "height", None) is not None
        )


def to_vec2(v: Vec2Like) -> Vec2Type:
    """Normalize a Vector2 or ``(x, y)`` sequence to a ``(x, y)`` float tuple."""
    t = type(v)
    if t is tuple or t is list:
        seq = cast(Vec2Type, v)
        try:
            return (float(seq[0]), float(seq[1]))
        except (IndexError, TypeError, ValueError) as exc:
            raise TypeError(
                f"Invalid Vector2 input: {v}. Expected raylib.Vector2 or (x, y)"
            ) from exc
    if is_vec2(v):
        vec = cast("rl.Vector2", v)
        return (float(vec.x), float(vec.y))
    try:
        seq = cast(Vec2Type, v)
        return (float(seq[0]), float(seq[1]))
    except (TypeError, IndexError, ValueError) as exc:
        raise TypeError(
            f"Invalid Vector2 input: {v}. Expected raylib.Vector2 or (x, y)"
        ) from exc


def to_rect(r: RectLike) -> RectType:
    """Normalize a Rectangle or ``(x, y, w, h)`` sequence to a 4-float tuple."""
    t = type(r)
    if t is tuple or t is list:
        seq = cast(RectType, r)
        try:
            return (float(seq[0]), float(seq[1]), float(seq[2]), float(seq[3]))
        except (IndexError, TypeError, ValueError) as exc:
            raise TypeError(
                f"Invalid Rectangle input: {r}. "
                "Expected raylib.Rectangle or (x, y, width, height)"
            ) from exc
    if is_rect(r):
        rect = cast("rl.Rectangle", r)
        return (
            float(rect.x),
            float(rect.y),
            float(rect.width),
            float(rect.height),
        )
    try:
        seq = cast(RectType, r)
        return (float(seq[0]), float(seq[1]), float(seq[2]), float(seq[3]))
    except (TypeError, IndexError, ValueError) as exc:
        raise TypeError(
            f"Invalid Rectangle input: {r}. "
            "Expected raylib.Rectangle or (x, y, width, height)"
        ) from exc


def _color_key(c: ColorLike) -> ColorType:
    """Normalize a Color struct or (r, g, b, [a]) sequence to a 4-int tuple."""
    if (
        type(c) is tuple
        and len(c) == 4
        and type(c[0]) is int
        and type(c[1]) is int
        and type(c[2]) is int
        and type(c[3]) is int
    ):
        return c
    if is_color(c):
        col = cast("rl.Color", c)
        return (int(col.r), int(col.g), int(col.b), int(col.a))
    try:
        seq = cast(ColorType, c)
        r, g, b = int(seq[0]), int(seq[1]), int(seq[2])
        a = int(seq[3]) if len(seq) > 3 else 255
        return (r, g, b, a)
    except (TypeError, IndexError, ValueError) as exc:
        raise TypeError(
            f"Color must be raylib.Color or (r, g, b, [a]) sequence, got: {c}"
        ) from exc


def to_color(c: ColorLike | None = None, default: ColorLike = _BLACK) -> ColorType:
    """Normalize a color value to an ``(r, g, b, a)`` tuple for CFFI.

    Falls back to ``default`` (default: ``(0, 0, 0, 255)``) if ``c`` is None or invalid.
    """
    target = default if c is None else c
    try:
        return _color_key(target)
    except TypeError:
        try:
            return _color_key(default)
        except TypeError:
            return _BLACK


def color(c: ColorLike) -> ColorType:
    """Alias for :func:`to_color`."""
    return to_color(c)


def rgb(r: int, g: int, b: int) -> ColorType:
    """Create an ``(r, g, b, 255)`` color tuple."""
    return (int(r), int(g), int(b), 255)


def rgba(r: int, g: int, b: int, a: int) -> ColorType:
    """Create an ``(r, g, b, a)`` color tuple."""
    return (int(r), int(g), int(b), int(a))


def _apply_transform(
    origin_val: Vec2Like | None, rotation: float, default_pivot: Vec2Type
) -> bool:
    """Push a matrix transform (origin + rotation); return True if pushed."""
    if rotation != 0.0 or origin_val is not None:
        rl.rlPushMatrix()
        px, py = to_vec2(origin_val) if origin_val is not None else default_pivot
        rl.rlTranslatef(px, py, 0.0)
        rl.rlRotatef(rotation, 0.0, 0.0, 1.0)
        rl.rlTranslatef(-px, -py, 0.0)
        return True
    return False


def _xy(v: Vec2Like) -> Vec2Type:
    """Get (x, y) from a Vector2/cdata or sequence without allocating a struct."""
    if is_vec2(v):
        vec = cast("rl.Vector2", v)
        return (vec.x, vec.y)
    seq = cast(Vec2Type, v)
    return (seq[0], seq[1])


def draw_pixel(*, pos: Vec2Like = (0, 0), color: ColorLike | None = None) -> None:
    """Wrap DrawPixelV."""
    rl.DrawPixelV(to_vec2(pos), to_color(color))


def draw_line(
    *,
    start: Vec2Like = (0, 0),
    end: Vec2Like = (0, 0),
    color: ColorLike | None = None,
    thickness: float = 1.0,
    bezier: bool = False,
    origin: Vec2Like | None = None,
    rotation: float = 0.0,
) -> None:
    """Wrap the DrawLine functions (thickness, bezier, rotation)."""
    col = to_color(color)
    start_v = to_vec2(start)
    end_v = to_vec2(end)
    if thickness == 1.0 and not bezier and origin is None and rotation == 0.0:
        rl.DrawLineV(start_v, end_v, col)
        return
    use_transform = False
    if rotation != 0.0 or origin is not None:
        use_transform = _apply_transform(origin, rotation, start_v)
    if bezier:
        rl.DrawLineBezier(start_v, end_v, thickness, col)
    else:
        rl.DrawLineEx(start_v, end_v, thickness, col)
    if use_transform:
        rl.rlPopMatrix()


def draw_circle(
    *,
    center: Vec2Like = (0, 0),
    radius: float = 10.0,
    color: ColorLike | None = None,
    border_color: ColorLike | None = None,
    outline_only: bool = False,
    thickness: float = 1.0,
    gradient_outer: ColorLike | None = None,
    sector_angles: tuple[float, float] | None = None,
    segments: int = 36,
    origin: Vec2Type | None = None,
    rotation: float = 0.0,
) -> None:
    """Wrap the DrawCircle functions (border, sector, gradient, transform)."""
    center_v = to_vec2(center)
    col = to_color(color)
    b_col = to_color(border_color) if border_color is not None else None
    g_outer = to_color(gradient_outer) if gradient_outer is not None else None

    # Hot path: filled circle, no extras
    if (
        b_col is None
        and not outline_only
        and origin is None
        and rotation == 0.0
        and sector_angles is None
        and g_outer is None
    ):
        rl.DrawCircleV(center_v, radius, col)
        return

    use_transform = False
    if rotation != 0.0 or origin is not None:
        use_transform = _apply_transform(origin, rotation, center_v)

    if not outline_only:
        if sector_angles is not None:
            rl.DrawCircleSector(
                center_v, radius, sector_angles[0], sector_angles[1], segments, col
            )
        elif g_outer is not None:
            rl.DrawCircleGradient(center_v, radius, col, g_outer)
        else:
            rl.DrawCircleV(center_v, radius, col)

    if b_col is not None or outline_only:
        border = b_col if b_col is not None else col
        if thickness > 1.0:
            # Thick borders are drawn inward using a ring.
            inner_radius = max(0.0, radius - thickness)
            start_angle, end_angle = (
                sector_angles if sector_angles is not None else (0.0, 360.0)
            )
            rl.DrawRing(
                center_v,
                inner_radius,
                radius,
                start_angle,
                end_angle,
                segments,
                border,
            )
        elif sector_angles is not None:
            rl.DrawCircleSectorLines(
                center_v, radius, sector_angles[0], sector_angles[1], segments, border
            )
        else:
            rl.DrawCircleLinesV(center_v, radius, border)

    if use_transform:
        rl.rlPopMatrix()


def draw_ellipse(
    *,
    center: Vec2Like = (0, 0),
    radius_h: float = 10.0,
    radius_v: float = 10.0,
    color: ColorLike | None = None,
    outline_only: bool = False,
) -> None:
    """Wrap the DrawEllipse functions (filled or outline).

    The center stays fractional: the integer ``DrawEllipse`` overload
    truncates it, which makes an interpolated node visibly stutter against
    its float-positioned siblings.
    """
    center_v = to_vec2(center)
    col = to_color(color)
    if outline_only:
        rl.DrawEllipseLinesV(center_v, radius_h, radius_v, col)
    else:
        rl.DrawEllipseV(center_v, radius_h, radius_v, col)


def draw_ring(
    *,
    center: Vec2Like = (0, 0),
    inner_radius: float = 5.0,
    outer_radius: float = 10.0,
    start_angle: float = 0.0,
    end_angle: float = 360.0,
    segments: int = 36,
    color: ColorLike | None = None,
    outline_only: bool = False,
) -> None:
    """Wrap the DrawRing functions (filled or outline)."""
    center_v = to_vec2(center)
    col = to_color(color)
    if outline_only:
        rl.DrawRingLines(
            center_v, inner_radius, outer_radius, start_angle, end_angle, segments, col
        )
    else:
        rl.DrawRing(
            center_v, inner_radius, outer_radius, start_angle, end_angle, segments, col
        )


def _draw_advanced_rect(
    rect: RectType,
    color: ColorType,
    outline: bool,
    thick: float,
    roundness: float,
    segments: int,
    tl: bool,
    tr: bool,
    bl: bool,
    br: bool,
) -> None:
    """Draw a rectangle honoring roundness, per-corner flags, outline, and thickness."""
    rx, ry, w, h = rect

    if roundness <= 0 or (not tl and not tr and not bl and not br):
        if outline:
            if thick > 1.0:
                rl.DrawRectangleLinesEx(rect, thick, color)
            else:
                rl.DrawRectangleLines(int(rx), int(ry), int(w), int(h), color)
        else:
            rl.DrawRectangleRec(rect, color)
        return

    if tl and tr and bl and br:
        if outline:
            if roundness > 0:
                rl.DrawRectangleRoundedLinesEx(rect, roundness, segments, thick, color)
        else:
            rl.DrawRectangleRounded(rect, roundness, segments, color)
        return

    radius = (min(w, h) / 2.0) * roundness

    if not outline:
        rl.DrawRectangleRounded(rect, roundness, segments, color)
        if not tl:
            rl.DrawRectangle(int(rx), int(ry), int(radius), int(radius), color)
        if not tr:
            rl.DrawRectangle(
                int(rx + w - radius),
                int(ry),
                int(radius),
                int(radius),
                color,
            )
        if not bl:
            rl.DrawRectangle(
                int(rx),
                int(ry + h - radius),
                int(radius),
                int(radius),
                color,
            )
        if not br:
            rl.DrawRectangle(
                int(rx + w - radius),
                int(ry + h - radius),
                int(radius),
                int(radius),
                color,
            )
    else:
        # Top
        x1 = rx + (radius if tl else 0)
        x2 = rx + w - (radius if tr else 0)
        rl.DrawLineEx((x1, ry + thick / 2.0), (x2, ry + thick / 2.0), thick, color)

        # Bottom
        x1 = rx + (radius if bl else 0)
        x2 = rx + w - (radius if br else 0)
        rl.DrawLineEx(
            (x1, ry + h - thick / 2.0),
            (x2, ry + h - thick / 2.0),
            thick,
            color,
        )

        # Left
        y1 = ry + (radius if tl else 0)
        y2 = ry + h - (radius if bl else 0)
        rl.DrawLineEx((rx + thick / 2.0, y1), (rx + thick / 2.0, y2), thick, color)

        # Right
        y1 = ry + (radius if tr else 0)
        y2 = ry + h - (radius if br else 0)
        rl.DrawLineEx(
            (rx + w - thick / 2.0, y1),
            (rx + w - thick / 2.0, y2),
            thick,
            color,
        )

        # Corners
        inner_r = max(0.0, radius - thick)
        if tl:
            rl.DrawRing(
                (rx + radius, ry + radius),
                inner_r,
                radius,
                180,
                270,
                segments,
                color,
            )
        if tr:
            rl.DrawRing(
                (rx + w - radius, ry + radius),
                inner_r,
                radius,
                270,
                360,
                segments,
                color,
            )
        if bl:
            rl.DrawRing(
                (rx + radius, ry + h - radius),
                inner_r,
                radius,
                90,
                180,
                segments,
                color,
            )
        if br:
            rl.DrawRing(
                (rx + w - radius, ry + h - radius),
                inner_r,
                radius,
                0,
                90,
                segments,
                color,
            )


def draw_rectangle(
    *,
    rect: RectLike = (0, 0, 10, 10),
    color: ColorLike | None = None,
    border_color: ColorLike | None = None,
    outline_only: bool = False,
    thickness: float = 1.0,
    roundness: float = 0.0,
    segments: int = 10,
    origin: Vec2Like | None = None,
    rotation: float = 0.0,
    gradient_v: tuple[ColorLike, ColorLike] | None = None,
    gradient_h: tuple[ColorLike, ColorLike] | None = None,
    gradient_ex: tuple[ColorLike, ColorLike, ColorLike, ColorLike] | None = None,
    round_tl: bool = True,
    round_tr: bool = True,
    round_bl: bool = True,
    round_br: bool = True,
) -> None:
    """Wrap DrawRectangle (rotation, corners, gradients)."""
    rect_t = to_rect(rect)
    col = to_color(color) if color is not None else None
    b_col = to_color(border_color) if border_color is not None else None

    # Hot path: solid fill, no extras — pass tuple directly
    if (
        b_col is None
        and not outline_only
        and thickness == 1.0
        and roundness == 0.0
        and origin is None
        and rotation == 0.0
        and gradient_v is None
        and gradient_h is None
        and gradient_ex is None
        and round_tl
        and round_tr
        and round_bl
        and round_br
    ):
        rl.DrawRectangleRec(rect_t, _BLACK if col is None else col)
        return

    if col is None and b_col is None:
        col = _BLACK

    fill_color = _BLACK if col is None else col
    use_transform = rotation != 0.0 or origin is not None

    if use_transform:
        rx, ry, rw, rh = rect_t
        rl.rlPushMatrix()
        rl.rlTranslatef(rx, ry, 0.0)
        rl.rlRotatef(rotation, 0.0, 0.0, 1.0)
        ox, oy = to_vec2(origin) if origin is not None else (0.0, 0.0)
        rl.rlTranslatef(-ox, -oy, 0.0)
        draw_rect: RectType = (0.0, 0.0, rw, rh)
    else:
        draw_rect = rect_t

    dx, dy, dw, dh = draw_rect
    if (
        col is not None or gradient_v or gradient_h or gradient_ex
    ) and not outline_only:
        if gradient_v:
            rl.DrawRectangleGradientV(
                int(dx),
                int(dy),
                int(dw),
                int(dh),
                to_color(gradient_v[0]),
                to_color(gradient_v[1]),
            )
        elif gradient_h:
            rl.DrawRectangleGradientH(
                int(dx),
                int(dy),
                int(dw),
                int(dh),
                to_color(gradient_h[0]),
                to_color(gradient_h[1]),
            )
        elif gradient_ex:
            rl.DrawRectangleGradientEx(
                draw_rect,
                to_color(gradient_ex[0]),
                to_color(gradient_ex[1]),
                to_color(gradient_ex[2]),
                to_color(gradient_ex[3]),
            )
        elif (
            roundness <= 0
            and round_tl
            and round_tr
            and round_bl
            and round_br
            and b_col is None
        ):
            rl.DrawRectangleRec(draw_rect, fill_color)
        else:
            _draw_advanced_rect(
                draw_rect,
                fill_color,
                False,
                thickness,
                roundness,
                segments,
                round_tl,
                round_tr,
                round_bl,
                round_br,
            )

    if b_col is not None or outline_only:
        border = b_col if b_col is not None else col if col is not None else _BLACK
        _draw_advanced_rect(
            draw_rect,
            border,
            True,
            thickness,
            roundness,
            segments,
            round_tl,
            round_tr,
            round_bl,
            round_br,
        )

    if use_transform:
        rl.rlPopMatrix()


def _draw_triangle_gradient(
    v1: Vec2Type,
    v2: Vec2Type,
    v3: Vec2Type,
    c1: ColorType,
    c2: ColorType,
    c3: ColorType,
) -> None:
    """Approx per-vertex gradient as three half-color sub-triangles (no rlgl)."""
    mid = ((v1[0] + v2[0] + v3[0]) / 3.0, (v1[1] + v2[1] + v3[1]) / 3.0)

    def _avg(a: ColorType, b: ColorType) -> ColorType:
        return (
            (a[0] + b[0]) // 2,
            (a[1] + b[1]) // 2,
            (a[2] + b[2]) // 2,
            (a[3] + b[3]) // 2,
        )

    rl.DrawTriangle(v1, v2, mid, _avg(c1, c2))
    rl.DrawTriangle(v2, v3, mid, _avg(c2, c3))
    rl.DrawTriangle(v3, v1, mid, _avg(c3, c1))


def draw_triangle(
    *,
    v1: Vec2Like = (0, 0),
    v2: Vec2Like = (0, 0),
    v3: Vec2Like = (0, 0),
    color: ColorLike | None = None,
    border_color: ColorLike | None = None,
    outline_only: bool = False,
    thickness: float = 1.0,
    origin: Vec2Type | None = None,
    rotation: float = 0.0,
    gradient: tuple[ColorLike, ColorLike, ColorLike] | None = None,
) -> None:
    """Wrap DrawTriangle and DrawTriangleLines."""
    p1 = to_vec2(v1)
    p2 = to_vec2(v2)
    p3 = to_vec2(v3)
    col = to_color(color) if color is not None else None
    b_col = to_color(border_color) if border_color is not None else None

    if (
        b_col is None
        and not outline_only
        and gradient is None
        and origin is None
        and rotation == 0.0
    ):
        rl.DrawTriangle(p1, p2, p3, _BLACK if col is None else col)
        return

    if col is None and b_col is None and gradient is None:
        col = _BLACK

    use_transform = False
    if rotation != 0.0 or origin is not None:
        centroid = ((p1[0] + p2[0] + p3[0]) / 3.0, (p1[1] + p2[1] + p3[1]) / 3.0)
        use_transform = _apply_transform(origin, rotation, centroid)

    if (col is not None or gradient is not None) and not outline_only:
        if gradient is not None:
            _draw_triangle_gradient(
                p1,
                p2,
                p3,
                to_color(gradient[0]),
                to_color(gradient[1]),
                to_color(gradient[2]),
            )
        else:
            rl.DrawTriangle(p1, p2, p3, col if col is not None else _BLACK)

    if b_col is not None or outline_only:
        border = b_col if b_col is not None else col if col is not None else _BLACK
        if thickness > 1.0:
            rl.DrawLineEx(p1, p2, thickness, border)
            rl.DrawLineEx(p2, p3, thickness, border)
            rl.DrawLineEx(p3, p1, thickness, border)
            rl.DrawCircleV(p1, thickness / 2.0, border)
            rl.DrawCircleV(p2, thickness / 2.0, border)
            rl.DrawCircleV(p3, thickness / 2.0, border)
        else:
            rl.DrawTriangleLines(p1, p2, p3, border)

    if use_transform:
        rl.rlPopMatrix()


def draw_poly(
    *,
    center: Vec2Like = (0, 0),
    sides: int = 3,
    radius: float = 10.0,
    rotation: float = 0.0,
    color: ColorLike | None = None,
    border_color: ColorLike | None = None,
    outline_only: bool = False,
    thickness: float = 1.0,
    origin: Vec2Type | None = None,
) -> None:
    """Wrap the DrawPoly functions (fill, outline, thickness)."""
    center_v = to_vec2(center)
    col = to_color(color) if color is not None else None
    b_col = to_color(border_color) if border_color is not None else None

    if col is None and b_col is None:
        col = _BLACK

    use_transform = False
    if origin is not None:
        use_transform = _apply_transform(origin, 0.0, center_v)

    if col is not None and not outline_only:
        rl.DrawPoly(center_v, sides, radius, rotation, col)

    if b_col is not None or outline_only:
        border = b_col if b_col is not None else col if col is not None else _BLACK
        if thickness > 1.0:
            rl.DrawPolyLinesEx(center_v, sides, radius, rotation, thickness, border)
        else:
            rl.DrawPolyLines(center_v, sides, radius, rotation, border)

    if use_transform:
        rl.rlPopMatrix()


def _rect_values(rect: RectLike) -> RectType:
    """Read signed pixel bounds from a tuple or backend rectangle."""
    if is_rect(rect):
        return rect.x, rect.y, rect.width, rect.height
    seq = cast(RectType, rect)
    return seq[0], seq[1], seq[2], seq[3]


def draw_texture(
    *,
    texture: Texture2D | None = None,
    pos: Vec2Like = (0, 0),
    tint: ColorLike | None = None,
    rotation: float = 0.0,
    scale: float = 1.0,
    source: RectLike | None = None,
    dest: RectLike | None = None,
    origin: Vec2Like = (0, 0),
    npatch_info: NPatchInfo | None = None,
) -> None:
    """Wrap the DrawTexture functions (region, rotation, scale, n-patch)."""
    if texture is None:
        return

    raw = texture.raw_texture
    col = rl.WHITE if tint is None else to_color(tint)
    px, py = _xy(pos)

    if npatch_info is not None:
        area = dest if dest is not None else (px, py, texture.width, texture.height)
        layouts = {
            "nine_patch": rl.NPATCH_NINE_PATCH,
            "three_patch_vertical": rl.NPATCH_THREE_PATCH_VERTICAL,
            "three_patch_horizontal": rl.NPATCH_THREE_PATCH_HORIZONTAL,
        }
        patch = (
            to_rect(npatch_info.source),
            npatch_info.left,
            npatch_info.top,
            npatch_info.right,
            npatch_info.bottom,
            layouts[npatch_info.layout],
        )
        rl.DrawTextureNPatch(raw, patch, to_rect(area), to_vec2(origin), rotation, col)
        return

    full_source = (0.0, 0.0, float(texture.width), float(texture.height))
    if source is None and (
        dest is not None or texture.source_rect != full_source or _xy(origin) != (0, 0)
    ):
        source = texture.source_rect

    if source is not None:
        sx, sy, sw, sh = _rect_values(source)
        # Signed source sizes encode UV direction, not destination dimensions.
        if sw < 0:
            sx += sw
        if sh < 0:
            sy += sh
        target = (
            dest if dest is not None else (px, py, abs(sw) * scale, abs(sh) * scale)
        )
        rl.DrawTexturePro(
            raw,
            (float(sx), float(sy), float(sw), float(sh)),
            to_rect(target),
            to_vec2(origin),
            rotation,
            col,
        )
        return

    if rotation != 0.0 or scale != 1.0:
        rl.DrawTextureEx(raw, to_vec2(pos), rotation, scale, col)
    else:
        rl.DrawTextureV(raw, to_vec2(pos), col)


def begin_scissor_mode(x: int, y: int, width: int, height: int) -> None:
    """Begin scissor clipping in screen coordinates (with bounds clamping)."""
    ww = rl.GetScreenWidth()
    wh = rl.GetScreenHeight()

    cx = max(0, x)
    cy = max(0, y)
    cw = min(x + width, ww) - cx
    ch = min(y + height, wh) - cy

    if cw > 0 and ch > 0:
        rl.BeginScissorMode(cx, cy, cw, ch)
    else:
        rl.BeginScissorMode(0, 0, 0, 0)


def end_scissor_mode() -> None:
    """End scissor clipping."""
    rl.EndScissorMode()


def begin_blend_mode(mode: int) -> None:
    """Begin blend mode. Use the BlendMode enum."""
    rl.BeginBlendMode(mode)


def end_blend_mode() -> None:
    """End blend mode."""
    rl.EndBlendMode()


def begin_shader_mode(shader: Shader) -> None:
    """Begin drawing with a live concrete shader handle.

    Raises:
        ValueError: If the shader has been released.
    """
    raw = shader.raw_shader
    if not shader._valid or raw is None:
        raise ValueError("shader handle has been released")
    rl.BeginShaderMode(raw)


def end_shader_mode() -> None:
    """End shader mode."""
    rl.EndShaderMode()


def begin_texture_mode(target: RenderTexture) -> None:
    """Begin drawing to a render texture."""
    rl.BeginTextureMode(target.raw_render_texture)


def end_texture_mode() -> None:
    """End drawing to a render texture."""
    rl.EndTextureMode()


def load_render_texture(width: int, height: int) -> RenderTexture:
    """Load an empty render texture sized ``(width, height)``."""
    return RenderTexture(rl.LoadRenderTexture(width, height))


def unload_render_texture(target: RenderTexture) -> None:
    """Remove the render texture from the GPU."""
    rl.UnloadRenderTexture(target.raw_render_texture)


def draw_texture_region(
    texture: Texture2D,
    source: RectType,
    dest: RectType,
) -> None:
    """Draw the ``source`` region of ``texture`` to ``dest`` (no rotation)."""
    draw_texture(texture=texture, source=source, dest=dest)


def _raw_texture_of(target: RenderTexture | Texture2D) -> rl.Texture:
    """Return the raw raylib texture of a texture or render-texture handle."""
    if isinstance(target, RenderTexture):
        return target.raw_render_texture.texture
    return target.raw_texture


def gen_mipmaps(target: RenderTexture | Texture2D) -> None:
    """Generate mipmaps for the ``target`` texture."""
    rl.GenTextureMipmaps(_ptr(_raw_texture_of(target)))


def set_texture_filter(
    target: RenderTexture | Texture2D,
    filter_mode: TextureFilter | int = TextureFilter.TEXTURE_FILTER_TRILINEAR,
) -> None:
    """Apply a raylib ``TextureFilter`` mode to a texture or render target.

    Args:
        target: Texture or render target whose sampling state changes.
        filter_mode: Raylib ``TextureFilter`` enum or ``TEXTURE_FILTER_*`` int.

    Raises:
        ValueError: If the mode is not a valid raylib ``TextureFilter``.
    """
    if isinstance(filter_mode, bool) or not isinstance(filter_mode, int):
        raise ValueError("filter_mode must be a TextureFilter")
    try:
        mode = TextureFilter(filter_mode)
    except ValueError:
        raise ValueError(f"Unknown texture filter: {filter_mode!r}") from None
    rl.SetTextureFilter(_raw_texture_of(target), int(mode))


def _codepoints_buffer(codepoints: Sequence[int]) -> object:
    """Convert a sequence of codepoints to a cffi ``int[]`` unless already cdata."""
    if isinstance(codepoints, (list, tuple)):
        return rl.ffi.new("int[]", list(codepoints))
    try:
        ctype_of(codepoints)
        return codepoints
    except TypeError:
        return rl.ffi.new("int[]", list(codepoints))


def draw_text(
    *,
    text: str = "",
    pos: Vec2Like = (0, 0),
    font_size: float = 20,
    color: ColorLike | None = None,
    font: Font | None = None,
    spacing: float | None = None,
    origin: Vec2Type | None = None,
    rotation: float = 0.0,
    codepoint: int | None = None,
    codepoints: Sequence[int] | None = None,
) -> None:
    """Wrap the DrawText functions (font, spacing, rotation, codepoints)."""
    col = _BLACK if color is None else to_color(color)
    fnt = rl.GetFontDefault() if font is None else font._resource()
    pos_v = to_vec2(pos)

    if codepoint is not None and fnt:
        rl.DrawTextCodepoint(fnt, codepoint, pos_v, font_size, col)
        return

    if codepoints is not None and fnt:
        sp = 1.0 if spacing is None else spacing
        rl.DrawTextCodepoints(
            fnt,
            _codepoints_buffer(codepoints),
            len(codepoints),
            pos_v,
            font_size,
            sp,
            col,
        )
        return

    sp = (font_size / 10.0) if spacing is None else spacing
    encoded = bstr(text)
    if origin is not None or rotation != 0.0:
        rl.DrawTextPro(
            fnt,
            encoded,
            pos_v,
            to_vec2(origin if origin is not None else (0, 0)),
            rotation,
            font_size,
            sp,
            col,
        )
    else:
        rl.DrawTextEx(fnt, encoded, pos_v, font_size, sp, col)


def _batch_len(*seqs: object) -> int:
    """Parallel length of batch sequences; 0 if any is empty."""
    n: int | None = None
    for s in seqs:
        if s is None:
            return 0
        try:
            length = len(s)  # type: ignore[arg-type]
        except TypeError:
            return 0
        if length <= 0:
            return 0
        n = length if n is None else min(n, length)
    return 0 if n is None else n


def draw_rectangle_batch(
    *,
    rects: Sequence[RectLike] | None = None,
    colors: Sequence[ColorLike] | None = None,
) -> None:
    """Batch draw many rectangles; tuples/natives are passed directly to raylib."""
    count = _batch_len(rects, colors)
    if count <= 0:
        return
    assert rects is not None and colors is not None
    draw_fn = rl.DrawRectangleRec
    for i in range(count):
        draw_fn(rects[i], colors[i])


def draw_circle_batch(
    *,
    centers: Sequence[Vec2Type] | None = None,
    radii: Sequence[float] | None = None,
    colors: Sequence[ColorLike] | None = None,
) -> None:
    """Batch draw many circles; tuples/natives are passed directly to raylib."""
    count = _batch_len(centers, radii, colors)
    if count <= 0:
        return
    assert centers is not None and radii is not None and colors is not None
    draw_fn = rl.DrawCircleV
    for i in range(count):
        draw_fn(centers[i], float(radii[i]), colors[i])


def draw_line_batch(
    *,
    starts: Sequence[Vec2Type] | None = None,
    ends: Sequence[Vec2Type] | None = None,
    colors: Sequence[ColorLike] | None = None,
) -> None:
    """Batch draw many lines; tuples/natives are passed directly to raylib."""
    count = _batch_len(starts, ends, colors)
    if count <= 0:
        return
    assert starts is not None and ends is not None and colors is not None
    draw_fn = rl.DrawLineV
    for i in range(count):
        draw_fn(starts[i], ends[i], colors[i])


def draw_triangle_batch(
    *,
    v1s: Sequence[Vec2Type] | None = None,
    v2s: Sequence[Vec2Type] | None = None,
    v3s: Sequence[Vec2Type] | None = None,
    colors: Sequence[ColorLike] | None = None,
) -> None:
    """Batch draw many triangles; tuples/natives are passed directly to raylib."""
    count = _batch_len(v1s, v2s, v3s, colors)
    if count <= 0:
        return
    assert (
        v1s is not None and v2s is not None and v3s is not None and colors is not None
    )
    draw_fn = rl.DrawTriangle
    for i in range(count):
        draw_fn(v1s[i], v2s[i], v3s[i], colors[i])


def _bake_to_texture(
    width: float, height: float, draw: Callable[[], None]
) -> Texture2D:
    """Bake drawing commands into a standalone GPU ``Texture2D``.

    The primitive is drawn once into a transparent render texture sized
    ``(width, height)``, read back to a CPU image, flipped vertically
    (render texture pixel rows are stored upside down — the OpenGL FBO
    convention), then re-uploaded as a standalone texture independent of
    the render texture's lifetime. The result is compatible with
    ``Assets.store_texture`` and ``build_texture_atlas``.

    Args:
        width: Texture width (rounded up, minimum 1).
        height: Texture height (rounded up, minimum 1).
        draw: Callback that draws the content to the active render target.

    Returns:
        The baked GPU texture.
    """
    w = max(1, math.ceil(float(width)))
    h = max(1, math.ceil(float(height)))
    target = load_render_texture(w, h)
    try:
        begin_texture_mode(target)
        try:
            rl.ClearBackground(rl.BLANK)
            draw()
        finally:
            end_texture_mode()
        image = Image(rl.LoadImageFromTexture(target.texture.raw_texture))
        try:
            rl.ImageFlipVertical(_ptr(image.raw_image))
            return Texture2D.from_raw(rl.LoadTextureFromImage(image.raw_image))
        finally:
            rl.UnloadImage(image.raw_image)
    finally:
        unload_render_texture(target)


def create_rect(
    *,
    rect: RectLike = (0, 0, 10, 10),
    color: ColorLike | None = None,
    border_color: ColorLike | None = None,
    outline_only: bool = False,
    thickness: float = 1.0,
    roundness: float = 0.0,
    segments: int = 10,
    gradient_v: tuple[ColorLike, ColorLike] | None = None,
    gradient_h: tuple[ColorLike, ColorLike] | None = None,
    gradient_ex: tuple[ColorLike, ColorLike, ColorLike, ColorLike] | None = None,
    round_tl: bool = True,
    round_tr: bool = True,
    round_bl: bool = True,
    round_br: bool = True,
) -> Texture2D:
    """Create a ``Texture2D`` from a single rectangle (drawn from origin 0,0).

    The ``(x, y)`` offset of ``rect`` is ignored — the texture is sized
    exactly ``(width, height)`` and the primitive is normalized to the
    top-left corner.
    """
    _, _, rw, rh = to_rect(rect)
    w = abs(rw)
    h = abs(rh)

    def _draw() -> None:
        draw_rectangle(
            rect=(0.0, 0.0, w, h),
            color=color,
            border_color=border_color,
            outline_only=outline_only,
            thickness=thickness,
            roundness=roundness,
            segments=segments,
            gradient_v=gradient_v,
            gradient_h=gradient_h,
            gradient_ex=gradient_ex,
            round_tl=round_tl,
            round_tr=round_tr,
            round_bl=round_bl,
            round_br=round_br,
        )

    return _bake_to_texture(w, h, _draw)


def create_rects(
    *,
    rects: Sequence[RectLike] | None = None,
    colors: Sequence[ColorLike] | None = None,
    border_color: ColorLike | None = None,
    outline_only: bool = False,
    thickness: float = 1.0,
    roundness: float = 0.0,
    segments: int = 10,
    gradient_v: tuple[ColorLike, ColorLike] | None = None,
    gradient_h: tuple[ColorLike, ColorLike] | None = None,
    gradient_ex: tuple[ColorLike, ColorLike, ColorLike, ColorLike] | None = None,
    round_tl: bool = True,
    round_tr: bool = True,
    round_bl: bool = True,
    round_br: bool = True,
) -> list[Texture2D]:
    """Create many rectangle ``Texture2D``s at once (one per rect).

    Style (border, roundness, gradients, etc.) is shared across all rects;
    only ``rects`` and ``colors`` are per-item.
    """
    if not rects:
        return []
    count = len(rects)
    if colors is not None:
        count = min(count, len(colors))
    textures: list[Texture2D] = []
    for i in range(count):
        textures.append(
            create_rect(
                rect=rects[i],
                color=colors[i] if colors is not None else None,
                border_color=border_color,
                outline_only=outline_only,
                thickness=thickness,
                roundness=roundness,
                segments=segments,
                gradient_v=gradient_v,
                gradient_h=gradient_h,
                gradient_ex=gradient_ex,
                round_tl=round_tl,
                round_tr=round_tr,
                round_bl=round_bl,
                round_br=round_br,
            )
        )
    return textures


def create_circle(
    *,
    radius: float = 10.0,
    color: ColorLike | None = None,
    border_color: ColorLike | None = None,
    outline_only: bool = False,
    thickness: float = 1.0,
    gradient_outer: ColorLike | None = None,
    sector_angles: tuple[float, float] | None = None,
    segments: int = 36,
) -> Texture2D:
    """Create a ``Texture2D`` from a single circle (bounding box ``2r x 2r``)."""
    r = float(radius)

    def _draw() -> None:
        draw_circle(
            center=(r, r),
            radius=r,
            color=color,
            border_color=border_color,
            outline_only=outline_only,
            thickness=thickness,
            gradient_outer=gradient_outer,
            sector_angles=sector_angles,
            segments=segments,
        )

    return _bake_to_texture(2.0 * r, 2.0 * r, _draw)


def create_circles(
    *,
    radii: Sequence[float] | None = None,
    colors: Sequence[ColorLike] | None = None,
    border_color: ColorLike | None = None,
    outline_only: bool = False,
    thickness: float = 1.0,
    gradient_outer: ColorLike | None = None,
    sector_angles: tuple[float, float] | None = None,
    segments: int = 36,
) -> list[Texture2D]:
    """Create many circle ``Texture2D``s at once (one per radius)."""
    if not radii:
        return []
    count = len(radii)
    if colors is not None:
        count = min(count, len(colors))
    textures: list[Texture2D] = []
    for i in range(count):
        textures.append(
            create_circle(
                radius=float(radii[i]),
                color=colors[i] if colors is not None else None,
                border_color=border_color,
                outline_only=outline_only,
                thickness=thickness,
                gradient_outer=gradient_outer,
                sector_angles=sector_angles,
                segments=segments,
            )
        )
    return textures


def create_line(
    *,
    start: Vec2Type = (0, 0),
    end: Vec2Type = (0, 0),
    color: ColorLike | None = None,
    thickness: float = 1.0,
    bezier: bool = False,
) -> Texture2D:
    """Create a ``Texture2D`` from a single line (bounding box + thickness/2 margin)."""
    sx, sy = _xy(start)
    ex, ey = _xy(end)
    pad = max(0.0, float(thickness)) / 2.0
    x0 = min(sx, ex) - pad
    y0 = min(sy, ey) - pad
    x1 = max(sx, ex) + pad
    y1 = max(sy, ey) + pad

    def _draw() -> None:
        draw_line(
            start=(sx - x0, sy - y0),
            end=(ex - x0, ey - y0),
            color=color,
            thickness=thickness,
            bezier=bezier,
        )

    return _bake_to_texture(x1 - x0, y1 - y0, _draw)


def create_lines(
    *,
    starts: Sequence[Vec2Type] | None = None,
    ends: Sequence[Vec2Type] | None = None,
    colors: Sequence[ColorLike] | None = None,
    thickness: float = 1.0,
    bezier: bool = False,
) -> list[Texture2D]:
    """Create many line ``Texture2D``s at once (one per point pair)."""
    if starts is None or ends is None:
        return []
    count = min(len(starts), len(ends))
    if count <= 0:
        return []
    if colors is not None:
        count = min(count, len(colors))
    textures: list[Texture2D] = []
    for i in range(count):
        textures.append(
            create_line(
                start=starts[i],
                end=ends[i],
                color=colors[i] if colors is not None else None,
                thickness=thickness,
                bezier=bezier,
            )
        )
    return textures


def create_poly(
    *,
    sides: int = 6,
    radius: float = 10.0,
    rotation: float = 0.0,
    color: ColorLike | None = None,
    border_color: ColorLike | None = None,
    outline_only: bool = False,
    thickness: float = 1.0,
) -> Texture2D:
    """Create a ``Texture2D`` from a single regular polygon with the given radius."""
    radius_f = float(radius)
    pad = thickness / 2.0 if (border_color is not None or outline_only) else 0.0
    diameter = 2.0 * radius_f + 2.0 * pad

    def _draw() -> None:
        draw_poly(
            center=(radius_f + pad, radius_f + pad),
            sides=sides,
            radius=radius_f,
            rotation=rotation,
            color=color,
            border_color=border_color,
            outline_only=outline_only,
            thickness=thickness,
        )

    return _bake_to_texture(diameter, diameter, _draw)


def create_polys(
    *,
    sides: Sequence[int] | None = None,
    radii: Sequence[float] | None = None,
    rotations: Sequence[float] | None = None,
    colors: Sequence[ColorLike] | None = None,
    border_color: ColorLike | None = None,
    outline_only: bool = False,
    thickness: float = 1.0,
) -> list[Texture2D]:
    """Create many polygon ``Texture2D``s at once."""
    if sides is None or radii is None:
        return []
    count = min(len(sides), len(radii))
    if rotations is not None:
        count = min(count, len(rotations))
    if colors is not None:
        count = min(count, len(colors))
    if count <= 0:
        return []

    textures: list[Texture2D] = []
    for i in range(count):
        textures.append(
            create_poly(
                sides=sides[i],
                radius=radii[i],
                rotation=rotations[i] if rotations is not None else 0.0,
                color=colors[i] if colors is not None else None,
                border_color=border_color,
                outline_only=outline_only,
                thickness=thickness,
            )
        )
    return textures


def create_triangle(
    *,
    v1: Vec2Type = (0, 0),
    v2: Vec2Type = (0, 0),
    v3: Vec2Type = (0, 0),
    color: ColorLike | None = None,
    border_color: ColorLike | None = None,
    outline_only: bool = False,
    thickness: float = 1.0,
    gradient: tuple[ColorLike, ColorLike, ColorLike] | None = None,
) -> Texture2D:
    """Create a ``Texture2D`` from a single triangle
    (bounding box of its three vertices)."""
    ax, ay = _xy(v1)
    bx, by = _xy(v2)
    cx, cy = _xy(v3)
    pad = thickness / 2.0 if (border_color is not None or outline_only) else 0.0
    x0 = min(ax, bx, cx) - pad
    y0 = min(ay, by, cy) - pad
    x1 = max(ax, bx, cx) + pad
    y1 = max(ay, by, cy) + pad

    def _draw() -> None:
        draw_triangle(
            v1=(ax - x0, ay - y0),
            v2=(bx - x0, by - y0),
            v3=(cx - x0, cy - y0),
            color=color,
            border_color=border_color,
            outline_only=outline_only,
            thickness=thickness,
            gradient=gradient,
        )

    return _bake_to_texture(x1 - x0, y1 - y0, _draw)


def create_triangles(
    *,
    v1s: Sequence[Vec2Type] | None = None,
    v2s: Sequence[Vec2Type] | None = None,
    v3s: Sequence[Vec2Type] | None = None,
    colors: Sequence[ColorLike] | None = None,
    border_color: ColorLike | None = None,
    outline_only: bool = False,
    thickness: float = 1.0,
    gradient: tuple[ColorLike, ColorLike, ColorLike] | None = None,
) -> list[Texture2D]:
    """Create many triangle ``Texture2D``s at once (one per vertex triple)."""
    if v1s is None or v2s is None or v3s is None:
        return []
    count = min(len(v1s), len(v2s), len(v3s))
    if count <= 0:
        return []
    if colors is not None:
        count = min(count, len(colors))
    textures: list[Texture2D] = []
    for i in range(count):
        textures.append(
            create_triangle(
                v1=v1s[i],
                v2=v2s[i],
                v3=v3s[i],
                color=colors[i] if colors is not None else None,
                border_color=border_color,
                outline_only=outline_only,
                thickness=thickness,
                gradient=gradient,
            )
        )
    return textures


def clear_background(color: ColorType) -> None:
    """Clear the current render target's background with the given color."""
    rl.ClearBackground(color)


class Canvas2D:
    """Concrete raylib 2D drawing surface.

    Every method delegates to the module-level raylib drawing functions, so
    both ``Canvas2D()`` instances and static calls on ``Canvas2D`` share the
    exact same implementation without per-call overhead.
    """

    __slots__ = ()

    begin_blend_mode = staticmethod(begin_blend_mode)
    begin_scissor_mode = staticmethod(begin_scissor_mode)
    begin_shader_mode = staticmethod(begin_shader_mode)
    begin_stencil_mask = staticmethod(begin_stencil_mask)
    begin_texture_mode = staticmethod(begin_texture_mode)
    clear_background = staticmethod(clear_background)
    color = staticmethod(color)
    create_circle = staticmethod(create_circle)
    create_circles = staticmethod(create_circles)
    create_line = staticmethod(create_line)
    create_lines = staticmethod(create_lines)
    create_poly = staticmethod(create_poly)
    create_polys = staticmethod(create_polys)
    create_rect = staticmethod(create_rect)
    create_rects = staticmethod(create_rects)
    create_streaming_texture = staticmethod(create_streaming_texture)
    create_triangle = staticmethod(create_triangle)
    create_triangles = staticmethod(create_triangles)
    destroy_streaming_texture = staticmethod(destroy_streaming_texture)
    draw_circle = staticmethod(draw_circle)
    draw_circle_batch = staticmethod(draw_circle_batch)
    draw_ellipse = staticmethod(draw_ellipse)
    draw_line = staticmethod(draw_line)
    draw_line_batch = staticmethod(draw_line_batch)
    draw_pixel = staticmethod(draw_pixel)
    draw_poly = staticmethod(draw_poly)
    draw_rectangle = staticmethod(draw_rectangle)
    draw_rectangle_batch = staticmethod(draw_rectangle_batch)
    draw_ring = staticmethod(draw_ring)
    draw_text = staticmethod(draw_text)
    draw_texture = staticmethod(draw_texture)
    draw_texture_region = staticmethod(draw_texture_region)
    draw_triangle = staticmethod(draw_triangle)
    draw_triangle_batch = staticmethod(draw_triangle_batch)
    end_blend_mode = staticmethod(end_blend_mode)
    end_scissor_mode = staticmethod(end_scissor_mode)
    end_shader_mode = staticmethod(end_shader_mode)
    end_stencil_mask = staticmethod(end_stencil_mask)
    end_stencil_mask_inverse = staticmethod(end_stencil_mask_inverse)
    end_stencil_mode = staticmethod(end_stencil_mode)
    end_texture_mode = staticmethod(end_texture_mode)
    gen_mipmaps = staticmethod(gen_mipmaps)
    init_stencil = staticmethod(init_stencil)
    init_streaming = staticmethod(init_streaming)
    load_render_texture = staticmethod(load_render_texture)
    rgb = staticmethod(rgb)
    rgba = staticmethod(rgba)
    set_texture_filter = staticmethod(set_texture_filter)
    to_color = staticmethod(to_color)
    to_rect = staticmethod(to_rect)
    to_vec2 = staticmethod(to_vec2)
    unload_render_texture = staticmethod(unload_render_texture)
