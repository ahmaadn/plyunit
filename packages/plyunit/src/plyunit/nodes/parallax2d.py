"""``Parallax2D``: camera-relative scroll scaling, autoscroll, and tiling subtree."""

from __future__ import annotations

from plyunit.core.types import Vec2Type
from plyunit.core.units.node_unit import NodeUnit
from plyunit.utils.math import clamp, finite_float

__all__ = ("Parallax2D",)


def _validate_repeat(repeat_size: Vec2Type, repeat_times: int) -> tuple[Vec2Type, int]:
    rx = finite_float(repeat_size[0], "repeat_size[0]")
    ry = finite_float(repeat_size[1], "repeat_size[1]")
    if rx < 0.0 or ry < 0.0:
        raise ValueError("Parallax2D repeat_size components must be >= 0")
    if isinstance(repeat_times, bool) or not isinstance(repeat_times, int):
        raise TypeError("Parallax2D repeat_times must be an int")
    if (rx > 0.0 or ry > 0.0) and repeat_times < 1:
        raise ValueError("Parallax2D repeat_times must be >= 1 when repeat_size > 0")
    if repeat_times < 1:
        repeat_times = 1
    return (rx, ry), repeat_times


def _validate_limits(
    limit_begin: Vec2Type | None, limit_end: Vec2Type | None
) -> tuple[Vec2Type | None, Vec2Type | None]:
    b = (
        (
            finite_float(limit_begin[0], "limit_begin[0]"),
            finite_float(limit_begin[1], "limit_begin[1]"),
        )
        if limit_begin is not None
        else None
    )
    e = (
        (
            finite_float(limit_end[0], "limit_end[0]"),
            finite_float(limit_end[1], "limit_end[1]"),
        )
        if limit_end is not None
        else None
    )
    if b is not None and e is not None and (b[0] > e[0] or b[1] > e[1]):
        raise ValueError("Parallax2D limit_begin must not exceed limit_end")
    return b, e


class Parallax2D(NodeUnit):
    """Shifts and optionally tiles its child subtree relative to the active camera.

    Offsets are applied purely to ``render_transform`` during render traversal
    so logical ``transform.local`` / ``transform.world`` remain untouched.
    """

    _is_parallax2d: bool = True

    def __init__(
        self,
        name: str | None = None,
        *,
        scroll_scale: Vec2Type,
        scroll_offset: Vec2Type = (0.0, 0.0),
        autoscroll: Vec2Type = (0.0, 0.0),
        repeat_size: Vec2Type = (0.0, 0.0),
        repeat_times: int = 1,
        limit_begin: Vec2Type | None = None,
        limit_end: Vec2Type | None = None,
        follow_viewport: bool = True,
        tags: set[str] | None = None,
    ) -> None:
        super().__init__(name=name, tags=tags)
        self.scroll_scale: Vec2Type = (
            finite_float(scroll_scale[0], "scroll_scale[0]"),
            finite_float(scroll_scale[1], "scroll_scale[1]"),
        )
        self.scroll_offset: Vec2Type = (
            finite_float(scroll_offset[0], "scroll_offset[0]"),
            finite_float(scroll_offset[1], "scroll_offset[1]"),
        )
        self.autoscroll: Vec2Type = (
            finite_float(autoscroll[0], "autoscroll[0]"),
            finite_float(autoscroll[1], "autoscroll[1]"),
        )
        r_size, r_times = _validate_repeat(repeat_size, repeat_times)
        self._repeat_size: Vec2Type = r_size
        self._repeat_times: int = r_times
        lb, le = _validate_limits(limit_begin, limit_end)
        self._limit_begin: Vec2Type | None = lb
        self._limit_end: Vec2Type | None = le
        self.follow_viewport: bool = bool(follow_viewport)
        self._autoscroll_accum: tuple[float, float] = (0.0, 0.0)

    @property
    def repeat_size(self) -> Vec2Type:
        return self._repeat_size

    @repeat_size.setter
    def repeat_size(self, value: Vec2Type) -> None:
        r_size, _ = _validate_repeat(value, self._repeat_times)
        self._repeat_size = r_size

    @property
    def repeat_times(self) -> int:
        return self._repeat_times

    @repeat_times.setter
    def repeat_times(self, value: int) -> None:
        _, r_times = _validate_repeat(self._repeat_size, value)
        self._repeat_times = r_times

    @property
    def limit_begin(self) -> Vec2Type | None:
        return self._limit_begin

    @limit_begin.setter
    def limit_begin(self, value: Vec2Type | None) -> None:
        lb, le = _validate_limits(value, self._limit_end)
        self._limit_begin = lb
        self._limit_end = le

    @property
    def limit_end(self) -> Vec2Type | None:
        return self._limit_end

    @limit_end.setter
    def limit_end(self, value: Vec2Type | None) -> None:
        lb, le = _validate_limits(self._limit_begin, value)
        self._limit_begin = lb
        self._limit_end = le

    def update(self, dt: float) -> None:
        """Advance continuous ``autoscroll`` accumulator in world units/sec."""
        ax, ay = self.autoscroll
        if ax == 0.0 and ay == 0.0:
            return
        nx = self._autoscroll_accum[0] + ax * dt
        ny = self._autoscroll_accum[1] + ay * dt
        rx, ry = self._repeat_size
        if rx > 0.0:
            nx %= rx
        if ry > 0.0:
            ny %= ry
        self._autoscroll_accum = (nx, ny)

    def compute_offset(self, camera_pos: Vec2Type) -> Vec2Type:
        """Compute render-space parallax translation for a given camera focus."""
        cx = float(camera_pos[0])
        cy = float(camera_pos[1])
        if self._limit_begin is not None:
            cx = max(cx, self._limit_begin[0])
            cy = max(cy, self._limit_begin[1])
        if self._limit_end is not None:
            cx = min(cx, self._limit_end[0])
            cy = min(cy, self._limit_end[1])

        base_ox = self.scroll_offset[0] + self._autoscroll_accum[0]
        base_oy = self.scroll_offset[1] + self._autoscroll_accum[1]
        if self.follow_viewport:
            ox = cx * (1.0 - self.scroll_scale[0]) + base_ox
            oy = cy * (1.0 - self.scroll_scale[1]) + base_oy
        else:
            ox = base_ox
            oy = base_oy

        if (
            not self.follow_viewport
            and self._limit_begin is not None
            and self._limit_end is not None
        ):
            ox = clamp(ox, self._limit_begin[0], self._limit_end[0])
            oy = clamp(oy, self._limit_begin[1], self._limit_end[1])

        rx, ry = self._repeat_size
        if rx > 0.0:
            anchor_x = cx if self.follow_viewport else 0.0
            ox = anchor_x + ((ox - anchor_x + rx * 0.5) % rx) - rx * 0.5
        if ry > 0.0:
            anchor_y = cy if self.follow_viewport else 0.0
            oy = anchor_y + ((oy - anchor_y + ry * 0.5) % ry) - ry * 0.5

        return (ox, oy)

    def tile_offsets(self, camera_pos: Vec2Type) -> list[tuple[float, float]]:
        """Return all ``(dx, dy)`` render translations for active repeat instances."""
        ox, oy = self.compute_offset(camera_pos)
        rx, ry = self._repeat_size
        count = self._repeat_times
        half = count // 2

        xs = (
            [ox + (i - half) * rx for i in range(count)]
            if rx > 0.0 and count > 1
            else [ox]
        )
        ys = (
            [oy + (j - half) * ry for j in range(count)]
            if ry > 0.0 and count > 1
            else [oy]
        )
        if len(xs) == 1 and len(ys) == 1:
            return [(xs[0], ys[0])]
        return [(dx, dy) for dy in ys for dx in xs]
