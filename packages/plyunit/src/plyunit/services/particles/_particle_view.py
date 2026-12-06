"""Flyweight ParticleView and built-in particle view components."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

import numpy as np

from ._models import SpriteSheetAnimation
from ._registry import register_particle
from ._utils import _clip_u8_array

if TYPE_CHECKING:
    from plyunit.handler import Texture2D

    from .service import ParticlePool


class ParticleView:
    """Flyweight view mapping particle properties directly onto SoA arrays.

    Subclass this class and override :meth:`init` and :meth:`behave` to define
    vectorized particle behaviors without per-particle object allocations.
    """

    __slots__ = ("_idx", "_pool")

    def __init__(self, pool: ParticlePool) -> None:
        self._pool = pool
        self._idx: int | slice | np.ndarray = 0

    def _bind(self, idx: int | slice | np.ndarray) -> ParticleView:
        self._idx = idx
        return self

    def init(self) -> None:
        """Lifecycle hook called when particles are spawned."""

    def behave(self, dt: float) -> None:
        """Lifecycle hook called once per behavior group inside ``update(dt)``."""

    @property
    def count(self) -> int:
        """Number of particle slots currently bound to this view."""
        idx = self._idx
        if isinstance(idx, (int, np.integer)):
            return 1
        if isinstance(idx, slice):
            start = 0 if idx.start is None else idx.start
            stop = 0 if idx.stop is None else idx.stop
            return max(0, stop - start)
        return int(idx.size)

    @property
    def life_progress(self):
        """Normalized elapsed age from ``0.0`` (spawn) to ``1.0`` (death)."""
        safe_lt = np.maximum(self._pool.lifetime[self._idx], np.float32(1e-6))
        return np.clip(
            self._pool.age[self._idx] / safe_lt,
            np.float32(0.0),
            np.float32(1.0),
        )

    @property
    def life_ratio(self):
        """Remaining lifetime ratio from ``1.0`` (spawn) down to ``0.0`` (death)."""
        return np.float32(1.0) - self.life_progress

    def rand_uniform(self, low: float, high: float):
        """Generate uniform float samples (scalar for single, float32 for batch)."""
        if isinstance(self._idx, (int, np.integer)):
            return float(self._pool._rng.uniform(low, high))
        return self._pool._rng.uniform(low, high, size=self.count).astype(np.float32)

    def rand_int(self, low: int, high: int):
        """Generate integer samples in ``[low, high)`` (scalar or int32 array)."""
        if isinstance(self._idx, (int, np.integer)):
            return int(self._pool._rng.integers(low, high))
        return self._pool._rng.integers(low, high, size=self.count, dtype=np.int32)

    # --- Kinematics ---
    @property
    def pos_x(self):
        return self._pool.pos_x[self._idx]

    @pos_x.setter
    def pos_x(self, val: Any) -> None:
        self._pool.pos_x[self._idx] = val

    @property
    def pos_y(self):
        return self._pool.pos_y[self._idx]

    @pos_y.setter
    def pos_y(self, val: Any) -> None:
        self._pool.pos_y[self._idx] = val

    @property
    def vel_x(self):
        return self._pool.vel_x[self._idx]

    @vel_x.setter
    def vel_x(self, val: Any) -> None:
        self._pool.vel_x[self._idx] = val

    @property
    def vel_y(self):
        return self._pool.vel_y[self._idx]

    @vel_y.setter
    def vel_y(self, val: Any) -> None:
        self._pool.vel_y[self._idx] = val

    # --- Physics ---
    @property
    def acc_x(self):
        return self._pool.acc_x[self._idx]

    @acc_x.setter
    def acc_x(self, val: Any) -> None:
        self._pool.acc_x[self._idx] = val

    @property
    def acc_y(self):
        return self._pool.acc_y[self._idx]

    @acc_y.setter
    def acc_y(self, val: Any) -> None:
        self._pool.acc_y[self._idx] = val

    @property
    def vel_cap_x(self):
        return self._pool.vel_cap_x[self._idx]

    @vel_cap_x.setter
    def vel_cap_x(self, val: Any) -> None:
        self._pool.vel_cap_x[self._idx] = val

    @property
    def vel_cap_y(self):
        return self._pool.vel_cap_y[self._idx]

    @vel_cap_y.setter
    def vel_cap_y(self, val: Any) -> None:
        self._pool.vel_cap_y[self._idx] = val

    @property
    def norm_x(self):
        return self._pool.norm_x[self._idx]

    @norm_x.setter
    def norm_x(self, val: Any) -> None:
        self._pool.norm_x[self._idx] = val

    @property
    def norm_y(self):
        return self._pool.norm_y[self._idx]

    @norm_y.setter
    def norm_y(self, val: Any) -> None:
        self._pool.norm_y[self._idx] = val

    @property
    def bounce(self):
        return self._pool.bounce[self._idx]

    @bounce.setter
    def bounce(self, val: Any) -> None:
        self._pool.bounce[self._idx] = val
        self._pool.collides[self._idx] = np.asarray(val) > 0

    @property
    def collides(self):
        return self._pool.collides[self._idx]

    @collides.setter
    def collides(self, val: Any) -> None:
        self._pool.collides[self._idx] = val

    # --- Visual & Lifecycle ---
    @property
    def age(self):
        return self._pool.age[self._idx]

    @age.setter
    def age(self, val: Any) -> None:
        self._pool.age[self._idx] = val

    @property
    def lifetime(self):
        return self._pool.lifetime[self._idx]

    @lifetime.setter
    def lifetime(self, val: Any) -> None:
        self._pool.lifetime[self._idx] = val

    @property
    def decay_rate(self):
        return self._pool.decay_rate[self._idx]

    @decay_rate.setter
    def decay_rate(self, val: Any) -> None:
        self._pool.decay_rate[self._idx] = val

    @property
    def size(self):
        return self._pool.size[self._idx]

    @size.setter
    def size(self, val: Any) -> None:
        self._pool.size[self._idx] = val

    @property
    def rotation(self):
        return self._pool.rotation[self._idx]

    @rotation.setter
    def rotation(self, val: Any) -> None:
        self._pool.rotation[self._idx] = val

    @property
    def angular_velocity(self):
        return self._pool.angular_velocity[self._idx]

    @angular_velocity.setter
    def angular_velocity(self, val: Any) -> None:
        self._pool.angular_velocity[self._idx] = val

    @property
    def tint(self):
        return self._pool.tint[self._idx]

    @tint.setter
    def tint(self, val: Any) -> None:
        self._pool.tint[self._idx] = _clip_u8_array(val)

    @property
    def alpha(self):
        return self._pool.tint[self._idx, 3]

    @alpha.setter
    def alpha(self, val: Any) -> None:
        self._pool.tint[self._idx, 3] = _clip_u8_array(val)

    @property
    def texture(self):
        return self._pool.textures[self._idx]

    @texture.setter
    def texture(self, val: Any) -> None:
        idx = self._idx
        self._pool.anim_id[idx] = 0
        if val is None:
            self._pool.textures[idx] = None
            self._pool.has_texture[idx] = False
            self._pool.has_source[idx] = False
            return
        if isinstance(val, (Sequence, np.ndarray)) and not isinstance(
            val, (str, bytes)
        ):
            items = list(val)
            obj_arr = np.empty(len(items), dtype=object)
            obj_arr[:] = items
            self._pool.textures[idx] = obj_arr
            self._pool.has_texture[idx] = np.fromiter(
                (t is not None for t in items), dtype=np.bool_, count=len(items)
            )
            return
        self._pool.textures[idx] = val
        self._pool.has_texture[idx] = True

    @property
    def source_rect(self):
        return self._pool.source_rect[self._idx]

    @source_rect.setter
    def source_rect(
        self, val: tuple[float, float, float, float] | np.ndarray | None
    ) -> None:
        idx = self._idx
        self._pool.anim_id[idx] = 0
        if val is None:
            self._pool.has_source[idx] = False
            self._pool.source_rect[idx] = 0.0
        else:
            self._pool.has_source[idx] = True
            self._pool.source_rect[idx] = val

    @property
    def asset_id(self) -> str | None:
        """Logical asset ID of the first bound particle, if any."""
        idx = self._idx
        if isinstance(idx, (int, np.integer)):
            tex = self._pool.textures[idx]
            return getattr(tex, "texture_id", None) if tex is not None else None
        textures = self._pool.textures[idx]
        if len(textures) == 0 or textures[0] is None:
            return None
        return getattr(textures[0], "texture_id", None)

    @asset_id.setter
    def asset_id(self, val: str | None) -> None:
        if val is None:
            self.texture = None
        else:
            self.set_asset(val)

    @property
    def spritesheet(self) -> str | SpriteSheetAnimation | None:
        """Registered spritesheet animation bound to the first slot, if any."""
        idx = self._idx
        aid = (
            int(self._pool.anim_id[idx])
            if isinstance(idx, (int, np.integer))
            else (int(self._pool.anim_id[idx][0]) if self.count > 0 else 0)
        )
        if aid <= 0:
            return None
        return self._pool._anim_clips.get(aid)

    @spritesheet.setter
    def spritesheet(self, val: str | SpriteSheetAnimation) -> None:
        self.set_spritesheet(val)

    def set_asset(self, asset_id: str) -> None:
        """Assign a static texture or spritesheet region registered in ``Assets``."""
        handle = self._pool.one("@Assets").get_asset(asset_id)
        idx = self._idx
        self._pool.textures[idx] = handle
        self._pool.has_texture[idx] = True
        self._pool.has_source[idx] = False
        self._pool.anim_id[idx] = 0

    def _bind_animation_clip(
        self,
        clip_id: int,
        clip: SpriteSheetAnimation,
        *,
        fps: float | None,
        loop: bool,
        phase: float | np.ndarray,
    ) -> None:
        idx = self._idx
        self._pool.textures[idx] = clip.frames[0]
        self._pool.has_texture[idx] = True
        self._pool.has_source[idx] = True
        self._pool.anim_id[idx] = clip_id
        self._pool.anim_fps[idx] = 0.0 if fps is None else float(fps)
        self._pool.anim_loop[idx] = bool(loop)
        self._pool.anim_phase[idx] = phase

    def set_spritesheet(
        self,
        sheet: str | SpriteSheetAnimation,
        *,
        regions: Sequence[str] | None = None,
        fps: float | None = None,
        loop: bool = False,
        phase: float | np.ndarray = 0.0,
    ) -> None:
        """Bind an ``Assets`` spritesheet (or cached clip) to these particles.

        Args:
            sheet: Spritesheet ID loaded in ``Assets`` or a
                :class:`SpriteSheetAnimation` instance.
            regions: Optional ordered subset of region IDs in ``sheet``.
            fps: Playback frame rate. ``None`` or ``<= 0`` maps animation
                progress across each particle's lifetime.
            loop: Whether the animation wraps around when reaching the end.
            phase: Optional per-particle phase offset (frames when ``fps > 0``,
                normalized progress in ``[0, 1)`` when lifetime-mapped).
        """
        if isinstance(sheet, SpriteSheetAnimation):
            clip_id, clip = self._pool._register_anim_clip(sheet)
        else:
            clip_id, clip = self._pool._get_or_create_sheet_clip(
                sheet, tuple(regions) if regions is not None else None
            )
        self._bind_animation_clip(clip_id, clip, fps=fps, loop=loop, phase=phase)

    def set_frames(
        self,
        frames: Sequence[str | Texture2D],
        *,
        fps: float | None = None,
        loop: bool = False,
        phase: float | np.ndarray = 0.0,
    ) -> None:
        """Bind an ordered list of ``Assets`` IDs or ``Texture2D`` handles as frames."""
        clip_id, clip = self._pool._get_or_create_frames_clip(tuple(frames))
        self._bind_animation_clip(clip_id, clip, fps=fps, loop=loop, phase=phase)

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
        phase: float | np.ndarray = 0.0,
    ) -> None:
        """Bind a uniform grid spritesheet sliced from an asset ID or ``Texture2D``."""
        clip_id, clip = self._pool._get_or_create_grid_clip(
            texture,
            frame_count=frame_count,
            sheet_cols=sheet_cols,
            frame_size=frame_size,
            frame_origin=frame_origin,
        )
        self._bind_animation_clip(clip_id, clip, fps=fps, loop=loop, phase=phase)

    def set_animation_clip(
        self,
        clip_name: str,
        *,
        fps: float | None = None,
        loop: bool | None = None,
        phase: float | np.ndarray = 0.0,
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
        )


register_particle("idle")(ParticleView)



@register_particle("spark")
class SparkView(ParticleView):
    """Bright gravity-affected spark that bounces and fades over lifetime."""

    __slots__ = ()

    def init(self) -> None:
        self.acc_y = 450.0
        self.norm_x = 45.0
        self.bounce = 0.45
        self.size = self.rand_uniform(1.5, 3.5)
        self.tint = (255, 200, 60, 255)

    def behave(self, dt: float) -> None:
        _ = dt
        self.alpha = self.life_ratio * 255.0


@register_particle("ember")
class EmberView(SparkView):
    """Rising ember with slight horizontal turbulence and inverted gravity."""

    __slots__ = ()

    def init(self) -> None:
        super().init()
        self.acc_y = -85.0
        self.bounce = 0.0
        self.tint = (255, 110, 40, 255)

    def behave(self, dt: float) -> None:
        super().behave(dt)
        self.vel_x += self.rand_uniform(-20.0, 20.0) * dt


@register_particle("smoke")
class SmokeView(ParticleView):
    """Expanding soft smoke cloud with drag and fading alpha."""

    __slots__ = ()

    def init(self) -> None:
        self.acc_y = -65.0
        self.norm_x = 130.0
        self.norm_y = 130.0
        self.size = self.rand_uniform(6.0, 12.0)
        self.tint = (90, 90, 95, 180)

    def behave(self, dt: float) -> None:
        self.size += 12.0 * dt
        self.alpha = self.life_ratio * 180.0


