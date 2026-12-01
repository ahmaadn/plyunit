"""Primitive dispatcher for queued primitive render items."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .enum import PrimitiveKind

if TYPE_CHECKING:
    from .canvas import Canvas2D
    from .queue import PrimitiveItem


def draw_primitive(canvas: Canvas2D, item: PrimitiveItem) -> None:
    """Draws a single ``PrimitiveItem`` onto ``canvas``.

    Args:
        canvas: Raylib 2D canvas providing the ``draw_*`` methods.
        item: The item to draw; its payload is unpacked as kwargs.
    """
    payload = item.payload
    match item.kind:
        case PrimitiveKind.PIXEL:
            canvas.draw_pixel(**payload)
        case PrimitiveKind.LINE:
            canvas.draw_line(**payload)
        case PrimitiveKind.CIRCLE:
            canvas.draw_circle(**payload)
        case PrimitiveKind.ELLIPSE:
            canvas.draw_ellipse(**payload)
        case PrimitiveKind.RING:
            canvas.draw_ring(**payload)
        case PrimitiveKind.RECTANGLE:
            canvas.draw_rectangle(**payload)
        case PrimitiveKind.TRIANGLE:
            canvas.draw_triangle(**payload)
        case PrimitiveKind.POLY:
            canvas.draw_poly(**payload)
        case PrimitiveKind.RECTANGLES:
            canvas.draw_rectangle_batch(**payload)
        case PrimitiveKind.CIRCLES:
            canvas.draw_circle_batch(**payload)
        case PrimitiveKind.LINES:
            canvas.draw_line_batch(**payload)
        case PrimitiveKind.TRIANGLES:
            canvas.draw_triangle_batch(**payload)


__all__ = ("draw_primitive",)
