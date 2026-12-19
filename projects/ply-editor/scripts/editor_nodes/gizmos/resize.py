"""Interactive 2D resize gizmo with HistoryService gesture coalescing."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

import pyray as pr

from scripts.core.command import Command
from scripts.core.engine_port import SceneAccess
from scripts.core.errors import NodeNotFoundError
from scripts.core.models.scene_components import Sprite, Transform2D
from scripts.core.node_ref import NodeRef
from scripts.editor_nodes.gizmos.base import Gizmo, SnapFn

if TYPE_CHECKING:
    from scripts.core.engine_port import EditorNodePort
    from scripts.services.history_service import HistoryService

__all__ = ("ResizeGizmo",)

_Corner = Literal["tl", "tr", "bl", "br"]


@dataclass
class _ResizeNodeCommand(Command):
    ref: NodeRef
    is_sprite: bool
    old_size: tuple[float, float]
    new_size: tuple[float, float]
    old_pos: tuple[float, float] | None = None
    new_pos: tuple[float, float] | None = None
    label: str = "Resize Node"

    def execute(self, scene: SceneAccess) -> None:
        self._apply(scene, self.new_size, self.new_pos)

    def undo(self, scene: SceneAccess) -> None:
        self._apply(scene, self.old_size, self.old_pos)

    def merge(self, newer: Command) -> bool:
        if (
            not isinstance(newer, _ResizeNodeCommand)
            or newer.ref != self.ref
            or newer.is_sprite != self.is_sprite
        ):
            return False
        self.new_size = newer.new_size
        self.new_pos = newer.new_pos
        return True

    def _apply(
        self,
        scene: SceneAccess,
        size: tuple[float, float],
        pos: tuple[float, float] | None,
    ) -> None:
        node = scene.find(self.ref.uid)
        if node is None:
            raise NodeNotFoundError(self.ref)
        transform = node.get_component(Transform2D)
        changed_transform = False
        if pos is not None and transform is not None:
            transform.x = float(pos[0])
            transform.y = float(pos[1])
            changed_transform = True
        if self.is_sprite:
            sprite = node.get_component(Sprite)
            if sprite is None:
                raise NodeNotFoundError(self.ref, detail="Sprite")
            sprite.width = max(1.0, float(size[0]))
            sprite.height = max(1.0, float(size[1]))
        else:
            if transform is None:
                raise NodeNotFoundError(self.ref, detail="Transform2D")
            transform.scale_x = max(0.05, float(size[0]))
            transform.scale_y = max(0.05, float(size[1]))
            changed_transform = True
        if changed_transform:
            sync_transform = getattr(node, "sync_transform", None)
            if callable(sync_transform):
                sync_transform()


class ResizeGizmo(Gizmo):
    """Corner handles resizing ``Sprite.width/height`` or ``Transform2D.scale``."""

    def __init__(self) -> None:
        self.visible = True
        self._corner: _Corner | None = None
        self._drag_uid: int | None = None
        self._drag_is_sprite: bool = True
        self._drag_start_mouse: tuple[float, float] = (0.0, 0.0)
        self._drag_start_size: tuple[float, float] = (32.0, 32.0)
        self._drag_start_pos: tuple[float, float] = (0.0, 0.0)
        self._drag_start_scale: tuple[float, float] = (1.0, 1.0)
        self._last_size: tuple[float, float] = (32.0, 32.0)
        self._last_pos: tuple[float, float] = (0.0, 0.0)
        self._active_history: HistoryService | None = None
        self._handle_px: float = 7.0
        self._last_zoom: float = 1.0

    @property
    def is_dragging(self) -> bool:
        return self._corner is not None

    def update(self, dt: float) -> None:
        _ = dt

    def cancel(self) -> None:
        if self._corner is not None and self._active_history is not None:
            self._active_history.end_gesture()
        self._corner = None
        self._drag_uid = None
        self._active_history = None

    @staticmethod
    def _node_rect(
        node: EditorNodePort,
    ) -> tuple[float, float, float, float, bool] | None:
        transform = node.get_component(Transform2D)
        if transform is None:
            return None
        sprite = node.get_component(Sprite)
        if sprite is not None:
            w = max(1.0, float(sprite.width) * abs(float(transform.scale_x)))
            h = max(1.0, float(sprite.height) * abs(float(transform.scale_y)))
            return (float(transform.x), float(transform.y), w, h, True)
        w = max(8.0, 32.0 * abs(float(transform.scale_x)))
        h = max(8.0, 32.0 * abs(float(transform.scale_y)))
        return (float(transform.x), float(transform.y), w, h, False)

    @staticmethod
    def _corners(
        x: float, y: float, w: float, h: float
    ) -> dict[_Corner, tuple[float, float]]:
        return {
            "tl": (x, y),
            "tr": (x + w, y),
            "bl": (x, y + h),
            "br": (x + w, y + h),
        }

    def draw(self, node: EditorNodePort, camera_zoom: float) -> None:
        if not self.visible:
            return
        rect_info = self._node_rect(node)
        if rect_info is None:
            return
        self._last_zoom = max(0.001, camera_zoom)
        x, y, w, h, _ = rect_info
        half = self._handle_px / self._last_zoom
        thickness = max(0.15, 1.5 / self._last_zoom)

        pr.draw_rectangle_lines_ex(
            pr.Rectangle(x, y, w, h),
            thickness,
            pr.Color(245, 200, 70, 220),
        )
        for hx, hy in self._corners(x, y, w, h).values():
            pr.draw_rectangle(
                round(hx - half),
                round(hy - half),
                max(1, round(half * 2.0)),
                max(1, round(half * 2.0)),
                pr.Color(245, 200, 70, 255),
            )
            pr.draw_rectangle_lines_ex(
                pr.Rectangle(hx - half, hy - half, half * 2.0, half * 2.0),
                max(0.1, thickness * 0.6),
                pr.Color(25, 25, 25, 255),
            )

    def _hit_test(
        self, world_pos: tuple[float, float], node: EditorNodePort
    ) -> tuple[_Corner, bool] | None:
        rect_info = self._node_rect(node)
        if rect_info is None:
            return None
        x, y, w, h, is_sprite = rect_info
        tol = max(self._handle_px * 1.4 / self._last_zoom, 5.0 / self._last_zoom)
        mx, my = world_pos
        for name, (hx, hy) in self._corners(x, y, w, h).items():
            if abs(mx - hx) <= tol and abs(my - hy) <= tol:
                return (name, is_sprite)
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
        if self._corner is not None:
            if released or not down:
                self.cancel()
                return True
            if self._drag_uid != int(node.uid):
                self.cancel()
                return False
            dx = world_pos[0] - self._drag_start_mouse[0]
            dy = world_pos[1] - self._drag_start_mouse[1]
            left_edge = self._corner in ("tl", "bl")
            top_edge = self._corner in ("tl", "tr")
            sx_sign = -1.0 if left_edge else 1.0
            sy_sign = -1.0 if top_edge else 1.0
            new_x = self._drag_start_pos[0]
            new_y = self._drag_start_pos[1]
            if self._drag_is_sprite:
                abs_sx = max(0.001, abs(self._drag_start_scale[0]))
                abs_sy = max(0.001, abs(self._drag_start_scale[1]))
                new_w = max(1.0, self._drag_start_size[0] + (dx * sx_sign) / abs_sx)
                new_h = max(1.0, self._drag_start_size[1] + (dy * sy_sign) / abs_sy)
                if snap_fn is not None:
                    new_w, new_h = snap_fn(new_w, new_h)
                    new_w = max(1.0, new_w)
                    new_h = max(1.0, new_h)
                if left_edge:
                    new_x = (
                        self._drag_start_pos[0]
                        + (self._drag_start_size[0] - new_w) * abs_sx
                    )
                if top_edge:
                    new_y = (
                        self._drag_start_pos[1]
                        + (self._drag_start_size[1] - new_h) * abs_sy
                    )
            else:
                new_w = max(0.05, self._drag_start_size[0] + (dx * sx_sign) / 32.0)
                new_h = max(0.05, self._drag_start_size[1] + (dy * sy_sign) / 32.0)
                if left_edge:
                    new_x = (
                        self._drag_start_pos[0]
                        + (self._drag_start_size[0] - new_w) * 32.0
                    )
                if top_edge:
                    new_y = (
                        self._drag_start_pos[1]
                        + (self._drag_start_size[1] - new_h) * 32.0
                    )

            new_size = (float(new_w), float(new_h))
            new_pos = (float(new_x), float(new_y))
            if new_size != self._last_size or new_pos != self._last_pos:
                history.execute(
                    _ResizeNodeCommand(
                        ref=NodeRef(node.uid),
                        is_sprite=self._drag_is_sprite,
                        old_size=self._last_size,
                        new_size=new_size,
                        old_pos=self._last_pos,
                        new_pos=new_pos,
                    )
                )
                self._last_size = new_size
                self._last_pos = new_pos
            return True

        if pressed:
            hit = self._hit_test(world_pos, node)
            if hit is not None:
                corner, is_sprite = hit
                transform = node.get_component(Transform2D)
                start_pos = (
                    (float(transform.x), float(transform.y))
                    if transform is not None
                    else (0.0, 0.0)
                )
                start_scale = (
                    (float(transform.scale_x), float(transform.scale_y))
                    if transform is not None
                    else (1.0, 1.0)
                )
                if is_sprite:
                    sprite = node.get_component(Sprite)
                    start_size = (
                        (float(sprite.width), float(sprite.height))
                        if sprite is not None
                        else (32.0, 32.0)
                    )
                else:
                    start_size = start_scale
                self._corner = corner
                self._drag_uid = int(node.uid)
                self._drag_is_sprite = is_sprite
                self._drag_start_mouse = world_pos
                self._drag_start_size = start_size
                self._drag_start_pos = start_pos
                self._drag_start_scale = start_scale
                self._last_size = start_size
                self._last_pos = start_pos
                self._active_history = history
                history.begin_gesture()
                return True
        return False
