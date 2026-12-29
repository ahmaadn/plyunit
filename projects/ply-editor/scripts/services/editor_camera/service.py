"""Editor camera with explicit, clamped 2D zoom control."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import plyunit
from scripts.core import limits

if TYPE_CHECKING:
    from plyunit.core.types import PosType, RectType, SizeType

__all__ = ("CameraCanvas2D",)

logger = logging.getLogger(__name__)


class CameraCanvas2D(plyunit.Camera2D):
    """2D camera node with explicit, clamped zoom and editor pan/fit helpers."""

    def __init__(
        self,
        size: SizeType,
        position: PosType = (0.0, 0.0),
        pivot: PosType = (0.0, 0.0),
        rotation: float = 0.0,
        zoom: float = 1.0,
        slowness: float = 1.0,
        *,
        zoom_min: float = limits.ZOOM_MIN,
        zoom_max: float = limits.ZOOM_MAX,
    ) -> None:
        self.zoom_min = zoom_min
        self.zoom_max = zoom_max
        clamped = min(max(zoom, zoom_min), zoom_max)
        pos_speed = 0.0 if slowness <= 0.0 else (1.0 / slowness)
        super().__init__(
            name="EditorCamera",
            size=size,
            zoom=clamped,
            offset=pivot,
            position_smoothing_speed=pos_speed,
            letterbox=False,
        )
        self._user_zoom: float = clamped
        self.pos: list[float] = [float(position[0]), float(position[1])]
        self.rotation: float = float(rotation)
        self.transform.set_position(self.pos[0], self.pos[1])
        self.transform.set_rotation(self.rotation)
        self.reset_smoothing()

    def setup(
        self, window_width: int | None = None, window_height: int | None = None
    ) -> None:
        """Bind explicit target pixel size for headless/editor viewports."""
        if window_width is not None and window_height is not None:
            self.bind_target_size(float(window_width), float(window_height))

    @property
    def zoom(self) -> float:
        return self._user_zoom

    @zoom.setter
    def zoom(self, value: float) -> None:
        self.set_zoom(value)

    def set_zoom(self, zoom: float) -> None:
        clamped = min(max(float(zoom), self.zoom_min), self.zoom_max)
        self._user_zoom = clamped
        self._zoom = clamped
        self._recalc_viewport()

    def zoom_by(self, delta: float) -> float:
        self.set_zoom(self._user_zoom * (1.0 + delta))
        return self._user_zoom

    def effective_zoom(self) -> float:
        try:
            return float(self.calculate_zoom())
        except Exception:
            logger.debug(
                "calculate_zoom failed, falling back to user zoom", exc_info=True
            )
            return self._user_zoom

    def set_target(self, target: object) -> None:
        if isinstance(target, tuple) and len(target) == 2:
            self.pos[0] = float(target[0])
            self.pos[1] = float(target[1])
            self.transform.set_position(self.pos[0], self.pos[1])
            self.reset_smoothing()

    def center_on(self, world_x: float, world_y: float) -> None:
        self.pos[0] = float(world_x)
        self.pos[1] = float(world_y)
        self.transform.set_position(self.pos[0], self.pos[1])
        self.reset_smoothing()

    def pan_by(self, dx: float, dy: float) -> None:
        self.center_on(self.pos[0] + dx, self.pos[1] + dy)

    def zoom_step(self, steps: float, step_size: float = limits.ZOOM_STEP) -> float:
        return self.zoom_by(steps * step_size)

    def zoom_to_actual_size(self) -> None:
        self.set_zoom(1.0)

    def fit_to_rect(
        self, rect: RectType, viewport: SizeType, *, padding: float = 0.92
    ) -> None:
        _, _, width, height = rect
        view_w, view_h = viewport
        if width <= 0 or height <= 0 or view_w <= 0 or view_h <= 0:
            return

        scale = min(view_w / width, view_h / height) * max(0.01, padding)
        effective = self.effective_zoom()
        current = self._user_zoom
        if effective > 0 and current > 0:
            scale *= current / effective

        self.set_zoom(scale)
        self.center_on(rect[0] + width * 0.5, rect[1] + height * 0.5)
