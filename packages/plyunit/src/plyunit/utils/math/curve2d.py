"""``Curve2D``: cubic Bezier / polyline curve with baked arc-length lookup."""

from __future__ import annotations

import bisect
import math
from collections.abc import Sequence
from dataclasses import dataclass

from plyunit.core.types import Vec2Type
from plyunit.utils.math.utils import finite_float

__all__ = ("Curve2D", "CurvePoint2D")


@dataclass(frozen=True, slots=True)
class CurvePoint2D:
    """Control point on a :class:`Curve2D` with relative Bezier handles."""

    position: Vec2Type
    in_handle: Vec2Type = (0.0, 0.0)
    out_handle: Vec2Type = (0.0, 0.0)


def _eval_cubic(
    p0: Vec2Type, p1: Vec2Type, p2: Vec2Type, p3: Vec2Type, t: float
) -> Vec2Type:
    mt = 1.0 - t
    mt2 = mt * mt
    t2 = t * t
    a = mt2 * mt
    b = 3.0 * mt2 * t
    c = 3.0 * mt * t2
    d = t2 * t
    return (
        a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0],
        a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1],
    )


def _eval_cubic_derivative(
    p0: Vec2Type, p1: Vec2Type, p2: Vec2Type, p3: Vec2Type, t: float
) -> Vec2Type:
    mt = 1.0 - t
    a = 3.0 * mt * mt
    b = 6.0 * mt * t
    c = 3.0 * t * t
    return (
        a * (p1[0] - p0[0]) + b * (p2[0] - p1[0]) + c * (p3[0] - p2[0]),
        a * (p1[1] - p0[1]) + b * (p2[1] - p1[1]) + c * (p3[1] - p2[1]),
    )


def _is_straight_segment(a: CurvePoint2D, b: CurvePoint2D) -> bool:
    return (
        a.out_handle[0] == 0.0
        and a.out_handle[1] == 0.0
        and b.in_handle[0] == 0.0
        and b.in_handle[1] == 0.0
    )


def _validate_vec2(v: Vec2Type, label: str) -> Vec2Type:
    return (finite_float(v[0], f"{label}[0]"), finite_float(v[1], f"{label}[1]"))


def _validate_interval(bake_interval: float) -> float:
    iv = finite_float(bake_interval, "bake_interval")
    if iv <= 0.0:
        raise ValueError("Curve2D bake_interval must be > 0")
    return iv


class Curve2D:
    """2D piecewise cubic Bezier curve with lazy baked arc-length LUT."""

    def __init__(
        self,
        *,
        points: Sequence[CurvePoint2D] = (),
        closed: bool = False,
        bake_interval: float = 5.0,
    ) -> None:
        self._points: list[CurvePoint2D] = [
            CurvePoint2D(
                position=_validate_vec2(p.position, "position"),
                in_handle=_validate_vec2(p.in_handle, "in_handle"),
                out_handle=_validate_vec2(p.out_handle, "out_handle"),
            )
            for p in points
        ]
        self._closed: bool = bool(closed)
        self._bake_interval: float = _validate_interval(bake_interval)
        self._dirty: bool = True
        self._baked_points: tuple[Vec2Type, ...] = ()
        self._baked_distances: list[float] = []
        self._baked_length: float = 0.0

    @property
    def closed(self) -> bool:
        return self._closed

    @closed.setter
    def closed(self, value: bool) -> None:
        flag = bool(value)
        if flag != self._closed:
            self._closed = flag
            self._dirty = True

    @property
    def bake_interval(self) -> float:
        return self._bake_interval

    @bake_interval.setter
    def bake_interval(self, value: float) -> None:
        iv = _validate_interval(value)
        if iv != self._bake_interval:
            self._bake_interval = iv
            self._dirty = True

    @property
    def point_count(self) -> int:
        return len(self._points)

    def _segment_count(self) -> int:
        n = len(self._points)
        if n < 2:
            return 0
        return n if self._closed else n - 1

    def _segment_control_points(
        self, seg_idx: int
    ) -> tuple[Vec2Type, Vec2Type, Vec2Type, Vec2Type]:
        n = len(self._points)
        a = self._points[seg_idx]
        b = self._points[(seg_idx + 1) % n]
        p0 = a.position
        p3 = b.position
        p1 = (p0[0] + a.out_handle[0], p0[1] + a.out_handle[1])
        p2 = (p3[0] + b.in_handle[0], p3[1] + b.in_handle[1])
        return p0, p1, p2, p3

    def add_point(
        self,
        position: Vec2Type,
        *,
        in_handle: Vec2Type = (0.0, 0.0),
        out_handle: Vec2Type = (0.0, 0.0),
        index: int = -1,
    ) -> None:
        pt = CurvePoint2D(
            position=_validate_vec2(position, "position"),
            in_handle=_validate_vec2(in_handle, "in_handle"),
            out_handle=_validate_vec2(out_handle, "out_handle"),
        )
        if index < 0 or index >= len(self._points):
            self._points.append(pt)
        else:
            self._points.insert(index, pt)
        self._dirty = True

    def set_point_position(self, index: int, position: Vec2Type) -> None:
        pt = self._points[index]
        self._points[index] = CurvePoint2D(
            position=_validate_vec2(position, "position"),
            in_handle=pt.in_handle,
            out_handle=pt.out_handle,
        )
        self._dirty = True

    def set_point_handles(
        self,
        index: int,
        *,
        in_handle: Vec2Type,
        out_handle: Vec2Type,
    ) -> None:
        pt = self._points[index]
        self._points[index] = CurvePoint2D(
            position=pt.position,
            in_handle=_validate_vec2(in_handle, "in_handle"),
            out_handle=_validate_vec2(out_handle, "out_handle"),
        )
        self._dirty = True

    def remove_point(self, index: int) -> None:
        del self._points[index]
        self._dirty = True

    def clear_points(self) -> None:
        self._points.clear()
        self._dirty = True

    def _ensure_baked(self) -> None:
        if not self._dirty:
            return
        self._dirty = False
        n_seg = self._segment_count()
        if n_seg == 0:
            self._baked_points = (
                (self._points[0].position,) if len(self._points) == 1 else ()
            )
            self._baked_distances = [0.0] if len(self._points) == 1 else []
            self._baked_length = 0.0
            return

        baked_pts: list[Vec2Type] = [self._points[0].position]
        baked_dists: list[float] = [0.0]
        total = 0.0
        n = len(self._points)

        for seg_idx in range(n_seg):
            a = self._points[seg_idx]
            b = self._points[(seg_idx + 1) % n]
            p0, p1, p2, p3 = self._segment_control_points(seg_idx)
            if _is_straight_segment(a, b):
                dx = p3[0] - p0[0]
                dy = p3[1] - p0[1]
                seg_len = math.hypot(dx, dy)
                steps = max(1, math.ceil(seg_len / self._bake_interval))
                for s in range(1, steps + 1):
                    t = s / steps
                    pt = (p0[0] + dx * t, p0[1] + dy * t)
                    prev = baked_pts[-1]
                    total += math.hypot(pt[0] - prev[0], pt[1] - prev[1])
                    baked_pts.append(pt)
                    baked_dists.append(total)
            else:
                # Upper bound using control polygon length.
                poly_len = (
                    math.hypot(p1[0] - p0[0], p1[1] - p0[1])
                    + math.hypot(p2[0] - p1[0], p2[1] - p1[1])
                    + math.hypot(p3[0] - p2[0], p3[1] - p2[1])
                )
                steps = max(4, math.ceil(poly_len / self._bake_interval))
                for s in range(1, steps + 1):
                    t = s / steps
                    pt = _eval_cubic(p0, p1, p2, p3, t)
                    prev = baked_pts[-1]
                    total += math.hypot(pt[0] - prev[0], pt[1] - prev[1])
                    baked_pts.append(pt)
                    baked_dists.append(total)

        self._baked_points = tuple(baked_pts)
        self._baked_distances = baked_dists
        self._baked_length = total

    def get_baked_length(self) -> float:
        """Return total baked arc length of the curve."""
        self._ensure_baked()
        return self._baked_length

    def get_baked_points(self) -> tuple[Vec2Type, ...]:
        """Return cached polyline samples along the curve."""
        self._ensure_baked()
        return self._baked_points

    def _normalize_distance(self, distance: float) -> float:
        length = self._baked_length
        if length <= 0.0:
            return 0.0
        d = finite_float(distance, "distance")
        if self._closed:
            return d % length
        if d <= 0.0:
            return 0.0
        if d >= length:
            return length
        return d

    def sample_t(self, t: float) -> Vec2Type:
        """Evaluate the curve at normalized parameter ``t`` in ``[0, 1]``."""
        n_seg = self._segment_count()
        if n_seg == 0:
            return self._points[0].position if self._points else (0.0, 0.0)
        tt = finite_float(t, "t")
        if self._closed:
            tt %= 1.0
        else:
            tt = max(0.0, min(1.0, tt))
        scaled = tt * n_seg
        seg_idx = min(int(scaled), n_seg - 1)
        local_t = scaled - seg_idx
        p0, p1, p2, p3 = self._segment_control_points(seg_idx)
        return _eval_cubic(p0, p1, p2, p3, local_t)

    def sample_distance(self, distance: float, *, cubic: bool = True) -> Vec2Type:
        """Sample position at arc-length ``distance`` along the baked LUT."""
        self._ensure_baked()
        pts = self._baked_points
        dists = self._baked_distances
        if not pts:
            return (0.0, 0.0)
        if len(pts) == 1 or self._baked_length <= 0.0:
            return pts[0]

        d = self._normalize_distance(distance)
        idx = bisect.bisect_right(dists, d) - 1
        idx = max(0, min(idx, len(pts) - 2))
        d0 = dists[idx]
        d1 = dists[idx + 1]
        span = d1 - d0
        f = (d - d0) / span if span > 1e-9 else 0.0
        if not cubic or len(pts) < 4:
            p0 = pts[idx]
            p1 = pts[idx + 1]
            return (p0[0] + (p1[0] - p0[0]) * f, p0[1] + (p1[1] - p0[1]) * f)

        # Catmull-Rom smoothing over baked points for smooth cubic sampling.
        n = len(pts)
        p_m1 = pts[(idx - 1) % n] if self._closed else pts[max(0, idx - 1)]
        p_0 = pts[idx]
        p_1 = pts[idx + 1]
        p_2 = pts[(idx + 2) % n] if self._closed else pts[min(n - 1, idx + 2)]
        f2 = f * f
        f3 = f2 * f
        x = 0.5 * (
            (2.0 * p_0[0])
            + (-p_m1[0] + p_1[0]) * f
            + (2.0 * p_m1[0] - 5.0 * p_0[0] + 4.0 * p_1[0] - p_2[0]) * f2
            + (-p_m1[0] + 3.0 * p_0[0] - 3.0 * p_1[0] + p_2[0]) * f3
        )
        y = 0.5 * (
            (2.0 * p_0[1])
            + (-p_m1[1] + p_1[1]) * f
            + (2.0 * p_m1[1] - 5.0 * p_0[1] + 4.0 * p_1[1] - p_2[1]) * f2
            + (-p_m1[1] + 3.0 * p_0[1] - 3.0 * p_1[1] + p_2[1]) * f3
        )
        return (x, y)

    def sample_tangent(self, distance: float) -> Vec2Type:
        """Return unit tangent vector at arc-length ``distance``."""
        self._ensure_baked()
        pts = self._baked_points
        dists = self._baked_distances
        if len(pts) < 2 or self._baked_length <= 0.0:
            n_seg = self._segment_count()
            if n_seg > 0:
                p0, p1, p2, p3 = self._segment_control_points(0)
                dx, dy = _eval_cubic_derivative(p0, p1, p2, p3, 0.0)
                mag = math.hypot(dx, dy)
                if mag > 1e-9:
                    return (dx / mag, dy / mag)
            return (1.0, 0.0)

        d = self._normalize_distance(distance)
        idx = bisect.bisect_right(dists, d) - 1
        idx = max(0, min(idx, len(pts) - 2))
        p0 = pts[idx]
        p1 = pts[idx + 1]
        dx = p1[0] - p0[0]
        dy = p1[1] - p0[1]
        mag = math.hypot(dx, dy)
        if mag <= 1e-9:
            return (1.0, 0.0)
        return (dx / mag, dy / mag)

    def sample_normal(self, distance: float) -> Vec2Type:
        """Return unit left-hand perpendicular normal at arc-length ``distance``."""
        tx, ty = self.sample_tangent(distance)
        return (-ty, tx)

    def closest_distance(self, point: Vec2Type) -> float:
        """Return the baked arc-length distance of the closest point on the curve."""
        self._ensure_baked()
        pts = self._baked_points
        dists = self._baked_distances
        if len(pts) < 2:
            return 0.0
        px = finite_float(point[0], "point[0]")
        py = finite_float(point[1], "point[1]")

        best_d2 = float("inf")
        best_dist = 0.0
        for i in range(len(pts) - 1):
            ax, ay = pts[i]
            bx, by = pts[i + 1]
            vx = bx - ax
            vy = by - ay
            len2 = vx * vx + vy * vy
            if len2 <= 1e-12:
                t = 0.0
            else:
                t = max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy) / len2))
            cx = ax + vx * t
            cy = ay + vy * t
            d2 = (px - cx) * (px - cx) + (py - cy) * (py - cy)
            if d2 < best_d2:
                best_d2 = d2
                best_dist = dists[i] + (dists[i + 1] - dists[i]) * t
        return best_dist

    def closest_point(self, point: Vec2Type) -> Vec2Type:
        """Return the closest point on the baked curve to ``point``."""
        return self.sample_distance(self.closest_distance(point), cubic=False)
