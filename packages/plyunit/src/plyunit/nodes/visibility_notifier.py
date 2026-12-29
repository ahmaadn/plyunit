"""``VisibleOnScreenNotifier2D``: edge-triggered camera visibility notifier node."""

from __future__ import annotations

import contextlib
import math

from plyunit.components.transform import Transform2D
from plyunit.core.types import RectType
from plyunit.core.units.node_unit import NodeUnit
from plyunit.events.signal import Signal
from plyunit.utils.math import aabb_intersects, expand_aabb, finite_float

__all__ = ("VisibleOnScreenNotifier2D",)


def _validate_local_rect(rect: RectType | None) -> RectType | None:
    if rect is None:
        return None
    x = finite_float(rect[0], "rect[0]")
    y = finite_float(rect[1], "rect[1]")
    w = finite_float(rect[2], "rect[2]")
    h = finite_float(rect[3], "rect[3]")
    if w < 0.0 or h < 0.0:
        raise ValueError("VisibleOnScreenNotifier2D rect width and height must be >= 0")
    return (x, y, w, h)


class VisibleOnScreenNotifier2D(NodeUnit):
    """Emits ``screen_entered`` / ``screen_exited`` when crossing camera view bounds."""

    def __init__(
        self,
        name: str | None = None,
        *,
        rect: RectType | None,
        margin: float = 0.0,
        enabled: bool = True,
        tags: set[str] | None = None,
    ) -> None:
        super().__init__(name=name, tags=tags)
        self._rect: RectType | None = _validate_local_rect(rect)
        self.margin: float = finite_float(margin, "margin")
        self.enabled: bool = bool(enabled)
        self.screen_entered: Signal = Signal("screen_entered")
        self.screen_exited: Signal = Signal("screen_exited")
        self._on_screen: bool = False

    @property
    def rect(self) -> RectType | None:
        return self._rect

    @rect.setter
    def rect(self, value: RectType | None) -> None:
        self._rect = _validate_local_rect(value)

    def is_on_screen(self) -> bool:
        """Return the last evaluated visibility state."""
        return self._on_screen

    def world_bounds(self) -> RectType:
        """Compute world-space AABB ``(x, y, width, height)`` for detection."""
        if self._scene_tree is None and self.transform.dirty:
            self.transform.recalc_world(Transform2D())
        tf = self.transform.world

        if self._rect is None:
            if self.parent is not None:
                parent_bounds = self.parent.get_render_bounds()
                if parent_bounds is not None:
                    return parent_bounds
            px, py = tf.position
            return (float(px), float(py), 0.0, 0.0)

        rx, ry, rw, rh = self._rect
        sx, sy = tf.scale
        px, py = tf.position
        corners_local = (
            (rx * sx, ry * sy),
            ((rx + rw) * sx, ry * sy),
            ((rx + rw) * sx, (ry + rh) * sy),
            (rx * sx, (ry + rh) * sy),
        )
        if tf.rotation != 0.0:
            rad = math.radians(tf.rotation)
            cos_r = math.cos(rad)
            sin_r = math.sin(rad)
            xs = [cx * cos_r - cy * sin_r + px for cx, cy in corners_local]
            ys = [cx * sin_r + cy * cos_r + py for cx, cy in corners_local]
        else:
            xs = [cx + px for cx, _ in corners_local]
            ys = [cy + py for _, cy in corners_local]
        min_x = min(xs)
        min_y = min(ys)
        return (min_x, min_y, max(xs) - min_x, max(ys) - min_y)

    def on_enter_tree(self) -> None:
        self._on_screen = False
        scene = self._scene_tree
        if scene is not None and self not in scene._visibility_notifiers:
            scene._visibility_notifiers.append(self)

    def on_ready(self) -> None:
        self.refresh()

    def on_exit_tree(self) -> None:
        scene = self._scene_tree
        if scene is not None:
            with contextlib.suppress(ValueError):
                scene._visibility_notifiers.remove(self)
        self._on_screen = False

    def refresh(self) -> bool:
        """Evaluate visibility against ``scene.active_camera`` and emit transitions."""
        if not self.enabled or not self.active_tree:
            return self._on_screen
        scene = self._scene_tree
        if scene is None:
            return self._on_screen
        camera = scene.active_camera
        if camera is None:
            return self._on_screen

        left, top, right, bottom = camera.get_view_rect()
        view_rect = expand_aabb(
            (
                float(left),
                float(top),
                float(right) - float(left),
                float(bottom) - float(top),
            ),
            self.margin,
        )
        now_visible = aabb_intersects(view_rect, self.world_bounds())
        if now_visible != self._on_screen:
            self._on_screen = now_visible
            if self._is_ready:
                if now_visible:
                    self.screen_entered.emit()
                else:
                    self.screen_exited.emit()
        return self._on_screen
