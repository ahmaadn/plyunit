"""Flyweight ParticleView with explicit native Rust batch methods."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from ._models import SpriteSheetAnimation
from ._registry import register_particle

if TYPE_CHECKING:
    from plyunit.handler import Texture2D

    from .service import ParticlePool

_TARGET_SINGLE = 0
_TARGET_RANGE = 1
_TARGET_GROUP = 2


class ParticleView:
    """Flyweight view executing explicit batch operations directly in Rust.

    Subclass this class and override :meth:`init` and :meth:`behave` using
    explicit batch methods (``set_acc_y``, ``set_size_random``,
    ``set_alpha_from_life``, ``add_vel_x_random``, etc.). Executes directly
    on native SoA storage without per-step Python index-list allocations.
    """

    __slots__ = ("_a", "_b", "_pool", "_tk")

    def __init__(self, pool: ParticlePool) -> None:
        self._pool = pool
        self._tk = _TARGET_SINGLE
        self._a = 0
        self._b = 0

    def _bind_single(self, index: int) -> ParticleView:
        self._tk = _TARGET_SINGLE
        self._a = index
        self._b = 0
        return self

    def _bind_range(self, start: int, stop: int) -> ParticleView:
        self._tk = _TARGET_RANGE
        self._a = start
        self._b = stop
        return self

    def _bind_group(self, group_slot: int) -> ParticleView:
        self._tk = _TARGET_GROUP
        self._a = group_slot
        self._b = 0
        return self

    def init(self) -> None:
        """Lifecycle hook called when particles are spawned."""

    def behave(self, dt: float) -> None:
        """Lifecycle hook called once per behavior group inside ``update(dt)``."""

    @property
    def count(self) -> int:
        """Number of particle slots currently bound to this view."""
        return self._pool._native.target_count(self._tk, self._a, self._b)

    def rand_uniform(self, low: float, high: float) -> float:
        """Generate a scalar uniform float using the pool's native RNG."""
        return self._pool._native.rand_uniform_scalar(low, high)

    def rand_int(self, low: int, high: int) -> int:
        """Generate a scalar integer in ``[low, high)`` using the native RNG."""
        return self._pool._native.rand_int_scalar(low, high)

    # --- Kinematics ---
    def set_pos(self, x: float, y: float) -> None:
        self._pool._native.set_pos(self._tk, self._a, self._b, x, y)

    def add_pos(self, dx: float, dy: float) -> None:
        self._pool._native.add_pos(self._tk, self._a, self._b, dx, dy)

    def set_vel(self, vx: float, vy: float) -> None:
        self._pool._native.set_vel(self._tk, self._a, self._b, vx, vy)

    def set_vel_x(self, value: float) -> None:
        self._pool._native.set_vel_x(self._tk, self._a, self._b, value)

    def set_vel_y(self, value: float) -> None:
        self._pool._native.set_vel_y(self._tk, self._a, self._b, value)

    def add_vel(self, dvx: float, dvy: float) -> None:
        self._pool._native.add_vel(self._tk, self._a, self._b, dvx, dvy)

    def add_vel_x(self, dv: float) -> None:
        self._pool._native.add_vel_x(self._tk, self._a, self._b, dv)

    def add_vel_y(self, dv: float) -> None:
        self._pool._native.add_vel_y(self._tk, self._a, self._b, dv)

    def mul_vel(self, sx: float, sy: float) -> None:
        self._pool._native.mul_vel(self._tk, self._a, self._b, sx, sy)

    # --- Physics ---
    def set_acc(self, ax: float, ay: float) -> None:
        self._pool._native.set_acc(self._tk, self._a, self._b, ax, ay)

    def set_acc_x(self, ax: float) -> None:
        self._pool._native.set_acc_x(self._tk, self._a, self._b, ax)

    def set_acc_y(self, ay: float) -> None:
        self._pool._native.set_acc_y(self._tk, self._a, self._b, ay)

    def set_vel_cap(self, cx: float, cy: float) -> None:
        self._pool._native.set_vel_cap(self._tk, self._a, self._b, cx, cy)

    def set_vel_cap_x(self, cx: float) -> None:
        self._pool._native.set_vel_cap_x(self._tk, self._a, self._b, cx)

    def set_vel_cap_y(self, cy: float) -> None:
        self._pool._native.set_vel_cap_y(self._tk, self._a, self._b, cy)

    def set_drag(self, nx: float, ny: float) -> None:
        self._pool._native.set_drag(self._tk, self._a, self._b, nx, ny)

    def set_norm_x(self, nx: float) -> None:
        self._pool._native.set_norm_x(self._tk, self._a, self._b, nx)

    def set_norm_y(self, ny: float) -> None:
        self._pool._native.set_norm_y(self._tk, self._a, self._b, ny)

    def set_bounce(self, value: float) -> None:
        self._pool._native.set_bounce(self._tk, self._a, self._b, value)

    def set_collides(self, enabled: bool) -> None:
        self._pool._native.set_collides(self._tk, self._a, self._b, enabled)

    # --- Visual & Lifecycle ---
    def set_age(self, value: float) -> None:
        self._pool._native.set_age(self._tk, self._a, self._b, value)

    def set_lifetime(self, value: float) -> None:
        self._pool._native.set_lifetime(self._tk, self._a, self._b, value)

    def set_decay_rate(self, value: float) -> None:
        self._pool._native.set_decay_rate(self._tk, self._a, self._b, value)

    def set_size(self, value: float) -> None:
        self._pool._native.set_size(self._tk, self._a, self._b, value)

    def add_size(self, delta: float) -> None:
        self._pool._native.add_size(self._tk, self._a, self._b, delta)

    def mul_size(self, scale: float) -> None:
        self._pool._native.mul_size(self._tk, self._a, self._b, scale)

    def set_rotation(self, deg: float) -> None:
        self._pool._native.set_rotation(self._tk, self._a, self._b, deg)

    def add_rotation(self, delta_deg: float) -> None:
        self._pool._native.add_rotation(self._tk, self._a, self._b, delta_deg)

    def set_angular_velocity(self, deg_per_sec: float) -> None:
        self._pool._native.set_angular_velocity(self._tk, self._a, self._b, deg_per_sec)

    def set_tint(self, r: float, g: float, b: float, a: float = 255.0) -> None:
        self._pool._native.set_tint(self._tk, self._a, self._b, r, g, b, a)

    def set_alpha(self, alpha: float) -> None:
        self._pool._native.set_alpha(self._tk, self._a, self._b, alpha)

    # --- Batch Random & Life Curves ---
    def set_size_random(self, low: float, high: float) -> None:
        self._pool._native.set_size_random(self._tk, self._a, self._b, low, high)

    def set_lifetime_random(self, low: float, high: float) -> None:
        self._pool._native.set_lifetime_random(self._tk, self._a, self._b, low, high)

    def set_rotation_random(self, low: float, high: float) -> None:
        self._pool._native.set_rotation_random(self._tk, self._a, self._b, low, high)

    def set_angular_velocity_random(self, low: float, high: float) -> None:
        self._pool._native.set_angular_velocity_random(
            self._tk, self._a, self._b, low, high
        )

    def set_vel_random(
        self, vx_range: tuple[float, float], vy_range: tuple[float, float]
    ) -> None:
        self._pool._native.set_vel_random(
            self._tk,
            self._a,
            self._b,
            vx_range[0],
            vx_range[1],
            vy_range[0],
            vy_range[1],
        )

    def add_vel_random(
        self,
        vx_range: tuple[float, float],
        vy_range: tuple[float, float],
        *,
        scale: float = 1.0,
    ) -> None:
        self._pool._native.add_vel_random(
            self._tk,
            self._a,
            self._b,
            vx_range[0],
            vx_range[1],
            vy_range[0],
            vy_range[1],
            scale,
        )

    def add_vel_x_random(self, low: float, high: float, *, scale: float = 1.0) -> None:
        self._pool._native.add_vel_x_random(
            self._tk, self._a, self._b, low, high, scale
        )

    def add_vel_y_random(self, low: float, high: float, *, scale: float = 1.0) -> None:
        self._pool._native.add_vel_y_random(
            self._tk, self._a, self._b, low, high, scale
        )

    def set_alpha_from_life(
        self, max_alpha: float = 255.0, *, invert: bool = True
    ) -> None:
        self._pool._native.set_alpha_from_life(
            self._tk, self._a, self._b, max_alpha, invert
        )

    def lerp_size_by_life(self, start_size: float, end_size: float) -> None:
        self._pool._native.lerp_size_by_life(
            self._tk, self._a, self._b, start_size, end_size
        )

    def lerp_tint_by_life(
        self,
        start_rgba: tuple[float, float, float, float],
        end_rgba: tuple[float, float, float, float],
    ) -> None:
        self._pool._native.lerp_tint_by_life(
            self._tk,
            self._a,
            self._b,
            start_rgba[0],
            start_rgba[1],
            start_rgba[2],
            start_rgba[3],
            end_rgba[0],
            end_rgba[1],
            end_rgba[2],
            end_rgba[3],
        )

    def set_anim_phase_random(self, low: float, high: float) -> None:
        self._pool._native.set_anim_phase_random(self._tk, self._a, self._b, low, high)

    # --- Textures & Animation ---
    def set_texture(self, texture: Texture2D | None) -> None:
        self._pool._native.set_texture(self._tk, self._a, self._b, texture)

    def set_source_rect(self, rect: tuple[float, float, float, float] | None) -> None:
        self._pool._native.set_source_rect(self._tk, self._a, self._b, rect)

    @property
    def asset_id(self) -> str | None:
        """Logical asset ID of the first bound particle, if any."""
        idx = self._pool._native.first_index(self._tk, self._a, self._b)
        if idx is None:
            return None
        tex = self._pool._native.get_texture(idx)
        return getattr(tex, "texture_id", None) if tex is not None else None

    @property
    def spritesheet(self) -> SpriteSheetAnimation | None:
        """Registered spritesheet animation bound to the first slot, if any."""
        idx = self._pool._native.first_index(self._tk, self._a, self._b)
        if idx is None:
            return None
        aid = self._pool._native.anim_id[idx]
        if aid <= 0:
            return None
        return self._pool._anim_clips.get(aid)

    def set_asset(self, asset_id: str) -> None:
        """Assign a static texture or spritesheet region registered in ``Assets``."""
        handle = self._pool.one("@Assets").get_asset(asset_id)
        self._pool._native.set_asset_handle(self._tk, self._a, self._b, handle)

    def _bind_animation_clip(
        self,
        clip_id: int,
        clip: SpriteSheetAnimation,
        *,
        fps: float | None,
        loop: bool,
        phase: float,
        phase_range: tuple[float, float] | None,
    ) -> None:
        self._pool._native.bind_animation(
            self._tk,
            self._a,
            self._b,
            clip.frames[0],
            clip_id,
            0.0 if fps is None else float(fps),
            loop,
            float(phase),
            phase_range,
        )

    def set_spritesheet(
        self,
        sheet: str | SpriteSheetAnimation,
        *,
        regions: Sequence[str] | None = None,
        fps: float | None = None,
        loop: bool = False,
        phase: float = 0.0,
        phase_range: tuple[float, float] | None = None,
    ) -> None:
        """Bind an ``Assets`` spritesheet (or cached clip) to these particles."""
        if isinstance(sheet, SpriteSheetAnimation):
            clip_id, clip = self._pool._register_anim_clip(sheet)
        else:
            clip_id, clip = self._pool._get_or_create_sheet_clip(
                sheet, tuple(regions) if regions is not None else None
            )
        self._bind_animation_clip(
            clip_id, clip, fps=fps, loop=loop, phase=phase, phase_range=phase_range
        )

    def set_frames(
        self,
        frames: Sequence[str | Texture2D],
        *,
        fps: float | None = None,
        loop: bool = False,
        phase: float = 0.0,
        phase_range: tuple[float, float] | None = None,
    ) -> None:
        """Bind an ordered list of ``Assets`` IDs or ``Texture2D`` handles as frames."""
        clip_id, clip = self._pool._get_or_create_frames_clip(tuple(frames))
        self._bind_animation_clip(
            clip_id, clip, fps=fps, loop=loop, phase=phase, phase_range=phase_range
        )

    def set_spritesheet_grid(
        self,
        texture: str | Texture2D,
        frame_count: int,
        sheet_cols: int,
        frame_size: tuple[float, float],
        frame_origin: tuple[float, float] = (0.0, 0.0),
        *,
        fps: float | None = None,
        loop: bool = False,
        phase: float = 0.0,
        phase_range: tuple[float, float] | None = None,
    ) -> None:
        """Bind a uniform grid spritesheet sliced from an asset ID or ``Texture2D``."""
        clip_id, clip = self._pool._get_or_create_grid_clip(
            texture,
            frame_count=frame_count,
            sheet_cols=sheet_cols,
            frame_size=frame_size,
            frame_origin=frame_origin,
        )
        self._bind_animation_clip(
            clip_id, clip, fps=fps, loop=loop, phase=phase, phase_range=phase_range
        )

    def set_animation_clip(
        self,
        clip_name: str,
        *,
        fps: float | None = None,
        loop: bool | None = None,
        phase: float = 0.0,
        phase_range: tuple[float, float] | None = None,
    ) -> None:
        """Bind a clip registered in the ``Animations`` service."""
        clip_id, clip, default_fps, default_loop = (
            self._pool._get_or_create_animations_clip(clip_name)
        )
        self._bind_animation_clip(
            clip_id,
            clip,
            fps=default_fps if fps is None else fps,
            loop=default_loop if loop is None else loop,
            phase=phase,
            phase_range=phase_range,
        )


register_particle("idle")(ParticleView)
