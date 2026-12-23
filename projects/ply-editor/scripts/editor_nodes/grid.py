"""Editor-only world grid overlay node supporting non-square tiles."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pyray as pr

from scripts.core import limits

if TYPE_CHECKING:
    from scripts.editor_nodes.editor_camera import CameraCanvas2D

__all__ = ("EditorGrid",)

_MAX_GRID_LINES = 256


def _fade_color(rgba: tuple[int, int, int, int], alpha_scale: float) -> pr.Color:
    a = int(max(0.0, min(1.0, alpha_scale)) * rgba[3])
    return pr.Color(rgba[0], rgba[1], rgba[2], a)


def _cell_dims(cell_size: int | tuple[int, int]) -> tuple[float, float]:
    if isinstance(cell_size, tuple):
        return (float(max(1, int(cell_size[0]))), float(max(1, int(cell_size[1]))))
    step = float(max(1, int(cell_size)))
    return (step, step)


@dataclass(slots=True)
class EditorGrid:
    """World-space tile/chunk grid overlay with zoom-aware fading and snap."""

    cell_size: int | tuple[int, int] = 16
    chunk_size: int = 16
    visible: bool = True
    show_tile: bool = True
    show_chunk: bool = True
    show_origin: bool = True

    def snap(self, x: float, y: float) -> tuple[float, float]:
        """Snap world coordinates ``(x, y)`` to the nearest grid intersection."""
        sx, sy = _cell_dims(self.cell_size)
        return (round(x / sx) * sx, round(y / sy) * sy)

    def draw(
        self,
        camera: CameraCanvas2D,
        view_size: tuple[float, float],
        *,
        line_color: tuple[int, int, int, int] = (180, 180, 195, 55),
        chunk_color: tuple[int, int, int, int] = (148, 163, 184, 125),
        axis_color_x: tuple[int, int, int, int] = (239, 68, 68, 180),
        axis_color_y: tuple[int, int, int, int] = (34, 197, 94, 180),
    ) -> None:
        """Render the visible portion of the world grid."""
        if not self.visible:
            return
        zoom = max(0.001, camera.effective_zoom())
        thickness = max(0.05, 1.0 / zoom)

        left, top, right, bottom = camera.get_view_rect()
        if right <= left or bottom <= top:
            vw, vh = view_size
            half_w = max(64.0, vw * 0.5 / zoom)
            half_h = max(64.0, vh * 0.5 / zoom)
            cx, cy = float(camera.pos[0]), float(camera.pos[1])
            left, right = cx - half_w, cx + half_w
            top, bottom = cy - half_h, cy + half_h

        step_x, step_y = _cell_dims(self.cell_size)
        cs = float(max(1, self.chunk_size))
        chunk_step_x = step_x * cs
        chunk_step_y = step_y * cs

        # Fine cell grid
        if self.show_tile and zoom >= limits.GRID_HIDE_ZOOM:
            fade = min(1.0, (zoom - limits.GRID_HIDE_ZOOM) / 0.45)
            col = _fade_color(line_color, fade)
            self._draw_lines(left, top, right, bottom, step_x, step_y, thickness, col)

        # Chunk grid
        if self.show_chunk and zoom >= limits.CHUNK_GRID_HIDE_ZOOM:
            fade = min(1.0, (zoom - limits.CHUNK_GRID_HIDE_ZOOM) / 0.4)
            col = _fade_color(chunk_color, fade)
            self._draw_lines(
                left,
                top,
                right,
                bottom,
                chunk_step_x,
                chunk_step_y,
                thickness * 1.4,
                col,
            )

        # World origin axes
        if self.show_origin:
            if top <= 0.0 <= bottom:
                pr.draw_line_ex(
                    pr.Vector2(left, 0.0),
                    pr.Vector2(right, 0.0),
                    thickness * 1.8,
                    pr.Color(*axis_color_x),
                )
            if left <= 0.0 <= right:
                pr.draw_line_ex(
                    pr.Vector2(0.0, top),
                    pr.Vector2(0.0, bottom),
                    thickness * 1.8,
                    pr.Color(*axis_color_y),
                )

    @staticmethod
    def _draw_lines(
        left: float,
        top: float,
        right: float,
        bottom: float,
        step_x: float,
        step_y: float,
        thickness: float,
        color: pr.Color,
    ) -> None:
        if color.a <= 0 or step_x <= 0.0 or step_y <= 0.0:
            return
        start_x = math.floor(left / step_x) * step_x
        end_x = math.ceil(right / step_x) * step_x
        if int((end_x - start_x) / step_x) <= _MAX_GRID_LINES:
            x = start_x
            while x <= end_x:
                pr.draw_line_ex(
                    pr.Vector2(x, top),
                    pr.Vector2(x, bottom),
                    thickness,
                    color,
                )
                x += step_x

        start_y = math.floor(top / step_y) * step_y
        end_y = math.ceil(bottom / step_y) * step_y
        if int((end_y - start_y) / step_y) <= _MAX_GRID_LINES:
            y = start_y
            while y <= end_y:
                pr.draw_line_ex(
                    pr.Vector2(left, y),
                    pr.Vector2(right, y),
                    thickness,
                    color,
                )
                y += step_y
