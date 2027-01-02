"""Interactive ImGui draw-list editor for per-tile collision shapes.

Supports:
- ``box``: 8 resize handles (corners + edges), interior drag to move offset,
  and a quick ``Full Tile`` snap button.
- ``circle``: center drag handle (``offset``) and perimeter drag handle
  (``radius``).
- ``polygon``: drag vertex handles, click empty area to append a vertex,
  right-click a vertex to remove it (minimum 3 vertices enforced), plus a
  live concavity / self-intersection hint.

Dragging updates a live local working copy and commits exactly ONE
``SetTilePhysicsCommand`` on mouse release so undo/redo stays clean.
"""

from __future__ import annotations

import copy
import math
from collections.abc import Callable
from typing import Any

from imgui_bundle import imgui

from scripts.core.models.map_document import (
    TilePhysicsModel,
    default_box_shape,
    default_circle_shape,
    default_polygon_shape,
)
from scripts.ui import widgets
from scripts.ui.modals.asset_picker import compute_texture_uvs

__all__ = ("PhysicsShapeEditor",)

_CANVAS_HEIGHT = 210.0
_HANDLE_RADIUS = 5.0
_HIT_RADIUS = 9.0


def _col_u32(r: float, g: float, b: float, a: float) -> int:
    return imgui.get_color_u32(imgui.ImVec4(r, g, b, a))


_COL_BG = (0.06, 0.09, 0.14, 1.0)
_COL_CELL = (0.22, 0.29, 0.39, 0.85)
_COL_GRID = (0.55, 0.62, 0.72, 0.18)
_COL_SOLID = (0.13, 0.83, 0.93, 1.0)
_COL_SOLID_FILL = (0.13, 0.83, 0.93, 0.20)
_COL_ONEWAY = (0.96, 0.62, 0.04, 1.0)
_COL_ONEWAY_FILL = (0.96, 0.62, 0.04, 0.22)
_COL_HANDLE = (0.95, 0.97, 1.0, 1.0)
_COL_HANDLE_ACTIVE = (0.93, 0.28, 0.60, 1.0)
_COL_WARN = (0.96, 0.62, 0.04, 1.0)


def _snap_val(value: float, snap_px: int) -> float:
    if snap_px <= 0:
        return round(value, 2)
    return float(round(value / snap_px) * snap_px)


def _polygon_is_convex(verts: list[list[float]]) -> bool:
    if len(verts) < 3:
        return False
    sign = 0
    n = len(verts)
    for i in range(n):
        p0 = verts[i]
        p1 = verts[(i + 1) % n]
        p2 = verts[(i + 2) % n]
        cross = (p1[0] - p0[0]) * (p2[1] - p1[1]) - (p1[1] - p0[1]) * (p2[0] - p1[0])
        if abs(cross) < 1e-5:
            continue
        cur = 1 if cross > 0 else -1
        if sign == 0:
            sign = cur
        elif cur != sign:
            return False
    return sign != 0


def _segments_intersect(
    a: list[float], b: list[float], c: list[float], d: list[float]
) -> bool:
    def _orient(p: list[float], q: list[float], r: list[float]) -> float:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    o1 = _orient(a, b, c)
    o2 = _orient(a, b, d)
    o3 = _orient(c, d, a)
    o4 = _orient(c, d, b)
    return (o1 * o2 < -1e-6) and (o3 * o4 < -1e-6)


def _polygon_self_intersects(verts: list[list[float]]) -> bool:
    n = len(verts)
    if n < 4:
        return False
    for i in range(n):
        a, b = verts[i], verts[(i + 1) % n]
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            c, d = verts[j], verts[(j + 1) % n]
            if _segments_intersect(a, b, c, d):
                return True
    return False


class PhysicsShapeEditor:
    """Interactive visual shape editor rendered over a zoomed tile preview."""

    def __init__(self) -> None:
        self.snap_px: int = 1
        self._drag_gid: int | None = None
        self._drag_mode: str | None = None
        self._drag_start_shape: dict[str, Any] | None = None
        self._drag_start_local: tuple[float, float] = (0.0, 0.0)
        self._live_shape: dict[str, Any] | None = None
        self._vertex_index: int = -1

    def cancel(self) -> None:
        self._drag_gid = None
        self._drag_mode = None
        self._drag_start_shape = None
        self._live_shape = None
        self._vertex_index = -1

    def draw(
        self,
        *,
        gid: int,
        physics: TilePhysicsModel,
        tile_size: tuple[int, int],
        texture: object | None,
        snap_px: int | None = None,
        on_snap_change: Callable[[int], None] | None = None,
    ) -> dict[str, Any] | None:
        """Draw editor widget; return committed new shape dict when edited."""
        tw = max(1, tile_size[0])
        th = max(1, tile_size[1])

        if snap_px is not None:
            self.snap_px = max(0, snap_px)

        if self._drag_gid is not None and self._drag_gid != gid:
            self.cancel()

        # Snap selector row
        imgui.text_disabled("Snap:")
        for label, step in (("Free", 0), ("1px", 1), ("2px", 2), ("4px", 4)):
            imgui.same_line()
            selected = self.snap_px == step
            if widgets.toggle_icon_button(
                selected,
                icon_active="",
                icon_inactive="",
                label_active=label,
                label_inactive=label,
                id_suffix=f"phys_snap_{step}",
                tooltip_active=f"Grid snap: {label}",
                tooltip_inactive=f"Set grid snap to {label}",
                transparent=not selected,
            ):
                self.snap_px = step
                if on_snap_change is not None:
                    on_snap_change(step)

        committed: dict[str, Any] | None = None
        active_shape = (
            self._live_shape
            if (self._drag_gid == gid and self._live_shape is not None)
            else physics.shape
        )
        kind = active_shape.get("kind", "box")

        if kind == "box":
            imgui.same_line()
            if widgets.button("Full Tile", tooltip="Snap box to full tile bounds"):
                committed = default_box_shape(tw, th)

        avail_w = max(160.0, imgui.get_content_region_avail().x)
        canvas_pos = imgui.get_cursor_screen_pos()
        canvas_size = imgui.ImVec2(avail_w, _CANVAS_HEIGHT)
        imgui.invisible_button(f"##phys_canvas_{gid}", canvas_size)
        is_hovered = imgui.is_item_hovered()

        # Determine native texture size for oversized overhang guides
        uv0 = uv1 = None
        src_w, src_h = float(tw), float(th)
        if texture is not None:
            uv0, uv1, src_w, src_h = compute_texture_uvs(texture)

        display_w = max(float(tw), src_w)
        display_h = max(float(th), src_h)
        pad = 22.0
        scale = min(
            max(1.0, (avail_w - pad * 2.0) / display_w),
            max(1.0, (_CANVAS_HEIGHT - pad * 2.0) / display_h),
        )
        # Anchor cell bottom-left aligned with image bottom-left
        content_w = display_w * scale
        content_h = display_h * scale
        content_x = canvas_pos.x + (avail_w - content_w) * 0.5
        content_y = canvas_pos.y + (_CANVAS_HEIGHT - content_h) * 0.5

        cell_x0 = content_x
        cell_y0 = content_y + (display_h - float(th)) * scale
        cell_x1 = cell_x0 + float(tw) * scale
        cell_y1 = cell_y0 + float(th) * scale

        def to_screen(lx: float, ly: float) -> imgui.ImVec2:
            return imgui.ImVec2(cell_x0 + lx * scale, cell_y0 + ly * scale)

        def to_local(sx: float, sy: float) -> tuple[float, float]:
            return ((sx - cell_x0) / scale, (sy - cell_y0) / scale)

        dl = imgui.get_window_draw_list()
        dl.add_rect_filled(
            canvas_pos,
            imgui.ImVec2(canvas_pos.x + avail_w, canvas_pos.y + _CANVAS_HEIGHT),
            _col_u32(*_COL_BG),
            4.0,
        )
        dl.push_clip_rect(
            canvas_pos,
            imgui.ImVec2(canvas_pos.x + avail_w, canvas_pos.y + _CANVAS_HEIGHT),
            True,
        )

        # Draw tile texture preview (bottom-left anchored to match TileMapNode)
        if texture is not None and uv0 is not None and uv1 is not None:
            raw_tex = texture.raw_texture  # type: ignore[attr-defined]
            img_x0 = cell_x0
            img_y1 = cell_y1
            img_x1 = img_x0 + src_w * scale
            img_y0 = img_y1 - src_h * scale
            dl.add_image(
                imgui.ImTextureRef(raw_tex.id),
                imgui.ImVec2(img_x0, img_y0),
                imgui.ImVec2(img_x1, img_y1),
                uv0,
                uv1,
            )

        # Pixel grid inside tile cell when sufficiently zoomed
        if scale >= 5.0:
            grid_col = _col_u32(*_COL_GRID)
            for px in range(1, tw):
                gx = cell_x0 + px * scale
                dl.add_line(
                    imgui.ImVec2(gx, cell_y0), imgui.ImVec2(gx, cell_y1), grid_col
                )
            for py in range(1, th):
                gy = cell_y0 + py * scale
                dl.add_line(
                    imgui.ImVec2(cell_x0, gy), imgui.ImVec2(cell_x1, gy), grid_col
                )

        # Tile cell outline
        dl.add_rect(
            imgui.ImVec2(cell_x0, cell_y0),
            imgui.ImVec2(cell_x1, cell_y1),
            _col_u32(*_COL_CELL),
            rounding=0.0,
            flags=0,
            thickness=1.2,
        )

        line_col = _col_u32(*(_COL_ONEWAY if physics.is_one_way else _COL_SOLID))
        fill_col = _col_u32(
            *(_COL_ONEWAY_FILL if physics.is_one_way else _COL_SOLID_FILL)
        )

        mouse = imgui.get_io().mouse_pos
        local_mouse = to_local(mouse.x, mouse.y)
        left_clicked = is_hovered and imgui.is_mouse_clicked(imgui.MouseButton_.left)
        right_clicked = is_hovered and imgui.is_mouse_clicked(imgui.MouseButton_.right)
        left_down = imgui.is_mouse_down(imgui.MouseButton_.left)
        left_released = imgui.is_mouse_released(imgui.MouseButton_.left)

        if kind == "box":
            res = self._interact_box(
                dl=dl,
                gid=gid,
                shape=active_shape,
                to_screen=to_screen,
                mouse=mouse,
                local_mouse=local_mouse,
                left_clicked=left_clicked,
                left_down=left_down,
                left_released=left_released,
                line_col=line_col,
                fill_col=fill_col,
            )
            if res is not None:
                committed = res
        elif kind == "circle":
            res = self._interact_circle(
                dl=dl,
                gid=gid,
                shape=active_shape,
                scale=scale,
                to_screen=to_screen,
                mouse=mouse,
                local_mouse=local_mouse,
                left_clicked=left_clicked,
                left_down=left_down,
                left_released=left_released,
                line_col=line_col,
                fill_col=fill_col,
            )
            if res is not None:
                committed = res
        elif kind == "polygon":
            res = self._interact_polygon(
                dl=dl,
                gid=gid,
                shape=active_shape,
                to_screen=to_screen,
                mouse=mouse,
                local_mouse=local_mouse,
                left_clicked=left_clicked,
                right_clicked=right_clicked,
                left_down=left_down,
                left_released=left_released,
                line_col=line_col,
                fill_col=fill_col,
            )
            if res is not None:
                committed = res

        dl.pop_clip_rect()

        # Polygon geometry hints
        if kind == "polygon":
            verts = active_shape.get("vertices", [])
            if _polygon_self_intersects(verts):
                imgui.text_colored(
                    imgui.ImVec4(*_COL_WARN), "Polygon edges self-intersect."
                )
            elif not _polygon_is_convex(verts):
                imgui.text_colored(
                    imgui.ImVec4(*_COL_WARN), "Polygon is concave (convex recommended)."
                )
            else:
                imgui.text_disabled(
                    "Click empty: add vertex | Right-click vertex: delete"
                )
        elif kind == "circle":
            imgui.text_disabled("Drag center to move | Drag rim handle to resize")
        else:
            imgui.text_disabled("Drag handles to resize | Drag inside to move")

        return committed

    def _begin_drag(
        self,
        gid: int,
        mode: str,
        shape: dict[str, Any],
        local_mouse: tuple[float, float],
        *,
        vertex_index: int = -1,
    ) -> None:
        self._drag_gid = gid
        self._drag_mode = mode
        self._drag_start_shape = copy.deepcopy(shape)
        self._live_shape = copy.deepcopy(shape)
        self._drag_start_local = local_mouse
        self._vertex_index = vertex_index

    def _draw_handle(self, dl: Any, pos: imgui.ImVec2, *, active: bool) -> None:
        dl.add_circle_filled(
            pos,
            _HANDLE_RADIUS,
            _col_u32(*(_COL_HANDLE_ACTIVE if active else _COL_HANDLE)),
        )
        dl.add_circle(pos, _HANDLE_RADIUS, _col_u32(*_COL_BG), 0, 1.4)

    def _interact_box(
        self,
        *,
        dl: Any,
        gid: int,
        shape: dict[str, Any],
        to_screen: Any,
        mouse: imgui.ImVec2,
        local_mouse: tuple[float, float],
        left_clicked: bool,
        left_down: bool,
        left_released: bool,
        line_col: int,
        fill_col: int,
    ) -> dict[str, Any] | None:
        ox, oy = (
            float(shape.get("offset", (0.0, 0.0))[0]),
            float(shape.get("offset", (0.0, 0.0))[1]),
        )
        sw, sh = (
            float(shape.get("size", (16.0, 16.0))[0]),
            float(shape.get("size", (16.0, 16.0))[1]),
        )

        handles = {
            "nw": (ox, oy),
            "n": (ox + sw * 0.5, oy),
            "ne": (ox + sw, oy),
            "e": (ox + sw, oy + sh * 0.5),
            "se": (ox + sw, oy + sh),
            "s": (ox + sw * 0.5, oy + sh),
            "sw": (ox, oy + sh),
            "w": (ox, oy + sh * 0.5),
        }

        if left_clicked and self._drag_mode is None:
            for name, (hx, hy) in handles.items():
                sp = to_screen(hx, hy)
                if math.hypot(mouse.x - sp.x, mouse.y - sp.y) <= _HIT_RADIUS:
                    self._begin_drag(gid, name, shape, local_mouse)
                    break
            else:
                if ox <= local_mouse[0] <= ox + sw and oy <= local_mouse[1] <= oy + sh:
                    self._begin_drag(gid, "move", shape, local_mouse)

        committed: dict[str, Any] | None = None
        if (
            self._drag_gid == gid
            and self._drag_mode is not None
            and self._drag_start_shape is not None
        ):
            base_ox, base_oy = (
                float(self._drag_start_shape["offset"][0]),
                float(self._drag_start_shape["offset"][1]),
            )
            base_sw, base_sh = (
                float(self._drag_start_shape["size"][0]),
                float(self._drag_start_shape["size"][1]),
            )
            dx = local_mouse[0] - self._drag_start_local[0]
            dy = local_mouse[1] - self._drag_start_local[1]
            mode = self._drag_mode
            x0, y0, x1, y1 = base_ox, base_oy, base_ox + base_sw, base_oy + base_sh

            if mode == "move":
                nx = _snap_val(base_ox + dx, self.snap_px)
                ny = _snap_val(base_oy + dy, self.snap_px)
                x0, y0, x1, y1 = nx, ny, nx + base_sw, ny + base_sh
            else:
                if "w" in mode:
                    x0 = min(x1 - 1.0, _snap_val(base_ox + dx, self.snap_px))
                if "e" in mode:
                    x1 = max(x0 + 1.0, _snap_val(base_ox + base_sw + dx, self.snap_px))
                if "n" in mode:
                    y0 = min(y1 - 1.0, _snap_val(base_oy + dy, self.snap_px))
                if "s" in mode:
                    y1 = max(y0 + 1.0, _snap_val(base_oy + base_sh + dy, self.snap_px))

            self._live_shape = {
                "kind": "box",
                "offset": [x0, y0],
                "size": [max(1.0, x1 - x0), max(1.0, y1 - y0)],
            }
            ox, oy = x0, y0
            sw, sh = x1 - x0, y1 - y0
            handles = {
                "nw": (ox, oy),
                "n": (ox + sw * 0.5, oy),
                "ne": (ox + sw, oy),
                "e": (ox + sw, oy + sh * 0.5),
                "se": (ox + sw, oy + sh),
                "s": (ox + sw * 0.5, oy + sh),
                "sw": (ox, oy + sh),
                "w": (ox, oy + sh * 0.5),
            }

            if left_released or not left_down:
                if self._live_shape != self._drag_start_shape:
                    committed = copy.deepcopy(self._live_shape)
                self.cancel()

        p0 = to_screen(ox, oy)
        p1 = to_screen(ox + sw, oy + sh)
        dl.add_rect_filled(p0, p1, fill_col)
        dl.add_rect(p0, p1, line_col, rounding=0.0, flags=0, thickness=2.0)
        for name, (hx, hy) in handles.items():
            self._draw_handle(
                dl,
                to_screen(hx, hy),
                active=(self._drag_mode == name and self._drag_gid == gid),
            )
        return committed

    def _interact_circle(
        self,
        *,
        dl: Any,
        gid: int,
        shape: dict[str, Any],
        scale: float,
        to_screen: Any,
        mouse: imgui.ImVec2,
        local_mouse: tuple[float, float],
        left_clicked: bool,
        left_down: bool,
        left_released: bool,
        line_col: int,
        fill_col: int,
    ) -> dict[str, Any] | None:
        ox, oy = (
            float(shape.get("offset", (8.0, 8.0))[0]),
            float(shape.get("offset", (8.0, 8.0))[1]),
        )
        rad = max(0.5, float(shape.get("radius", 4.0)))
        center_sp = to_screen(ox, oy)
        rim_sp = to_screen(ox + rad, oy)

        if left_clicked and self._drag_mode is None:
            if math.hypot(mouse.x - rim_sp.x, mouse.y - rim_sp.y) <= _HIT_RADIUS:
                self._begin_drag(gid, "circle_radius", shape, local_mouse)
            elif (
                math.hypot(mouse.x - center_sp.x, mouse.y - center_sp.y) <= _HIT_RADIUS
            ):
                self._begin_drag(gid, "circle_center", shape, local_mouse)

        committed: dict[str, Any] | None = None
        if (
            self._drag_gid == gid
            and self._drag_mode is not None
            and self._drag_start_shape is not None
        ):
            base_ox = float(self._drag_start_shape["offset"][0])
            base_oy = float(self._drag_start_shape["offset"][1])
            if self._drag_mode == "circle_center":
                dx = local_mouse[0] - self._drag_start_local[0]
                dy = local_mouse[1] - self._drag_start_local[1]
                ox = _snap_val(base_ox + dx, self.snap_px)
                oy = _snap_val(base_oy + dy, self.snap_px)
            elif self._drag_mode == "circle_radius":
                dist = math.hypot(local_mouse[0] - base_ox, local_mouse[1] - base_oy)
                rad = max(0.5, _snap_val(dist, self.snap_px))
            self._live_shape = {"kind": "circle", "offset": [ox, oy], "radius": rad}
            center_sp = to_screen(ox, oy)
            rim_sp = to_screen(ox + rad, oy)
            if left_released or not left_down:
                if self._live_shape != self._drag_start_shape:
                    committed = copy.deepcopy(self._live_shape)
                self.cancel()

        dl.add_circle_filled(center_sp, rad * scale, fill_col, 32)
        dl.add_circle(center_sp, rad * scale, line_col, 32, 2.0)
        dl.add_line(center_sp, rim_sp, line_col, 1.0)
        self._draw_handle(dl, center_sp, active=(self._drag_mode == "circle_center"))
        self._draw_handle(dl, rim_sp, active=(self._drag_mode == "circle_radius"))
        return committed

    def _interact_polygon(
        self,
        *,
        dl: Any,
        gid: int,
        shape: dict[str, Any],
        to_screen: Any,
        mouse: imgui.ImVec2,
        local_mouse: tuple[float, float],
        left_clicked: bool,
        right_clicked: bool,
        left_down: bool,
        left_released: bool,
        line_col: int,
        fill_col: int,
    ) -> dict[str, Any] | None:
        verts: list[list[float]] = [
            [float(v[0]), float(v[1])] for v in shape.get("vertices", [])
        ]
        committed: dict[str, Any] | None = None

        if right_clicked and len(verts) > 3:
            for idx, (vx, vy) in enumerate(verts):
                sp = to_screen(vx, vy)
                if math.hypot(mouse.x - sp.x, mouse.y - sp.y) <= _HIT_RADIUS:
                    verts = [v for i, v in enumerate(verts) if i != idx]
                    committed = {"kind": "polygon", "vertices": copy.deepcopy(verts)}
                    break

        if left_clicked and self._drag_mode is None and committed is None:
            for idx, (vx, vy) in enumerate(verts):
                sp = to_screen(vx, vy)
                if math.hypot(mouse.x - sp.x, mouse.y - sp.y) <= _HIT_RADIUS:
                    self._begin_drag(
                        gid, "poly_vert", shape, local_mouse, vertex_index=idx
                    )
                    break
            else:
                verts = [
                    *verts,
                    [
                        _snap_val(local_mouse[0], self.snap_px),
                        _snap_val(local_mouse[1], self.snap_px),
                    ],
                ]
                committed = {"kind": "polygon", "vertices": copy.deepcopy(verts)}

        if (
            self._drag_gid == gid
            and self._drag_mode == "poly_vert"
            and self._drag_start_shape is not None
        ):
            if 0 <= self._vertex_index < len(verts):
                verts[self._vertex_index] = [
                    _snap_val(local_mouse[0], self.snap_px),
                    _snap_val(local_mouse[1], self.snap_px),
                ]
            self._live_shape = {"kind": "polygon", "vertices": copy.deepcopy(verts)}
            if left_released or not left_down:
                if self._live_shape != self._drag_start_shape:
                    committed = copy.deepcopy(self._live_shape)
                self.cancel()

        if len(verts) >= 3:
            pts = [to_screen(vx, vy) for vx, vy in verts]
            if _polygon_is_convex(verts) and not _polygon_self_intersects(verts):
                dl.add_convex_poly_filled(pts, fill_col)
            dl.add_polyline(pts, line_col, 2.0, imgui.ImDrawFlags_.closed)

        for idx, (vx, vy) in enumerate(verts):
            self._draw_handle(
                dl,
                to_screen(vx, vy),
                active=(self._drag_mode == "poly_vert" and self._vertex_index == idx),
            )
        return committed


def shape_for_kind(kind: str, tile_w: int, tile_h: int) -> dict[str, Any]:
    """Return a clean default shape dict for ``box`` / ``circle`` / ``polygon``."""
    if kind == "circle":
        return default_circle_shape(tile_w, tile_h)
    if kind == "polygon":
        return default_polygon_shape(tile_w, tile_h)
    return default_box_shape(tile_w, tile_h)
