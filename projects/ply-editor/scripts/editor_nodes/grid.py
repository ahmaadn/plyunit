"""Editor-only world grid overlay node."""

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


@dataclass(slots=True)
class EditorGrid:
    """World-space tile/chunk grid overlay with zoom-aware fading and snap."""

    cell_size: int = 16
    chunk_size: int = 16
    visible: bool = True

    def snap(self, x: float, y: float) -> tuple[float, float]:
        """Snap world coordinates ``(x, y)`` to the nearest grid intersection."""
        step = max(1, self.cell_size)
        return (round(x / step) * step, round(y / step) * step)

    def draw(
        self,
        camera: CameraCanvas2D,
        view_size: tuple[float, float],
        *,
        line_color: tuple[int, int, int, int] = (180, 180, 195, 55),
        chunk_color: tuple[int, int, int, int] = (200, 200, 220, 110),
        axis_color_x: tuple[int, int, int, int] = (220, 80, 80, 160),
        axis_color_y: tuple[int, int, int, int] = (80, 200, 100, 160),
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

        step = float(max(1, self.cell_size))
        chunk_step = step * float(max(1, self.chunk_size))

        # Fine cell grid
        if zoom >= limits.GRID_HIDE_ZOOM:
            fade = min(1.0, (zoom - limits.GRID_HIDE_ZOOM) / 0.45)
            col = _fade_color(line_color, fade)
            self._draw_lines(left, top, right, bottom, step, thickness, col)

        # Chunk grid
        if zoom >= limits.CHUNK_GRID_HIDE_ZOOM:
            fade = min(1.0, (zoom - limits.CHUNK_GRID_HIDE_ZOOM) / 0.4)
            col = _fade_color(chunk_color, fade)
            self._draw_lines(left, top, right, bottom, chunk_step, thickness * 1.4, col)

        # World origin axes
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
        step: float,
        thickness: float,
        color: pr.Color,
    ) -> None:
        if color.a <= 0 or step <= 0.0:
            return
        start_x = math.floor(left / step) * step
        end_x = math.ceil(right / step) * step
        count_x = int((end_x - start_x) / step)
        if count_x <= _MAX_GRID_LINES:
            x = start_x
            while x <= end_x:
                pr.draw_line_ex(
                    pr.Vector2(x, top),
                    pr.Vector2(x, bottom),
                    thickness,
                    color,
                )
                x += step

        start_y = math.floor(top / step) * step
        end_y = math.ceil(bottom / step) * step
        count_y = int((end_y - start_y) / step)
        if count_y <= _MAX_GRID_LINES:
            y = start_y
            while y <= end_y:
                pr.draw_line_ex(
                    pr.Vector2(left, y),
                    pr.Vector2(right, y),
                    thickness,
                    color,
                )
                y += step
