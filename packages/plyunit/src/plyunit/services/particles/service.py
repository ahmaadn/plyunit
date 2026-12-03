"""Dense SoA ``ParticlePool(ServiceUnit)`` with flyweight ``ParticleView``,
composite effect recipes, ``Assets`` spritesheet animation, tile collision
physics, and batched renderer submission.
"""

from __future__ import annotations

import contextlib
import importlib
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol, cast

import numpy as np
import raylib as rl
from raylib.enums import TextureFilter

from plyunit.core.units.service_unit import ServiceUnit
from plyunit.handler import Texture2D
from plyunit.rendering.enum import BlendMode, Layer
from plyunit.utils import ffi

if TYPE_CHECKING:
    from plyunit.core.app import App
    from plyunit.handler import Texture2D
    from plyunit.rendering import Renderer
    from plyunit.services.animations import Animations
    from plyunit.services.assets import Assets
    from plyunit.tilemap import TileMapNode


class _NativeParticleModule(Protocol):
    """Typed surface of the mandatory ``plyunit._particle_fast`` C extension."""

    def pool_bind(self, *args: Any) -> Any: ...
    def step_age_rot(self, pool_cap: Any, n: int, dt: float) -> None: ...
    def step_physics(
        self,
        pool_cap: Any,
        n: int,
        dt: float,
        solid_grid: Any,
        origin_gx: int,
        origin_gy: int,
        grid_w: int,
        grid_h: int,
        tile_size: float,
        eps: float,
        query_cb: Any,
    ) -> None: ...
    def compact(self, pool_cap: Any, n: int, cur_n: int) -> int: ...
    def update_anim_clip(
        self,
        pool_cap: Any,
        start: int,
        end: int,
        aid: int,
        clip_rects: Any,
        frame_count: int,
        clip_frames: Any,
    ) -> None: ...
    def submit_circles_to_fb(self, *args: Any) -> tuple[int, int]: ...
    def submit_sprites_to_fb(self, *args: Any) -> tuple[int, int]: ...
    def version(self) -> str: ...


def _load_native() -> _NativeParticleModule:
    """Import ``plyunit._particle_fast`` or fail fast without fallback."""
    try:
        module = importlib.import_module("plyunit._particle_fast")
    except Exception as exc:
        raise RuntimeError(
            "C-extension plyunit._particle_fast is required for ParticlePool "
            "(no NumPy/Python fallback). Reinstall with a C compiler available:\n"
            "  uv sync --reinstall-package plyunit-native\n"
            "  cd packages/plyunit-native && "
            "python setup.py build_ext --inplace --compiler=mingw32\n"
            "See also: ./init.sh and ./verify.sh in the repository root."
        ) from exc
    return cast("_NativeParticleModule", module)


_DEFAULT_INITIAL = 512
_DEFAULT_MAX_ALIVE = 8192
_COLLISION_EPS = 1e-3
_MAX_GRID_CELLS = 4_000_000

PARTICLE_VIEW_CLASSES: dict[str, type[ParticleView]] = {}
PARTICLE_EFFECTS: dict[str, Callable[..., None]] = {}


def register_particle(
    name: str,
) -> Callable[[type[ParticleView]], type[ParticleView]]:
    """Register a :class:`ParticleView` subclass in the global behavior registry."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Particle behavior name must be a non-empty string")

    def decorator(cls: type[ParticleView]) -> type[ParticleView]:
        if not isinstance(cls, type) or not issubclass(cls, ParticleView):
            raise TypeError(
                f"Particle behavior {name!r} must inherit from ParticleView"
            )
        PARTICLE_VIEW_CLASSES[name] = cls
        return cls

    return decorator


def particle_effect(
    name: str,
) -> Callable[[Callable[..., None]], Callable[..., None]]:
    """Register a composite particle effect recipe in the global registry."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Particle effect name must be a non-empty string")

    def decorator(func: Callable[..., None]) -> Callable[..., None]:
        if not callable(func):
            raise TypeError(f"Particle effect {name!r} must be callable")
        PARTICLE_EFFECTS[name] = func
        return func

    return decorator


@dataclass(frozen=True, slots=True)
class SpriteSheetAnimation:
    """Cached frame table for animated particle spritesheets.

    Attributes:
        frames: Ordered ``Texture2D`` handles for each animation frame.
        rects: Contiguous ``(num_frames, 4)`` float32 source rectangles.
        frame_array: Object array of handles used when frames span multiple textures.
        multi_texture: ``True`` when frames do not share one GPU texture handle.
        asset_id: Registered spritesheet or root asset ID in ``Assets``, if any.
        region_ids: Ordered region/asset IDs in ``Assets``, if resolved by ID.
        grid_spec: ``(frame_count, sheet_cols, frame_size, frame_origin)`` for
            grid-sliced spritesheets resolved by asset ID.
    """

    frames: tuple[Any, ...]
    rects: np.ndarray
    frame_array: np.ndarray
    multi_texture: bool
    asset_id: str | None = None
    region_ids: tuple[str, ...] | None = None
    grid_spec: tuple[int, int, tuple[float, float], tuple[float, float]] | None = None

    @property
    def frame_count(self) -> int:
        """Number of frames in this spritesheet animation."""
        return len(self.frames)


class TileCollider(Protocol):
    """Protocol for world-space solid tile queries used by particle collisions."""

    def query_solid_rect(
        self, x: float, y: float
    ) -> tuple[float, float, float, float] | None:
        """Return ``(left, top, right, bottom)`` for a solid tile at ``(x, y)``."""
        ...


class TileMapCollider:
    """Adapter that exposes a :class:`TileMapNode` as a :class:`TileCollider`."""

    def __init__(
        self,
        tilemap: TileMapNode,
        *,
        layer_id: str = "1",
        solid_gids: set[int] | None = None,
        require_physics: bool = False,
    ) -> None:
        """Initialize the tilemap collider adapter.

        Args:
            tilemap: ``TileMapNode`` (or compatible object with ``get_gid_at``
                and ``tile_size``).
            layer_id: Layer ID queried for solid tiles.
            solid_gids: Optional whitelist of GIDs treated as solid.
            require_physics: When ``True``, only tiles whose tileset metadata
                defines non-one-way ``physics`` are treated as solid.
        """
        self.tilemap = tilemap
        self.layer_id = layer_id
        self.solid_gids = solid_gids
        self.require_physics = require_physics
        self._solid_grid: np.ndarray | None = None
        self._grid_origin: tuple[int, int] = (0, 0)
        self._grid_size: tuple[int, int] = (0, 0)
        self._grid_tile_size: float = 0.0
        self._grid_cfg_id: int = 0
        self._grid_dirty: bool = True

        self.tilemap.tile_changed.connect(self._on_tile_changed)

    def _on_tile_changed(self, *_args: Any) -> None:
        self._grid_dirty = True

    def invalidate(self) -> None:
        """Mark the cached dense solid grid dirty so it rebuilds on next step."""
        self._grid_dirty = True

    def _is_gid_solid(self, gid: int | None) -> bool:
        if gid is None or gid == 0:
            return False
        if self.solid_gids is not None and gid not in self.solid_gids:
            return False
        if self.require_physics:
            cfg = getattr(self.tilemap, "config", None)
            tilesets = getattr(cfg, "tilesets", None)
            entry = None
            if isinstance(tilesets, dict):
                entry = tilesets.get(gid)
                if entry is None:
                    entry = tilesets.get(str(gid))
            phys = (
                entry.get("physics")
                if isinstance(entry, dict)
                else getattr(entry, "physics", None)
            )
            if not phys or phys.get("is_one_way", False):
                return False
        return True

    def query_solid_rect(
        self, x: float, y: float
    ) -> tuple[float, float, float, float] | None:
        """Query whether world point ``(x, y)`` lies inside a solid tile."""
        gid = self.tilemap.get_gid_at(x, y, self.layer_id)
        if not self._is_gid_solid(gid):
            return None

        ts = float(self.tilemap.tile_size)
        if ts <= 0.0:
            return None
        gx = math.floor(x / ts)
        gy = math.floor(y / ts)
        left = gx * ts
        top = gy * ts
        return (left, top, left + ts, top + ts)

    def get_solid_grid(
        self,
    ) -> tuple[np.ndarray, int, int, int, int, float] | None:
        """Return a cached dense uint8 solid grid for native O(1) collision."""
        cfg = getattr(self.tilemap, "config", None)
        chunks = getattr(cfg, "chunks", None)
        decode_fn = getattr(self.tilemap, "_decode_chunk_layer", None)
        if cfg is None or not chunks or not callable(decode_fn):
            return None

        cfg_id = id(cfg)
        ts = float(getattr(self.tilemap, "tile_size", 0.0))
        if ts <= 0.0:
            return None

        if (
            not self._grid_dirty
            and self._solid_grid is not None
            and self._grid_cfg_id == cfg_id
            and self._grid_tile_size == ts
        ):
            return (
                self._solid_grid,
                self._grid_origin[0],
                self._grid_origin[1],
                self._grid_size[0],
                self._grid_size[1],
                ts,
            )

        cs = int(getattr(self.tilemap, "chunk_size", 0))
        if cs <= 0:
            return None

        chunk_list = list(chunks.values())
        min_cx = min(c.chunk_x for c in chunk_list)
        max_cx = max(c.chunk_x for c in chunk_list)
        min_cy = min(c.chunk_y for c in chunk_list)
        max_cy = max(c.chunk_y for c in chunk_list)

        origin_gx = min_cx * cs
        origin_gy = min_cy * cs
        grid_w = (max_cx - min_cx + 1) * cs
        grid_h = (max_cy - min_cy + 1) * cs
        if grid_w <= 0 or grid_h <= 0 or grid_w * grid_h > _MAX_GRID_CELLS:
            return None

        grid = np.zeros((grid_h, grid_w), dtype=np.uint8)
        gid_solid: dict[int, bool] = {0: False}
        cs_sq = cs * cs

        for chunk in chunk_list:
            arr = cast("Sequence[int] | None", decode_fn(chunk, self.layer_id))
            if arr is None:
                continue
            bx = chunk.chunk_x * cs - origin_gx
            by = chunk.chunk_y * cs - origin_gy
            limit = min(len(arr), cs_sq)
            for idx in range(limit):
                gid = int(arr[idx])
                if gid == 0:
                    continue
                solid = gid_solid.get(gid)
                if solid is None:
                    solid = self._is_gid_solid(gid)
                    gid_solid[gid] = solid
                if solid:
                    grid[by + (idx // cs), bx + (idx % cs)] = 1

        self._solid_grid = grid
        self._grid_origin = (origin_gx, origin_gy)
        self._grid_size = (grid_w, grid_h)
        self._grid_tile_size = ts
        self._grid_cfg_id = cfg_id
        self._grid_dirty = False
        return (grid, origin_gx, origin_gy, grid_w, grid_h, ts)


def _raw_texture_identity(texture: Any) -> int:
    """Return a stable identity integer for grouping sprites by GPU texture."""
    raw = getattr(texture, "raw_texture", None)
    if raw is not None:
        raw_id = getattr(raw, "id", None)
        if isinstance(raw_id, int) and not isinstance(raw_id, bool):
            return raw_id
        return id(raw)
    return id(texture)


def _is_multi_texture(frames: Sequence[Any]) -> bool:
    """Return ``True`` if frames span more than one underlying GPU texture."""
    if len(frames) <= 1:
        return False
    first = _raw_texture_identity(frames[0])
    return any(_raw_texture_identity(f) != first for f in frames[1:])


def _clip_u8_array(val: Any) -> Any:
    """Clamp scalar or array-like color values into ``[0, 255]`` uint8."""
    if isinstance(val, (int, np.integer)):
        return 0 if val < 0 else (255 if val > 255 else int(val))
    arr = np.asarray(val)
    if np.issubdtype(arr.dtype, np.floating):
        return np.clip(arr, 0.0, 255.0).astype(np.uint8)
    return np.clip(arr, 0, 255).astype(np.uint8)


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
        assets: Assets = self._pool.one("@Assets")
        handle = assets.get_asset(asset_id)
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


class ParticlePool(ServiceUnit):
    """Singleton ``ServiceUnit`` storing all particle effects in one SoA pool.

    All particle behaviors and composite effects share the same contiguous SoA
    arrays, enabling vectorized simulation, spritesheet animation, tile
    collisions, and grouped batch rendering across effects.
    """

    _ARRAY_ATTRS = (
        "pos_x",
        "pos_y",
        "vel_x",
        "vel_y",
        "age",
        "lifetime",
        "decay_rate",
        "size",
        "rotation",
        "angular_velocity",
        "tint",
        "acc_x",
        "acc_y",
        "vel_cap_x",
        "vel_cap_y",
        "norm_x",
        "norm_y",
        "bounce",
        "collides",
        "behavior_id",
        "has_texture",
        "textures",
        "source_rect",
        "has_source",
        "anim_id",
        "anim_fps",
        "anim_loop",
        "anim_phase",
    )

    def __init__(
        self,
        name: str | None = None,
        *,
        physics_source: TileCollider
        | Callable[[float, float], tuple[float, float, float, float] | None]
        | Any
        | None = None,
        initial_capacity: int = _DEFAULT_INITIAL,
        max_alive: int = _DEFAULT_MAX_ALIVE,
        seed: int | None = None,
        auto_update: bool = False,
        center_sprites: bool = True,
    ) -> None:
        """Initialize the singleton particle pool service.

        Args:
            name: Service name (defaults to ``"ParticlePool"``).
            physics_source: Optional tile collision source (``TileCollider``,
                ``TileMapNode``, or callable returning ``(l, t, r, b) | None``).
            initial_capacity: Initial NumPy buffer capacity (``>= 1``).
            max_alive: Upper bound on alive particles (``>= 1``).
            seed: Optional RNG seed for deterministic behavior.
            auto_update: When ``True``, advances automatically on
                ``App.on_fixed_update``.
            center_sprites: When ``True``, uses half frame dimensions as the
                sprite rotation/position origin.
            tags: Extra unit registry tags.

        Raises:
            ValueError: If ``max_alive < 1`` or ``initial_capacity < 1``.
        """
        if max_alive < 1:
            raise ValueError("max_alive must be >= 1")
        if initial_capacity < 1:
            raise ValueError("initial_capacity must be >= 1")

        self._app: App | None = None
        self.physics_source = self._coerce_physics_source(physics_source)
        self.max_alive = int(max_alive)
        self._count = 0
        self.spawn_rejected = 0
        self._rng = np.random.default_rng(seed)
        self._auto_update = bool(auto_update)
        self._paused = False
        self._connected_fixed = False
        self._center_sprites = bool(center_sprites)

        self._behavior_to_id: dict[str, int] = {}
        self._id_to_view: list[ParticleView] = []
        self._view_busy: set[int] = set()
        self._local_behaviors: dict[str, type[ParticleView]] = {}
        self._local_effects: dict[str, Callable[..., None]] = {}

        self._anim_clips: dict[int, SpriteSheetAnimation] = {}
        self._anim_cache: dict[tuple[Any, ...], int] = {}
        self._next_anim_id = 1
        self._ext: _NativeParticleModule = _load_native()
        self._native_pool: Any = None
        self._circle_tex: Texture2D | None = None
        self._tex_meta_cache: dict[
            Any, tuple[int, float, float, float, float, float, float]
        ] = {}
        self._tex_meta_renderer_id: int = 0

        self._alloc(min(int(initial_capacity), self.max_alive))
        super().__init__(name or "ParticlePool", tags={"service", "particles"})

    def _alloc(self, capacity: int) -> None:
        self._native_pool = None
        self.capacity = capacity
        self.pos_x = np.zeros(capacity, dtype=np.float32)
        self.pos_y = np.zeros(capacity, dtype=np.float32)
        self.vel_x = np.zeros(capacity, dtype=np.float32)
        self.vel_y = np.zeros(capacity, dtype=np.float32)
        self.age = np.zeros(capacity, dtype=np.float32)
        self.lifetime = np.ones(capacity, dtype=np.float32)
        self.decay_rate = np.ones(capacity, dtype=np.float32)
        self.size = np.ones(capacity, dtype=np.float32)
        self.rotation = np.zeros(capacity, dtype=np.float32)
        self.angular_velocity = np.zeros(capacity, dtype=np.float32)
        self.tint = np.full((capacity, 4), 255, dtype=np.uint8)

        self.acc_x = np.zeros(capacity, dtype=np.float32)
        self.acc_y = np.zeros(capacity, dtype=np.float32)
        self.vel_cap_x = np.full(capacity, 99999.0, dtype=np.float32)
        self.vel_cap_y = np.full(capacity, 99999.0, dtype=np.float32)
        self.norm_x = np.zeros(capacity, dtype=np.float32)
        self.norm_y = np.zeros(capacity, dtype=np.float32)
        self.bounce = np.zeros(capacity, dtype=np.float32)
        self.collides = np.zeros(capacity, dtype=np.bool_)
        self.behavior_id = np.zeros(capacity, dtype=np.int32)

        self.has_texture = np.zeros(capacity, dtype=np.bool_)
        self.textures = np.empty(capacity, dtype=object)
        self.textures[:] = None
        self.source_rect = np.zeros((capacity, 4), dtype=np.float32)
        self.has_source = np.zeros(capacity, dtype=np.bool_)
        self.anim_id = np.zeros(capacity, dtype=np.int32)
        self.anim_fps = np.zeros(capacity, dtype=np.float32)
        self.anim_loop = np.zeros(capacity, dtype=np.bool_)
        self.anim_phase = np.zeros(capacity, dtype=np.float32)

        self._native_pool = self._ext.pool_bind(
            *(getattr(self, attr) for attr in self._ARRAY_ATTRS), self.capacity
        )

    def _grow(self) -> bool:
        if self.capacity >= self.max_alive:
            return False
        new_cap = min(max(self.capacity * 2, 1), self.max_alive)
        if new_cap <= self.capacity:
            return False
        n = self._count
        old = {k: getattr(self, k) for k in self._ARRAY_ATTRS}
        self._alloc(new_cap)
        for k, arr in old.items():
            getattr(self, k)[:n] = arr[:n]
        return True

    def _release_circle_texture(self) -> None:
        tex = self._circle_tex
        if tex is None:
            return
        self._circle_tex = None
        self._tex_meta_cache.pop(tex, None)
        rl.UnloadTexture(tex.raw_texture)

    def on_attach(self, app: App) -> None:
        """Wire this service to ``app`` (and optionally subscribe to fixed ticks)."""
        self._app = app
        if self._auto_update and not self._connected_fixed:
            app.on_fixed_update.connect(self._on_fixed_update)
            self._connected_fixed = True

    def on_detach(self, app: App) -> None:
        """Detach from ``app``, disconnect fixed tick, and clear alive particles."""
        if self._connected_fixed:
            app.on_fixed_update.disconnect(self._on_fixed_update)
            self._connected_fixed = False
        self.clear()
        self._tex_meta_cache.clear()
        self._release_circle_texture()
        self._app = None

    def destroy(self) -> None:
        """Clear particles and cached clips, then unregister the service."""
        self.clear()
        self._tex_meta_cache.clear()
        self._release_circle_texture()
        self._anim_clips.clear()
        self._anim_cache.clear()
        super().destroy()

    def _on_fixed_update(self, dt: float) -> None:
        if not self._paused:
            self.update(float(dt))

    @property
    def paused(self) -> bool:
        """True if simulation updates are paused."""
        return self._paused

    def pause(self) -> None:
        """Pause particle simulation updates."""
        self._paused = True

    def resume(self) -> None:
        """Resume particle simulation updates."""
        self._paused = False

    def set_physics_source(self, physics_source: Any | None) -> None:
        """Set or replace the tile collision source."""
        self.physics_source = self._coerce_physics_source(physics_source)

    @staticmethod
    def _coerce_physics_source(source: Any | None) -> Any | None:
        if source is None:
            return None
        if hasattr(source, "query_solid_rect"):
            return source
        if hasattr(source, "get_gid_at") and hasattr(source, "tile_size"):
            return TileMapCollider(source)
        if callable(source):
            return source
        raise TypeError(
            "physics_source must be None, a TileCollider, TileMapNode, or callable"
        )

    def register_behavior(self, name: str, view_cls: type[ParticleView]) -> None:
        """Register or override a behavior class locally on this pool."""
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Particle behavior name must be a non-empty string")
        if not isinstance(view_cls, type) or not issubclass(view_cls, ParticleView):
            raise TypeError(
                f"Particle behavior {name!r} must inherit from ParticleView"
            )
        self._local_behaviors[name] = view_cls

    def register_effect(self, name: str, func: Callable[..., None]) -> None:
        """Register or override a composite effect recipe locally on this pool."""
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Particle effect name must be a non-empty string")
        if not callable(func):
            raise TypeError(f"Particle effect {name!r} must be callable")
        self._local_effects[name] = func

    def has_behavior(self, name: str) -> bool:
        """Return ``True`` if ``name`` is registered locally or globally."""
        return name in self._local_behaviors or name in PARTICLE_VIEW_CLASSES

    def has_effect(self, name: str) -> bool:
        """Return ``True`` if ``name`` is registered locally or globally."""
        return name in self._local_effects or name in PARTICLE_EFFECTS

    def _resolve_behavior_class(self, name: str) -> type[ParticleView]:
        view_cls = self._local_behaviors.get(name)
        if view_cls is None:
            view_cls = PARTICLE_VIEW_CLASSES.get(name)
        if view_cls is None:
            raise KeyError(f"Unknown particle behavior: {name!r}")
        return view_cls

    def _get_behavior_id(self, name: str) -> int:
        view_cls = self._resolve_behavior_class(name)
        bid = self._behavior_to_id.get(name)
        if bid is None:
            bid = len(self._id_to_view)
            self._behavior_to_id[name] = bid
            self._id_to_view.append(view_cls(self))
        elif type(self._id_to_view[bid]) is not view_cls:
            self._id_to_view[bid] = view_cls(self)
        return bid

    def _bind_view(
        self, bid: int, idx: int | slice | np.ndarray
    ) -> tuple[ParticleView, bool]:
        """Bind a flyweight view, creating a fresh one on re-entrant access."""
        if bid in self._view_busy:
            view = type(self._id_to_view[bid])(self)._bind(idx)
            return view, False
        self._view_busy.add(bid)
        return self._id_to_view[bid]._bind(idx), True

    def _register_anim_clip(
        self, clip: SpriteSheetAnimation, cache_key: tuple[Any, ...] | None = None
    ) -> tuple[int, SpriteSheetAnimation]:
        if cache_key is not None:
            existing_id = self._anim_cache.get(cache_key)
            if existing_id is not None:
                return existing_id, self._anim_clips[existing_id]
        clip_id = self._next_anim_id
        self._next_anim_id += 1
        self._anim_clips[clip_id] = clip
        if cache_key is not None:
            self._anim_cache[cache_key] = clip_id
        return clip_id, clip

    @staticmethod
    def _build_clip_from_frames(
        frames: tuple[Any, ...],
        *,
        rects: np.ndarray | None = None,
        asset_id: str | None = None,
        region_ids: tuple[str, ...] | None = None,
        grid_spec: tuple[int, int, tuple[float, float], tuple[float, float]]
        | None = None,
    ) -> SpriteSheetAnimation:
        resolved_rects = (
            rects
            if rects is not None
            else np.array([f.source_rect for f in frames], dtype=np.float32)
        )
        frame_arr = np.empty(len(frames), dtype=object)
        frame_arr[:] = list(frames)
        return SpriteSheetAnimation(
            frames=frames,
            rects=resolved_rects,
            frame_array=frame_arr,
            multi_texture=_is_multi_texture(frames),
            asset_id=asset_id,
            region_ids=region_ids,
            grid_spec=grid_spec,
        )

    def _build_spritesheet_clip(
        self, sheet_id: str, regions: tuple[str, ...] | None
    ) -> SpriteSheetAnimation:
        assets: Assets = self.one("@Assets")
        frames = assets.get_spritesheet_frames(sheet_id, regions)
        resolved_regions = (
            regions if regions is not None else assets.get_spritesheet_regions(sheet_id)
        )
        return self._build_clip_from_frames(
            frames, asset_id=sheet_id, region_ids=resolved_regions
        )

    def _get_or_create_sheet_clip(
        self, sheet_id: str, regions: tuple[str, ...] | None
    ) -> tuple[int, SpriteSheetAnimation]:
        key = ("sheet", sheet_id, regions)
        existing_id = self._anim_cache.get(key)
        if existing_id is not None:
            return existing_id, self._anim_clips[existing_id]
        clip = self._build_spritesheet_clip(sheet_id, regions)
        return self._register_anim_clip(clip, key)

    def _get_or_create_frames_clip(
        self, frames: tuple[Any, ...]
    ) -> tuple[int, SpriteSheetAnimation]:
        if not frames:
            raise ValueError("Spritesheet animation requires at least 1 frame")
        all_str = all(isinstance(f, str) for f in frames)
        assets: Assets = self.one("@Assets")
        if all_str:
            key: tuple[Any, ...] = ("frames_str", frames)
            existing_id = self._anim_cache.get(key)
            if existing_id is not None:
                return existing_id, self._anim_clips[existing_id]
            resolved = tuple(assets.get_asset(name) for name in frames)
            region_ids: tuple[str, ...] | None = frames
        else:
            resolved = tuple(
                assets.get_asset(item) if isinstance(item, str) else item
                for item in frames
            )
            key = ("frames_id", tuple(id(f) for f in resolved))
            existing_id = self._anim_cache.get(key)
            if existing_id is not None:
                return existing_id, self._anim_clips[existing_id]
            region_ids = None

        clip = self._build_clip_from_frames(resolved, region_ids=region_ids)
        return self._register_anim_clip(clip, key)

    def _build_grid_clip(
        self,
        tex: Any,
        *,
        asset_id: str | None,
        frame_count: int,
        sheet_cols: int,
        frame_size: tuple[float, float],
        frame_origin: tuple[float, float],
    ) -> SpriteSheetAnimation:
        fc = int(frame_count)
        cols = int(sheet_cols)
        w = float(frame_size[0])
        h = float(frame_size[1])
        if fc < 1:
            raise ValueError("frame_count must be >= 1")
        if cols < 1:
            raise ValueError("sheet_cols must be >= 1")
        if w <= 0.0 or h <= 0.0:
            raise ValueError("frame_size dimensions must be > 0")

        base_rect = getattr(tex, "source_rect", (0.0, 0.0, 0.0, 0.0))
        ox = float(base_rect[0]) + float(frame_origin[0])
        oy = float(base_rect[1]) + float(frame_origin[1])
        rects = np.empty((fc, 4), dtype=np.float32)
        for fi in range(fc):
            col = fi % cols
            row = fi // cols
            rects[fi, 0] = ox + col * w
            rects[fi, 1] = oy + row * h
            rects[fi, 2] = w
            rects[fi, 3] = h

        return self._build_clip_from_frames(
            (tex,) * fc,
            rects=rects,
            asset_id=asset_id,
            grid_spec=(
                fc,
                cols,
                (w, h),
                (float(frame_origin[0]), float(frame_origin[1])),
            ),
        )

    def _get_or_create_grid_clip(
        self,
        texture: str | Any,
        *,
        frame_count: int,
        sheet_cols: int,
        frame_size: tuple[float, float],
        frame_origin: tuple[float, float],
    ) -> tuple[int, SpriteSheetAnimation]:
        is_str = isinstance(texture, str)
        spec_key = (
            int(frame_count),
            int(sheet_cols),
            (float(frame_size[0]), float(frame_size[1])),
            (float(frame_origin[0]), float(frame_origin[1])),
        )
        key: tuple[Any, ...] = (
            ("grid_str", texture, *spec_key)
            if is_str
            else ("grid_tex", id(texture), *spec_key)
        )
        existing_id = self._anim_cache.get(key)
        if existing_id is not None:
            return existing_id, self._anim_clips[existing_id]
        tex = self.one("@Assets").get_asset(texture) if is_str else texture
        clip = self._build_grid_clip(
            tex,
            asset_id=texture if is_str else None,
            frame_count=frame_count,
            sheet_cols=sheet_cols,
            frame_size=frame_size,
            frame_origin=frame_origin,
        )
        return self._register_anim_clip(clip, key)

    def _build_animations_clip(self, anim_clip: Any) -> SpriteSheetAnimation:
        resolved_frames = []
        rects = np.empty((len(anim_clip.frames), 4), dtype=np.float32)
        for i, frame in enumerate(anim_clip.frames):
            if frame.texture is not None:
                tex = frame.texture
            elif frame.asset_id is not None:
                assets: Assets = self.one("@Assets")
                tex = assets.get_asset(frame.asset_id)
            else:
                raise RuntimeError("AnimationFrame requires either texture or asset_id")
            resolved_frames.append(tex)
            rects[i] = (
                frame.source_rect if frame.source_rect is not None else tex.source_rect
            )
        return self._build_clip_from_frames(tuple(resolved_frames), rects=rects)

    def _get_or_create_animations_clip(
        self, clip_name: str
    ) -> tuple[int, SpriteSheetAnimation, float, bool]:
        anims: Animations = self.one("@Animations")
        anim_clip = anims.get_clip(clip_name)
        total_dur = sum(f.duration for f in anim_clip.frames)
        default_fps = (
            (len(anim_clip.frames) / total_dur) * anim_clip.speed
            if total_dur > 0.0
            else 0.0
        )
        key = ("anim_clip", clip_name, id(anim_clip))
        existing_id = self._anim_cache.get(key)
        if existing_id is not None:
            return (
                existing_id,
                self._anim_clips[existing_id],
                default_fps,
                bool(anim_clip.loop),
            )

        clip = self._build_animations_clip(anim_clip)
        clip_id, stored = self._register_anim_clip(clip, key)
        return clip_id, stored, default_fps, bool(anim_clip.loop)

    def refresh_asset_handles(self) -> None:
        """Re-resolve cached asset-backed clips and live handles from ``Assets``."""
        assets = self.one_or_none("@Assets")
        if assets is None:
            return
        self._remap_atlas_references(assets, {}, {})

    def _remap_atlas_references(
        self,
        assets: Assets,
        delta_map: dict[str, tuple[float, float]] | Any,
        texture_map: dict[int, tuple[Any, float, float]] | Any,
    ) -> None:
        """Update cached clips and live particles after atlas packing."""
        self._tex_meta_cache.clear()
        for key, clip_id in list(self._anim_cache.items()):
            clip = self._anim_clips.get(clip_id)
            if clip is None:
                continue
            kind = key[0]
            if kind == "sheet" and clip.asset_id is not None:
                with contextlib.suppress(KeyError, ValueError):
                    self._anim_clips[clip_id] = self._build_spritesheet_clip(
                        clip.asset_id, key[2]
                    )
            elif kind == "frames_str" and clip.region_ids is not None:
                with contextlib.suppress(KeyError):
                    frames = tuple(assets.get_asset(rid) for rid in clip.region_ids)
                    self._anim_clips[clip_id] = self._build_clip_from_frames(
                        frames, region_ids=clip.region_ids
                    )
            elif (
                kind == "grid_str"
                and clip.asset_id is not None
                and clip.grid_spec is not None
            ):
                fc, cols, frame_size, frame_origin = clip.grid_spec
                with contextlib.suppress(KeyError):
                    tex = assets.get_asset(clip.asset_id)
                    self._anim_clips[clip_id] = self._build_grid_clip(
                        tex,
                        asset_id=clip.asset_id,
                        frame_count=fc,
                        sheet_cols=cols,
                        frame_size=frame_size,
                        frame_origin=frame_origin,
                    )
            elif kind == "anim_clip":
                clip_name = key[1]
                anims = self.one_or_none("@Animations")
                if anims is not None and clip_name in anims.clips:
                    self._anim_clips[clip_id] = self._build_animations_clip(
                        anims.clips[clip_name]
                    )

        n = self._count
        if n == 0:
            return

        # Remap static/non-animated live particles whose texture was packed
        for i in range(n):
            if self.anim_id[i] > 0 or not self.has_texture[i]:
                continue
            tex = self.textures[i]
            if tex is None:
                continue
            tid = getattr(tex, "texture_id", None)
            if tid is not None and tid in delta_map:
                with contextlib.suppress(KeyError):
                    self.textures[i] = assets.get_asset(tid)
                if self.has_source[i]:
                    dx, dy = delta_map[tid]
                    self.source_rect[i, 0] += dx
                    self.source_rect[i, 1] += dy
                continue
            raw_key = _raw_texture_identity(tex)
            entry = texture_map.get(raw_key)
            if entry is not None:
                page, dx, dy = entry
                old_rect = getattr(tex, "source_rect", (0.0, 0.0, 0.0, 0.0))
                self.textures[i] = page.derive(
                    texture_id=getattr(tex, "texture_id", "particle"),
                    parent_id=page.texture_id,
                    source_rect=(
                        old_rect[0] + dx,
                        old_rect[1] + dy,
                        old_rect[2],
                        old_rect[3],
                    ),
                )
                if self.has_source[i]:
                    self.source_rect[i, 0] += dx
                    self.source_rect[i, 1] += dy

        # Re-bind textures & rects for all live animated particles
        anim_indices = np.flatnonzero(self.anim_id[:n] > 0)
        if anim_indices.size > 0:
            for aid in np.unique(self.anim_id[anim_indices]):
                clip = self._anim_clips.get(int(aid))
                if clip is None:
                    continue
                mask_idx = anim_indices[self.anim_id[anim_indices] == aid]
                if not clip.multi_texture:
                    self.textures[mask_idx] = clip.frames[0]
            self._apply_animation_frames(0, n)

    @property
    def count(self) -> int:
        """Current number of alive particles."""
        return self._count

    @property
    def alive_count(self) -> int:
        """Alias for :attr:`count`."""
        return self._count

    def clear(self) -> None:
        """Remove all alive particles without shrinking capacity."""
        if self._count > 0:
            self.textures[: self._count] = None
        self._count = 0
        self._tex_meta_cache.clear()

    def _reset_slice(self, idx: int | slice) -> None:
        self.age[idx] = 0.0
        self.lifetime[idx] = 1.0
        self.decay_rate[idx] = 1.0
        self.size[idx] = 1.0
        self.rotation[idx] = 0.0
        self.angular_velocity[idx] = 0.0
        self.tint[idx] = (255, 255, 255, 255)
        self.acc_x[idx] = 0.0
        self.acc_y[idx] = 0.0
        self.vel_cap_x[idx] = 99999.0
        self.vel_cap_y[idx] = 99999.0
        self.norm_x[idx] = 0.0
        self.norm_y[idx] = 0.0
        self.bounce[idx] = 0.0
        self.collides[idx] = False
        self.has_texture[idx] = False
        self.textures[idx] = None
        self.source_rect[idx] = 0.0
        self.has_source[idx] = False
        self.anim_id[idx] = 0
        self.anim_fps[idx] = 0.0
        self.anim_loop[idx] = False
        self.anim_phase[idx] = 0.0

    def _apply_animation_frames(self, start: int, stop: int) -> None:
        if stop <= start or not self._anim_clips:
            return
        anim_ids = self.anim_id[start:stop]
        if not np.any(anim_ids > 0):
            return
        ext = self._ext
        native = self._native_pool
        for aid in np.unique(anim_ids[anim_ids > 0]):
            aid_int = int(aid)
            clip = self._anim_clips.get(aid_int)
            if clip is None or clip.frame_count <= 0:
                continue
            ext.update_anim_clip(
                native,
                start,
                stop,
                aid_int,
                clip.rects,
                clip.frame_count,
                clip.frame_array if clip.multi_texture else None,
            )

    def _update_animations(self, n: int) -> None:
        if n <= 0 or not self._anim_clips:
            return
        self._apply_animation_frames(0, n)

    def emit(
        self,
        behavior: str = "idle",
        position: tuple[float, float] = (0.0, 0.0),
        velocity: tuple[float, float] = (0.0, 0.0),
        *,
        advance: float = 0.0,
        decay_rate: float = 1.0,
        **overrides: Any,
    ) -> bool:
        """Zero-allocation spawn for 1 particle directly into the SoA pool."""
        if self._count >= self.max_alive:
            self.spawn_rejected += 1
            return False
        if self._count >= self.capacity and not self._grow():
            self.spawn_rejected += 1
            return False

        bid = self._get_behavior_id(behavior)
        start = self._count
        self._count = start + 1
        view, borrowed = self._bind_view(bid, start)
        try:
            self._reset_slice(start)
            self.pos_x[start], self.pos_y[start] = position
            self.vel_x[start], self.vel_y[start] = velocity
            self.age[start] = advance
            self.decay_rate[start] = decay_rate
            self.behavior_id[start] = bid

            view.init()
            for key, val in overrides.items():
                setattr(view, key, val)
            if self.anim_id[start] > 0:
                self._apply_animation_frames(start, start + 1)
        except BaseException:
            self.textures[start : self._count] = None
            self._count = start
            raise
        finally:
            if borrowed:
                self._view_busy.discard(bid)
        return True

    def emit_burst(
        self,
        count: int,
        behavior: str = "idle",
        position: tuple[float, float] = (0.0, 0.0),
        *,
        speed_range: tuple[float, float] = (0.0, 0.0),
        angle_range: tuple[float, float] = (0.0, 360.0),
        spawn_radius: float = 0.0,
        lifetime_range: tuple[float, float] | None = None,
        advance: float = 0.0,
        decay_rate: float = 1.0,
        **overrides: Any,
    ) -> int:
        """Spawn ``count`` particles in one vectorized batch into the SoA pool."""
        if count <= 0:
            return 0
        if self._count >= self.max_alive:
            self.spawn_rejected += count
            return 0

        bid = self._get_behavior_id(behavior)
        available = self.max_alive - self._count
        n_spawn = min(count, available)
        self.spawn_rejected += count - n_spawn

        while self._count + n_spawn > self.capacity:
            if not self._grow():
                n_spawn = self.capacity - self._count
                break
        if n_spawn <= 0:
            return 0

        start = self._count
        end = start + n_spawn
        sl = slice(start, end)
        self._count = end
        view, borrowed = self._bind_view(bid, sl)
        try:
            self._reset_slice(sl)
            self.age[sl] = advance
            self.decay_rate[sl] = decay_rate
            self.behavior_id[sl] = bid

            ang_lo, ang_hi = (
                (angle_range[0], angle_range[1])
                if angle_range[0] <= angle_range[1]
                else (angle_range[1], angle_range[0])
            )
            spd_lo, spd_hi = (
                (speed_range[0], speed_range[1])
                if speed_range[0] <= speed_range[1]
                else (speed_range[1], speed_range[0])
            )
            angles = np.deg2rad(self._rng.uniform(ang_lo, ang_hi, size=n_spawn)).astype(
                np.float32
            )
            speeds = self._rng.uniform(spd_lo, spd_hi, size=n_spawn).astype(np.float32)

            if spawn_radius > 0.0:
                r = (
                    np.sqrt(self._rng.uniform(0.0, 1.0, size=n_spawn)) * spawn_radius
                ).astype(np.float32)
                off_angles = self._rng.uniform(0.0, 2.0 * np.pi, size=n_spawn).astype(
                    np.float32
                )
                self.pos_x[sl] = position[0] + np.cos(off_angles) * r
                self.pos_y[sl] = position[1] + np.sin(off_angles) * r
            else:
                self.pos_x[sl] = position[0]
                self.pos_y[sl] = position[1]

            self.vel_x[sl] = np.cos(angles) * speeds
            self.vel_y[sl] = np.sin(angles) * speeds

            view.init()
            if lifetime_range is not None:
                lt_lo, lt_hi = (
                    (lifetime_range[0], lifetime_range[1])
                    if lifetime_range[0] <= lifetime_range[1]
                    else (lifetime_range[1], lifetime_range[0])
                )
                self.lifetime[sl] = self._rng.uniform(
                    lt_lo, lt_hi, size=n_spawn
                ).astype(np.float32)
            for key, val in overrides.items():
                setattr(view, key, val)
            if np.any(self.anim_id[sl] > 0):
                self._apply_animation_frames(start, end)
        except BaseException:
            self.textures[start : self._count] = None
            self._count = start
            raise
        finally:
            if borrowed:
                self._view_busy.discard(bid)
        return n_spawn

    def play_effect(
        self, effect_name: str, position: tuple[float, float], **kwargs: Any
    ) -> None:
        """Run a registered composite particle effect recipe at ``position``."""
        effect_fn = self._local_effects.get(effect_name)
        if effect_fn is None:
            effect_fn = PARTICLE_EFFECTS.get(effect_name)
        if effect_fn is None:
            raise KeyError(f"Unknown particle effect: {effect_name!r}")
        effect_fn(self, position, **kwargs)

    def _run_behaviors(self, n: int, dt: float) -> None:
        sl = slice(0, n)
        active_bids = np.unique(self.behavior_id[sl])
        for bid in active_bids:
            bid_int = int(bid)
            view_proto = self._id_to_view[bid_int]
            if type(view_proto).behave is ParticleView.behave:
                continue
            idx = np.flatnonzero(self.behavior_id[sl] == bid_int)
            view, borrowed = self._bind_view(bid_int, idx)
            try:
                view.behave(dt)
            finally:
                if borrowed:
                    self._view_busy.discard(bid_int)

    def update(self, dt: float) -> None:
        """Advance behaviors, C physics/collisions, compaction, and animations."""
        if self._paused or self._count == 0 or dt <= 0.0:
            return
        n = self._count
        ext = self._ext

        ext.step_age_rot(self._native_pool, n, float(dt))

        self._run_behaviors(n, dt)

        native = self._native_pool

        phys = self.physics_source
        if phys is None:
            ext.step_physics(
                native, n, float(dt), None, 0, 0, 0, 0, 1.0, _COLLISION_EPS, None
            )
        else:
            grid_fn = getattr(phys, "get_solid_grid", None)
            grid_info = cast(
                "tuple[np.ndarray, int, int, int, int, float] | None",
                grid_fn() if callable(grid_fn) else None,
            )
            if grid_info is not None:
                grid, ox, oy, gw, gh, ts = grid_info
                ext.step_physics(
                    native,
                    n,
                    float(dt),
                    grid,
                    ox,
                    oy,
                    gw,
                    gh,
                    ts,
                    _COLLISION_EPS,
                    None,
                )
            else:
                query_cb = (
                    phys.query_solid_rect if hasattr(phys, "query_solid_rect") else phys
                )
                ext.step_physics(
                    native,
                    n,
                    float(dt),
                    None,
                    0,
                    0,
                    0,
                    0,
                    1.0,
                    _COLLISION_EPS,
                    query_cb,
                )

        # 4. Compaction (preserving child particles spawned during behave()) (C)
        self._count = int(ext.compact(self._native_pool, n, self._count))

        # 5. Update Spritesheet Animations for all surviving particles (C)
        self._update_animations(self._count)

    def _get_or_create_circle_texture(self) -> Texture2D:
        tex = self._circle_tex
        if tex is not None:
            return tex

        img = rl.GenImageColor(32, 32, (0, 0, 0, 0))
        try:
            rl.ImageDrawCircle(ffi.ptr(img), 16, 16, 15, (255, 255, 255, 255))
            raw = rl.LoadTextureFromImage(img)
        finally:
            rl.UnloadImage(img)
        rl.SetTextureFilter(raw, int(TextureFilter.TEXTURE_FILTER_BILINEAR))
        tex = Texture2D.from_raw(raw, texture_id="__particle_circle__")
        self._circle_tex = tex
        return tex

    @staticmethod
    def _make_tex_meta_resolver(
        renderer: Any,
    ) -> Callable[[Any], tuple[int, float, float, float, float, float, float]]:
        ubr = renderer._ubr

        def _resolve(tex: Any) -> tuple[int, float, float, float, float, float, float]:
            gpu_id = int(ubr.texture_id(tex))
            tw = float(tex.width) or 1.0
            th = float(tex.height) or 1.0
            sr = getattr(tex, "source_rect", None)
            if sr is not None:
                sx, sy, sw, sh = float(sr[0]), float(sr[1]), float(sr[2]), float(sr[3])
            else:
                sx, sy, sw, sh = 0.0, 0.0, tw, th
            return (gpu_id, 1.0 / tw, 1.0 / th, sx, sy, sw, sh)

        return _resolve

    def submit(
        self,
        *,
        layer: int = Layer.EFFECTS,
        z: float = 0.0,
        **kwargs: Any,
    ) -> None:
        """Submit visible particles directly to the renderer's UBR ``FrameBuffer``."""
        renderer: Renderer = self.one("@Renderer")
        n = self._count
        if n == 0:
            return

        if renderer._is_rendering:
            raise RuntimeError("cannot submit to renderer during flush_all")

        from plyunit.rendering.frame_buffer import is_depth_sorted_layer, pass_name_hash
        from plyunit.rendering.renderer import Y_SORT_LAYERS

        layer_int = int(layer)
        y_sort = bool(kwargs.get("y_sort", False))
        use_y_sort = y_sort or layer_int in Y_SORT_LAYERS
        y_sort_origin = float(kwargs.get("y_sort_origin", 0.0))
        pass_name = kwargs.get("pass_name")
        screen_space = kwargs.get("screen_space")
        scissor = kwargs.get("scissor")
        blend_mode = kwargs.get("blend_mode", BlendMode.ALPHA)
        shader = kwargs.get("shader")
        state_id = kwargs.get("state_id")

        item_pass = pass_name or ("ui" if layer_int >= int(Layer.UI) else "world")
        if item_pass == "default":
            item_pass = "world"
        item_screen_space = (
            layer_int >= int(Layer.UI) if screen_space is None else bool(screen_space)
        )
        item_state_id = (
            int(state_id)
            if state_id is not None
            else int(
                renderer.intern_state(
                    scissor=scissor, blend_mode=blend_mode, shader=shader
                )
            )
        )
        sort_key = float(y_sort_origin if use_y_sort else z)
        p_hash = pass_name_hash(item_pass)
        depth = is_depth_sorted_layer(layer_int, use_y_sort)

        n = self._count
        ext = self._ext
        native = self._native_pool
        fb = renderer._frame_buffer
        total_written = 0
        has_tex = self.has_texture[:n]
        need_circles = not bool(np.all(has_tex))
        need_sprites = bool(np.any(has_tex))

        if need_circles:
            circle_tex = self._get_or_create_circle_texture()
            circle_tex_id = int(renderer._ubr.texture_id(circle_tex))
            idx = 0
            while idx < n:
                if fb.remaining() <= 0:
                    fb._ensure_space(1)
                idx, written = ext.submit_circles_to_fb(
                    native,
                    n,
                    idx,
                    fb.pos_xy,
                    fb.size_wh,
                    fb.origin_xy,
                    fb.rotation_deg,
                    fb.rgba,
                    fb.uv_rect,
                    fb.tex_id,
                    fb.sort_key,
                    fb.layer,
                    fb.state_id,
                    fb.pass_hash,
                    fb.submit_index,
                    fb.depth_sorted,
                    fb.screen_space,
                    fb.count,
                    fb.capacity,
                    circle_tex_id,
                    sort_key,
                    layer_int,
                    item_state_id,
                    p_hash,
                    renderer._next_submit_index,
                    depth,
                    item_screen_space,
                )
                fb.count += written
                renderer._next_submit_index += written
                total_written += written
                if idx < n and fb.remaining() <= 0:
                    fb._ensure_space(1)

        if need_sprites:
            if self._tex_meta_renderer_id != id(renderer):
                self._tex_meta_cache.clear()
                self._tex_meta_renderer_id = id(renderer)
            resolve_cb = self._make_tex_meta_resolver(renderer)
            idx = 0
            while idx < n:
                if fb.remaining() <= 0:
                    fb._ensure_space(1)
                idx, written = ext.submit_sprites_to_fb(
                    native,
                    n,
                    idx,
                    fb.pos_xy,
                    fb.size_wh,
                    fb.origin_xy,
                    fb.rotation_deg,
                    fb.rgba,
                    fb.uv_rect,
                    fb.tex_id,
                    fb.sort_key,
                    fb.layer,
                    fb.state_id,
                    fb.pass_hash,
                    fb.submit_index,
                    fb.depth_sorted,
                    fb.screen_space,
                    fb.count,
                    fb.capacity,
                    self._tex_meta_cache,
                    resolve_cb,
                    self._center_sprites,
                    sort_key,
                    layer_int,
                    item_state_id,
                    p_hash,
                    renderer._next_submit_index,
                    depth,
                    item_screen_space,
                )
                fb.count += written
                renderer._next_submit_index += written
                total_written += written
                if idx < n and fb.remaining() <= 0:
                    fb._ensure_space(1)

        if renderer.profile_enabled and total_written:
            renderer.frame_profile["sprite_count"] = renderer.frame_profile.get(
                "sprite_count", 0.0
            ) + float(total_written)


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


@particle_effect("explosion")
def explosion_effect(
    pool: ParticlePool, position: tuple[float, float], scale: float = 1.0
) -> None:
    """Spawn a layered spark + ember + smoke burst explosion."""
    s = max(0.0, float(scale))
    if s <= 0.0:
        return
    pool.emit_burst(
        count=int(1200 * s),
        behavior="spark",
        position=position,
        speed_range=(90.0 * s, 420.0 * s),
        spawn_radius=6.0 * s,
        lifetime_range=(0.3, 0.85),
    )
    pool.emit_burst(
        count=int(300 * s),
        behavior="ember",
        position=position,
        speed_range=(30.0 * s, 160.0 * s),
        spawn_radius=10.0 * s,
        lifetime_range=(0.7, 1.5),
    )
    pool.emit_burst(
        count=int(150 * s),
        behavior="smoke",
        position=position,
        speed_range=(20.0 * s, 110.0 * s),
        spawn_radius=12.0 * s,
        lifetime_range=(0.6, 1.4),
    )
