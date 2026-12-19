"""Interactive 2D translate gizmo with HistoryService gesture coalescing."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

import pyray as pr

from scripts.core.command import Command
from scripts.core.engine_port import SceneAccess
from scripts.core.errors import NodeNotFoundError
from scripts.core.models.scene_components import Transform2D
from scripts.core.node_ref import NodeRef
from scripts.editor_nodes.gizmos.base import Gizmo, SnapFn

if TYPE_CHECKING:
    from scripts.core.engine_port import EditorNodePort
    from scripts.services.history_service import HistoryService

__all__ = ("TranslateGizmo",)

_Axis = Literal["x", "y", "xy"]


@dataclass
class _TranslateNodeCommand(Command):
    ref: NodeRef
    old_pos: tuple[float, float]
    new_pos: tuple[float, float]
    label: str = "Move Node"

    def execute(self, scene: SceneAccess) -> None:
        self._apply(scene, self.new_pos)

    def undo(self, scene: SceneAccess) -> None:
        self._apply(scene, self.old_pos)

    def merge(self, newer: Command) -> bool:
        if not isinstance(newer, _TranslateNodeCommand) or newer.ref != self.ref:
            return False
        self.new_pos = newer.new_pos
        return True

    def _apply(self, scene: SceneAccess, pos: tuple[float, float]) -> None:
        node = scene.find(self.ref.uid)
        if node is None:
            raise NodeNotFoundError(self.ref)
        transform = node.get_component(Transform2D)
        if transform is None:
            raise NodeNotFoundError(self.ref, detail="Transform2D")
        transform.x = float(pos[0])
        transform.y = float(pos[1])
        sync_transform = getattr(node, "sync_transform", None)
        if callable(sync_transform):
            sync_transform()


class TranslateGizmo(Gizmo):
    """World-space X/Y arrow and center box handle for moving a node."""

    def __init__(self) -> None:
        self.visible = True
        self._axis: _Axis | None = None
        self._drag_uid: int | None = None
        self._drag_start_mouse: tuple[float, float] = (0.0, 0.0)
        self._drag_start_pos: tuple[float, float] = (0.0, 0.0)
        self._last_pos: tuple[float, float] = (0.0, 0.0)
        self._active_history: HistoryService | None = None
        self._axis_len_px: float = 48.0
        self._center_half_px: float = 8.0
        self._last_zoom: float = 1.0

    @property
    def is_dragging(self) -> bool:
        return self._axis is not None

    def update(self, dt: float) -> None:
        _ = dt

    def cancel(self) -> None:
        if self._axis is not None and self._active_history is not None:
            self._active_history.end_gesture()
        self._axis = None
        self._drag_uid = None
        self._active_history = None

    def _metrics(self, camera_zoom: float) -> tuple[float, float, float]:
        zoom = max(0.001, camera_zoom)
        axis_len = self._axis_len_px / zoom
        center_half = self._center_half_px / zoom
        thickness = max(0.2, 2.2 / zoom)
        return axis_len, center_half, thickness

    def draw(self, node: EditorNodePort, camera_zoom: float) -> None:
        if not self.visible:
            return
        transform = node.get_component(Transform2D)
        if transform is None:
            return
        self._last_zoom = max(0.001, camera_zoom)
        cx, cy = float(transform.x), float(transform.y)
        axis_len, center_half, thickness = self._metrics(self._last_zoom)
        head = center_half * 1.1

        col_x = pr.Color(240, 80, 80, 255)
        col_y = pr.Color(80, 210, 100, 255)
        col_xy = pr.Color(245, 210, 70, 220)

        # X axis arrow
        pr.draw_line_ex(
            pr.Vector2(cx, cy), pr.Vector2(cx + axis_len, cy), thickness, col_x
        )
        pr.draw_triangle(
            pr.Vector2(cx + axis_len + head, cy),
            pr.Vector2(cx + axis_len - head * 0.4, cy - head * 0.65),
            pr.Vector2(cx + axis_len - head * 0.4, cy + head * 0.65),
            col_x,
        )

        # Y axis arrow
        pr.draw_line_ex(
            pr.Vector2(cx, cy), pr.Vector2(cx, cy + axis_len), thickness, col_y
        )
        pr.draw_triangle(
            pr.Vector2(cx, cy + axis_len + head),
            pr.Vector2(cx - head * 0.65, cy + axis_len - head * 0.4),
            pr.Vector2(cx + head * 0.65, cy + axis_len - head * 0.4),
            col_y,
        )

        # Center free-drag handle
        pr.draw_rectangle(
            round(cx - center_half),
            round(cy - center_half),
            max(1, round(center_half * 2.0)),
            max(1, round(center_half * 2.0)),
            col_xy,
        )
        pr.draw_rectangle_lines_ex(
            pr.Rectangle(
                cx - center_half, cy - center_half, center_half * 2.0, center_half * 2.0
            ),
            max(0.1, thickness * 0.6),
            pr.Color(30, 30, 30, 255),
        )

    def _hit_test(
        self,
        world_pos: tuple[float, float],
        origin: tuple[float, float],
        camera_zoom: float,
    ) -> _Axis | None:
        mx, my = world_pos
        cx, cy = origin
        axis_len, center_half, _ = self._metrics(camera_zoom)
        tol = max(center_half * 1.15, 6.0 / max(0.001, camera_zoom))

        if abs(mx - cx) <= center_half * 1.3 and abs(my - cy) <= center_half * 1.3:
            return "xy"
        if cx <= mx <= cx + axis_len + tol and abs(my - cy) <= tol:
            return "x"
        if cy <= my <= cy + axis_len + tol and abs(mx - cx) <= tol:
            return "y"
        return None

    def handle_pointer(
        self,
        world_pos: tuple[float, float],
        *,
        pressed: bool,
        down: bool,
        released: bool,
        node: EditorNodePort,
        history: HistoryService,
        snap_fn: SnapFn | None = None,
    ) -> bool:
        if not self.visible:
            return False
        transform = node.get_component(Transform2D)
        if transform is None:
            return False

        if self._axis is not None:
            if released or not down:
                self.cancel()
                return True
            if self._drag_uid != int(node.uid):
                self.cancel()
                return False
            dx = world_pos[0] - self._drag_start_mouse[0]
            dy = world_pos[1] - self._drag_start_mouse[1]
            target_x = self._drag_start_pos[0] + (
                dx if self._axis in ("x", "xy") else 0.0
            )
            target_y = self._drag_start_pos[1] + (
                dy if self._axis in ("y", "xy") else 0.0
            )
            if snap_fn is not None:
                sx, sy = snap_fn(target_x, target_y)
                if self._axis in ("x", "xy"):
                    target_x = sx
                if self._axis in ("y", "xy"):
                    target_y = sy
            new_pos = (float(target_x), float(target_y))
            if new_pos != self._last_pos:
                history.execute(
                    _TranslateNodeCommand(
                        ref=NodeRef(node.uid),
                        old_pos=self._last_pos,
                        new_pos=new_pos,
                    )
                )
                self._last_pos = new_pos
            return True

        if pressed:
            hit = self._hit_test(
                world_pos, (float(transform.x), float(transform.y)), self._last_zoom
            )
            if hit is not None:
                self._axis = hit
                self._drag_uid = int(node.uid)
                self._drag_start_mouse = world_pos
                self._drag_start_pos = (float(transform.x), float(transform.y))
                self._last_pos = self._drag_start_pos
                self._active_history = history
                history.begin_gesture()
                return True
        return False
