"""Scene-tree ``Camera2D(NodeUnit)`` replacing the legacy global camera service."""

from __future__ import annotations

import math
from math import isfinite
from typing import TYPE_CHECKING

import raylib as rl

from plyunit.components.transform import Transform2D
from plyunit.core.types import RectType, SizeType, Vec2Type
from plyunit.core.units.node_unit import NodeUnit
from plyunit.services.window._types import ScaleMode
from plyunit.utils.math import clamp, finite_float

if TYPE_CHECKING:
    from plyunit.handler import RenderTexture

__all__ = ("Camera2D",)


def _exp_smooth(current: float, target: float, speed: float, dt: float) -> float:
    if speed <= 0.0 or dt <= 0.0:
        return target
    factor = 1.0 - math.exp(-speed * dt)
    return current + (target - current) * factor


def _exp_smooth_angle_deg(
    current: float, target: float, speed: float, dt: float
) -> float:
    if speed <= 0.0 or dt <= 0.0:
        return target
    diff = (target - current + 180.0) % 360.0 - 180.0
    factor = 1.0 - math.exp(-speed * dt)
    return current + diff * factor


def _validate_size(size: SizeType, label: str = "size") -> tuple[float, float]:
    w = finite_float(size[0], f"{label}[0]")
    h = finite_float(size[1], f"{label}[1]")
    if w <= 0.0 or h <= 0.0:
        raise ValueError(f"camera {label} must have positive width and height")
    return (w, h)


def _validate_limit_rect(rect: RectType | None) -> RectType | None:
    if rect is None:
        return None
    x = finite_float(rect[0], "limit_rect[0]")
    y = finite_float(rect[1], "limit_rect[1]")
    w = finite_float(rect[2], "limit_rect[2]")
    h = finite_float(rect[3], "limit_rect[3]")
    if w < 0.0 or h < 0.0:
        raise ValueError("camera limit_rect width and height must be >= 0")
    return (x, y, w, h)


def _validate_dead_zone(dead_zone: SizeType | None) -> SizeType | None:
    if dead_zone is None:
        return None
    w = finite_float(dead_zone[0], "dead_zone[0]")
    h = finite_float(dead_zone[1], "dead_zone[1]")
    if w < 0.0 or h < 0.0:
        raise ValueError("camera dead_zone width and height must be >= 0")
    return (w, h)


def _validate_viewport_rect(rect: RectType | None) -> RectType | None:
    if rect is None:
        return None
    nx = finite_float(rect[0], "viewport_rect[0]")
    ny = finite_float(rect[1], "viewport_rect[1]")
    nw = finite_float(rect[2], "viewport_rect[2]")
    nh = finite_float(rect[3], "viewport_rect[3]")
    if (
        nx < 0.0
        or ny < 0.0
        or nw <= 0.0
        or nh <= 0.0
        or nx + nw > 1.0 + 1e-6
        or ny + nh > 1.0 + 1e-6
    ):
        raise ValueError(
            "camera viewport_rect must be in [0.0, 1.0] with positive size"
        )
    return (nx, ny, nw, nh)


class Camera2D(NodeUnit):
    """2D camera node supporting hierarchy attachment, multi-camera, and split-screen.

    The camera's world focus and rotation derive from its ``NodeUnit`` world
    transform plus ``offset``, with optional exponential smoothing, dead-zone,
    world clamping (``limit_rect``), and normalized sub-target viewport
    (``viewport_rect``).
    """

    def __init__(
        self,
        name: str | None = None,
        *,
        size: SizeType,
        zoom: float = 1.0,
        offset: Vec2Type = (0.0, 0.0),
        current: bool = False,
        position_smoothing_speed: float = 0.0,
        rotation_smoothing_speed: float = 0.0,
        limit_rect: RectType | None = None,
        dead_zone: SizeType | None = None,
        viewport_rect: RectType | None = None,
        letterbox: bool = True,
        tags: set[str] | None = None,
    ) -> None:
        merged_tags = {"camera2d", "camera"} | (tags or set())
        super().__init__(name=name, tags=merged_tags)

        self._size: tuple[float, float] = _validate_size(size)
        self._host_size: tuple[float, float] = self._size
        self._explicit_host_size: tuple[float, float] | None = None
        self._viewport: RectType = (0.0, 0.0, self._size[0], self._size[1])
        self._screen_center: tuple[float, float] = (
            self._size[0] * 0.5,
            self._size[1] * 0.5,
        )
        self._viewport_rect: RectType | None = _validate_viewport_rect(viewport_rect)
        self.letterbox: bool = bool(letterbox)
        self._zoom: float = 1.0
        self.zoom = zoom
        self.offset: Vec2Type = (
            finite_float(offset[0], "offset[0]"),
            finite_float(offset[1], "offset[1]"),
        )
        pos_speed = finite_float(position_smoothing_speed, "position_smoothing_speed")
        rot_speed = finite_float(rotation_smoothing_speed, "rotation_smoothing_speed")
        if pos_speed < 0.0 or rot_speed < 0.0:
            raise ValueError("camera smoothing speeds must be >= 0")
        self.position_smoothing_speed: float = pos_speed
        self.rotation_smoothing_speed: float = rot_speed
        self._limit_rect: RectType | None = _validate_limit_rect(limit_rect)
        self._dead_zone: SizeType | None = _validate_dead_zone(dead_zone)

        self._current: bool = bool(current)
        self._smoothed_pos: tuple[float, float] = (0.0, 0.0)
        self._smoothed_rot: float = 0.0
        self._smoothing_initialized: bool = False
        self._rl_camera: rl.Camera2D | None = None

        self._recalc_viewport()

    @property
    def size(self) -> tuple[float, float]:
        return self._size

    @size.setter
    def size(self, value: SizeType) -> None:
        self._size = _validate_size(value)
        self._recalc_viewport()

    @property
    def zoom(self) -> float:
        return self._zoom

    @zoom.setter
    def zoom(self, value: float) -> None:
        z = finite_float(value, "zoom")
        if z <= 0.0:
            raise ValueError("camera zoom must be positive")
        self._zoom = z
        self._recalc_viewport()

    @property
    def limit_rect(self) -> RectType | None:
        return self._limit_rect

    @limit_rect.setter
    def limit_rect(self, value: RectType | None) -> None:
        self._limit_rect = _validate_limit_rect(value)

    @property
    def dead_zone(self) -> SizeType | None:
        return self._dead_zone

    @dead_zone.setter
    def dead_zone(self, value: SizeType | None) -> None:
        self._dead_zone = _validate_dead_zone(value)

    @property
    def viewport_rect(self) -> RectType | None:
        return self._viewport_rect

    @viewport_rect.setter
    def viewport_rect(self, value: RectType | None) -> None:
        self._viewport_rect = _validate_viewport_rect(value)
        self._recalc_viewport()

    @property
    def current(self) -> bool:
        return self._current

    @current.setter
    def current(self, value: bool) -> None:
        flag = bool(value)
        if flag:
            self.make_current()
        else:
            self._current = False
            if self._scene_tree is not None and self._scene_tree.active_camera is self:
                self._scene_tree.active_camera = None

    @property
    def viewport(self) -> RectType:
        """Resolved pixel-space viewport ``(x, y, width, height)`` on the target."""
        self._sync_host_surface()
        return self._viewport

    def make_current(self) -> None:
        """Activate this camera exclusively in its owning ``SceneUnit``."""
        self._current = True
        scene = self._scene_tree
        if scene is not None:
            prev = scene.active_camera
            if prev is not None and prev is not self:
                prev._current = False
            scene.active_camera = self

    def on_enter_tree(self) -> None:
        if self._current:
            self.make_current()
        self.reset_smoothing()

    def on_exit_tree(self) -> None:
        scene = self._scene_tree
        if scene is not None and scene.active_camera is self:
            scene.active_camera = None
        renderer = self.one_or_none("@Renderer", scope="global")
        if renderer is not None:
            for render_pass in renderer._render_passes.values():
                if render_pass.camera is self:
                    render_pass.camera = None

    def _sample_desired_pose(self, *, interpolated: bool) -> tuple[float, float, float]:
        if self._scene_tree is None:
            if self.transform.dirty:
                self.transform.recalc_world(Transform2D())
            tf = self.transform.world
        elif interpolated:
            window = self.one_or_none("@Window", scope="global")
            if window is not None and isinstance(
                getattr(window, "alpha", None), (int, float)
            ):
                tf = self.transform.lerp_world(float(window.alpha))
            else:
                tf = self.transform.world
        else:
            tf = self.transform.world

        ox, oy = self.offset
        if tf.rotation != 0.0 and (ox != 0.0 or oy != 0.0):
            rad = math.radians(tf.rotation)
            cos_r = math.cos(rad)
            sin_r = math.sin(rad)
            rox = ox * cos_r - oy * sin_r
            roy = ox * sin_r + oy * cos_r
            fx = float(tf.position[0]) + rox
            fy = float(tf.position[1]) + roy
        else:
            fx = float(tf.position[0]) + ox
            fy = float(tf.position[1]) + oy
        return fx, fy, float(tf.rotation)

    def _clamp_focus(self, fx: float, fy: float) -> tuple[float, float]:
        if self._limit_rect is None:
            return (fx, fy)
        lx, ly, lw, lh = self._limit_rect
        return (clamp(fx, lx, lx + lw), clamp(fy, ly, ly + lh))

    def _effective_pose(self, *, interpolated: bool) -> tuple[float, float, float]:
        uses_lag = (
            self.position_smoothing_speed > 0.0
            or self.rotation_smoothing_speed > 0.0
            or self._dead_zone is not None
        )
        if not uses_lag:
            fx, fy, rot = self._sample_desired_pose(interpolated=interpolated)
            fx, fy = self._clamp_focus(fx, fy)
            self._smoothed_pos = (fx, fy)
            self._smoothed_rot = rot
            self._smoothing_initialized = True
            return fx, fy, rot

        if not self._smoothing_initialized:
            self.reset_smoothing()
        return self._smoothed_pos[0], self._smoothed_pos[1], self._smoothed_rot

    def reset_smoothing(self) -> None:
        """Snap smoothed position and rotation immediately to current node pose."""
        fx, fy, rot = self._sample_desired_pose(interpolated=False)
        self._smoothed_pos = self._clamp_focus(fx, fy)
        self._smoothed_rot = rot
        self._smoothing_initialized = True

    def bind_target_size(self, width: float, height: float) -> None:
        """Explicitly set the host surface pixel dimensions (e.g. offscreen RT)."""
        w = finite_float(width, "width")
        h = finite_float(height, "height")
        if w <= 0.0 or h <= 0.0:
            raise ValueError("target surface dimensions must be positive")
        self._explicit_host_size = (w, h)
        if self._host_size != (w, h):
            self._host_size = (w, h)
            self._recalc_viewport()

    def clear_target_size(self) -> None:
        """Return to auto-syncing target dimensions from ``@Window``."""
        self._explicit_host_size = None
        self._sync_host_surface()

    def _sync_host_surface(self, target: RenderTexture | None = None) -> None:
        if target is not None:
            tw = float(target.width)
            th = float(target.height)
            if tw > 0.0 and th > 0.0 and self._host_size != (tw, th):
                self._host_size = (tw, th)
                self._recalc_viewport()
            return

        if self._explicit_host_size is not None:
            if self._host_size != self._explicit_host_size:
                self._host_size = self._explicit_host_size
                self._recalc_viewport()
            return

        window = self.one_or_none("@Window", scope="global")
        if window is None:
            return

        if getattr(window, "has_virtual_canvas", False) is True:
            vsize = getattr(window, "virtual_size", None)
            if (
                isinstance(vsize, (tuple, list))
                and len(vsize) == 2
                and isinstance(vsize[0], (int, float))
                and isinstance(vsize[1], (int, float))
                and vsize[0] > 0
                and vsize[1] > 0
            ):
                vw, vh = float(vsize[0]), float(vsize[1])
                if getattr(window, "scale_mode", None) is ScaleMode.EXPAND:
                    if self._size != (vw, vh) or self._host_size != (vw, vh):
                        self._size = (vw, vh)
                        self._host_size = (vw, vh)
                        self._recalc_viewport()
                elif self._host_size != (vw, vh):
                    self._host_size = (vw, vh)
                    self._recalc_viewport()
                return

        wsize = getattr(window, "window_size", None)
        if (
            isinstance(wsize, (tuple, list))
            and len(wsize) == 2
            and isinstance(wsize[0], (int, float))
            and isinstance(wsize[1], (int, float))
            and wsize[0] > 0
            and wsize[1] > 0
        ):
            ww, wh = float(wsize[0]), float(wsize[1])
            if self._host_size != (ww, wh):
                self._host_size = (ww, wh)
                self._recalc_viewport()

    def _recalc_viewport(self) -> None:
        host_w, host_h = self._host_size
        if self._viewport_rect is not None:
            nx, ny, nw, nh = self._viewport_rect
            sub_x = nx * host_w
            sub_y = ny * host_h
            sub_w = nw * host_w
            sub_h = nh * host_h
        else:
            sub_x, sub_y, sub_w, sub_h = 0.0, 0.0, host_w, host_h

        base_zoom = min(sub_w / self._size[0], sub_h / self._size[1])
        if self.letterbox:
            vp_w = self._size[0] * base_zoom
            vp_h = self._size[1] * base_zoom
            vp_x = sub_x + (sub_w - vp_w) * 0.5
            vp_y = sub_y + (sub_h - vp_h) * 0.5
        else:
            vp_x, vp_y, vp_w, vp_h = sub_x, sub_y, sub_w, sub_h

        self._viewport = (vp_x, vp_y, vp_w, vp_h)
        self._screen_center = (vp_x + vp_w * 0.5, vp_y + vp_h * 0.5)

    def calculate_zoom(self) -> float:
        """Return effective zoom (viewport fit factor multiplied by ``zoom``)."""
        self._sync_host_surface()
        host_w, host_h = self._host_size
        if self._viewport_rect is not None:
            _, _, nw, nh = self._viewport_rect
            sub_w = nw * host_w
            sub_h = nh * host_h
        else:
            sub_w, sub_h = host_w, host_h
        base_zoom = min(sub_w / self._size[0], sub_h / self._size[1])
        return base_zoom * self._zoom

    def draw_letterbox(self) -> None:
        """Draw black letterbox bars outside ``viewport`` when full-window."""
        if not self.letterbox or self._viewport_rect is not None:
            return
        self._sync_host_surface()
        host_w, host_h = self._host_size
        vx, vy, vw, vh = self._viewport
        if vx > 0.5:
            rl.DrawRectangle(0, 0, int(vx), int(host_h), rl.BLACK)
            rl.DrawRectangle(
                int(vx + vw), 0, int(host_w - (vx + vw) + 1), int(host_h), rl.BLACK
            )
        if vy > 0.5:
            rl.DrawRectangle(0, 0, int(host_w), int(vy), rl.BLACK)
            rl.DrawRectangle(
                0, int(vy + vh), int(host_w), int(host_h - (vy + vh) + 1), rl.BLACK
            )

    def update(self, dt: float) -> None:
        """Step camera dead-zone, smoothing, clamping, and host size sync."""
        if dt < 0.0 or not isfinite(dt):
            raise ValueError("camera dt must be finite and non-negative")
        self._sync_host_surface()

        tx, ty, trot = self._sample_desired_pose(interpolated=False)
        if not self._smoothing_initialized:
            self._smoothed_pos = self._clamp_focus(tx, ty)
            self._smoothed_rot = trot
            self._smoothing_initialized = True
            return

        cur_x, cur_y = self._smoothed_pos
        goal_x, goal_y = tx, ty
        if self._dead_zone is not None:
            half_w = self._dead_zone[0] * 0.5
            half_h = self._dead_zone[1] * 0.5
            dx = tx - cur_x
            dy = ty - cur_y
            goal_x = (
                tx - (half_w if dx > 0.0 else -half_w) if abs(dx) > half_w else cur_x
            )
            goal_y = (
                ty - (half_h if dy > 0.0 else -half_h) if abs(dy) > half_h else cur_y
            )

        if self.position_smoothing_speed > 0.0:
            nx = _exp_smooth(cur_x, goal_x, self.position_smoothing_speed, dt)
            ny = _exp_smooth(cur_y, goal_y, self.position_smoothing_speed, dt)
        else:
            nx, ny = goal_x, goal_y

        if self.rotation_smoothing_speed > 0.0:
            nrot = _exp_smooth_angle_deg(
                self._smoothed_rot, trot, self.rotation_smoothing_speed, dt
            )
        else:
            nrot = trot

        self._smoothed_pos = self._clamp_focus(nx, ny)
        self._smoothed_rot = nrot

    def _sync_rl_camera(self, target: RenderTexture | None = None) -> rl.Camera2D:
        self._sync_host_surface(target)
        fx, fy, rot = self._effective_pose(interpolated=True)
        eff_zoom = self.calculate_zoom()
        cx, cy = self._screen_center
        if self._rl_camera is None:
            self._rl_camera = rl.ffi.new("Camera2D *")[0]
        cam = self._rl_camera
        cam.offset.x = float(cx)
        cam.offset.y = float(cy)
        cam.target.x = float(fx)
        cam.target.y = float(fy)
        cam.rotation = float(rot)
        cam.zoom = float(eff_zoom)
        return cam

    def start_frame(self) -> None:
        """Enter raylib 2D camera mode using the current interpolated pose."""
        cam = self._sync_rl_camera()
        window = self.one_or_none("@Window", scope="global")
        if (
            window is not None
            and getattr(window, "is_virtual_active", False)
            and getattr(window, "stretch_mode", None) == "canvas_items"
        ):
            rl.rlDrawRenderBatchActive()
            combined = rl.MatrixMultiply(
                rl.GetCameraMatrix2D(cam),
                window.virtual_matrix(),
            )
            rl.rlSetMatrixModelview(combined)
            return
        rl.BeginMode2D(cam)

    def end_frame(self) -> None:
        """Exit raylib 2D camera mode."""
        window = self.one_or_none("@Window", scope="global")
        if (
            window is not None
            and getattr(window, "is_virtual_active", False)
            and getattr(window, "stretch_mode", None) == "canvas_items"
        ):
            window.apply_virtual_matrix()
            return
        rl.EndMode2D()

    def world_to_screen(self, world_x: float, world_y: float) -> Vec2Type:
        """Convert world coordinates ``(world_x, world_y)`` to screen pixels."""
        self._sync_host_surface()
        fx, fy, rot = self._effective_pose(interpolated=True)
        eff_zoom = self.calculate_zoom()
        cx, cy = self._screen_center
        dx = float(world_x) - fx
        dy = float(world_y) - fy
        if rot != 0.0:
            rad = math.radians(rot)
            cos_r = math.cos(rad)
            sin_r = math.sin(rad)
            rx = dx * cos_r - dy * sin_r
            ry = dx * sin_r + dy * cos_r
        else:
            rx, ry = dx, dy
        return (rx * eff_zoom + cx, ry * eff_zoom + cy)

    def screen_to_world(self, screen_x: float, screen_y: float) -> Vec2Type:
        """Convert screen pixel coordinates ``(screen_x, screen_y)`` to world space."""
        self._sync_host_surface()
        fx, fy, rot = self._effective_pose(interpolated=True)
        eff_zoom = self.calculate_zoom()
        cx, cy = self._screen_center
        ux = (float(screen_x) - cx) / eff_zoom
        uy = (float(screen_y) - cy) / eff_zoom
        if rot != 0.0:
            rad = math.radians(rot)
            cos_r = math.cos(rad)
            sin_r = math.sin(rad)
            dx = ux * cos_r + uy * sin_r
            dy = -ux * sin_r + uy * cos_r
        else:
            dx, dy = ux, uy
        return (dx + fx, dy + fy)

    def get_view_rect(self) -> RectType:
        """Return world-space ``(left, top, right, bottom)`` enclosing the viewport."""
        self._sync_host_surface()
        x, y, width, height = self._viewport
        c0 = self.screen_to_world(x, y)
        c1 = self.screen_to_world(x + width, y)
        c2 = self.screen_to_world(x, y + height)
        c3 = self.screen_to_world(x + width, y + height)
        xs = (c0[0], c1[0], c2[0], c3[0])
        ys = (c0[1], c1[1], c2[1], c3[1])
        return (min(xs), min(ys), max(xs), max(ys))
