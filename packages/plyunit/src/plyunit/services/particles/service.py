"""Dense native-owned Rust SoA ``ParticlePool(ServiceUnit)``.

All particle behaviors and composite effects share contiguous Rust SoA vectors
with explicit batch operations on ``ParticleView``, deterministic native RNG,
spritesheet animation, tile collision physics, and direct submission into
``NativeFrameBuffer`` without per-frame Python index-list allocations.
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any, cast

import raylib as rl
from raylib.enums import TextureFilter

from plyunit._constants import Y_SORT_LAYERS
from plyunit.core.units.service_unit import ServiceUnit
from plyunit.handler import Texture2D
from plyunit.native import (
    NativeBuffer,
    NativeParticlePool,
    load_buffer,
    load_particle,
)
from plyunit.rendering.enum import BlendMode
from plyunit.utils import ffi
from plyunit.utils.rendering import is_depth_sorted_layer, pass_name_hash

from ._constants import (
    _COLLISION_EPS,
    _DEFAULT_INITIAL,
    _DEFAULT_MAX_ALIVE,
)
from ._models import SpriteSheetAnimation
from ._particle_view import ParticleView
from ._registry import (
    PARTICLE_EFFECTS,
    PARTICLE_VIEW_CLASSES,
)
from ._types import TileCollider
from ._utils import _is_multi_texture, _raw_texture_identity

if TYPE_CHECKING:
    from plyunit.core.app import App
    from plyunit.core.types import RectType
    from plyunit.handler import Shader
    from plyunit.rendering import Renderer
    from plyunit.services.animations import Animations
    from plyunit.services.assets import Assets


def _apply_emit_overrides(
    view: ParticleView,
    *,
    lifetime: float | None = None,
    size: float | None = None,
    tint: tuple[float, float, float, float] | None = None,
    alpha: float | None = None,
    rotation: float | None = None,
    texture: Texture2D | None = None,
    source_rect: RectType | None = None,
) -> None:
    """Apply explicit typed override parameters onto a bound ParticleView."""
    if lifetime is not None:
        view.set_lifetime(float(lifetime))
    if size is not None:
        view.set_size(float(size))
    if tint is not None:
        view.set_tint(float(tint[0]), float(tint[1]), float(tint[2]), float(tint[3]))
    if alpha is not None:
        view.set_alpha(float(alpha))
    if rotation is not None:
        view.set_rotation(float(rotation))
    if texture is not None:
        view.set_texture(texture)
    if source_rect is not None:
        view.set_source_rect(source_rect)


class ParticlePool(ServiceUnit):
    """Singleton ``ServiceUnit`` storing all particle effects in native Rust SoA."""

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
        if max_alive < 1:
            raise ValueError("max_alive must be >= 1")
        if initial_capacity < 1:
            raise ValueError("initial_capacity must be >= 1")

        self._app: App | None = None
        self.physics_source = self._coerce_physics_source(physics_source)
        self.max_alive = max_alive
        self.spawn_rejected = 0
        self._auto_update = auto_update
        self._paused = False
        self._connected_fixed = False
        self._center_sprites = center_sprites

        self._behavior_to_id: dict[str, int] = {}
        self._id_to_view: list[ParticleView] = []
        self._view_busy: set[int] = set()
        self._local_behaviors: dict[str, type[ParticleView]] = {}
        self._local_effects: dict[str, Callable[..., None]] = {}

        self._anim_clips: dict[int, SpriteSheetAnimation] = {}
        self._anim_cache: dict[tuple[Any, ...], int] = {}
        self._next_anim_id = 1
        self._native: NativeParticlePool = load_particle().NativeParticlePool(
            initial_capacity, max_alive, seed
        )
        self._circle_tex: Texture2D | None = None
        self._tex_meta_cache: dict[
            Any, tuple[int, float, float, float, float, float, float]
        ] = {}
        self._tex_meta_renderer_id: int = 0

        super().__init__(name or "ParticlePool", tags={"service", "particles"})

    @property
    def native(self) -> NativeParticlePool:
        """Underlying Rust ``NativeParticlePool`` SoA handle."""
        return self._native

    @property
    def capacity(self) -> int:
        return self._native.capacity

    @property
    def count(self) -> int:
        """Current number of alive particles."""
        return self._native.count

    def get_texture(self, index: int) -> Any:
        """Return the Python texture handle stored at particle slot ``index``."""
        return self._native.get_texture(index)

    def _grow(self) -> bool:
        return self._native.grow()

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
        self._anim_clips.clear()
        self._anim_cache.clear()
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
        if hasattr(source, "query_solid_rect") or callable(source):
            return source
        raise TypeError("physics_source must be None, a TileCollider, or callable")

    def register_behavior(
        self,
        name: str,
        view_cls: type[ParticleView],
        *,
        replace: bool = False,
    ) -> None:
        """Register a behavior class locally on this pool (fail-fast on duplicate)."""
        from plyunit.utils.exceptions import DuplicateAssetError

        if not isinstance(name, str) or not name.strip():
            raise ValueError("Particle behavior name must be a non-empty string")
        if not isinstance(view_cls, type) or not issubclass(view_cls, ParticleView):
            raise TypeError(
                f"Particle behavior {name!r} must inherit from ParticleView"
            )
        if name in self._local_behaviors and not replace:
            raise DuplicateAssetError("particle_behavior", name)
        self._local_behaviors[name] = view_cls

    def register_effect(
        self,
        name: str,
        func: Callable[..., None],
        *,
        replace: bool = False,
    ) -> None:
        """Register a composite effect recipe locally on this pool."""
        from plyunit.utils.exceptions import DuplicateAssetError

        if not isinstance(name, str) or not name.strip():
            raise ValueError("Particle effect name must be a non-empty string")
        if not callable(func):
            raise TypeError(f"Particle effect {name!r} must be callable")
        if name in self._local_effects and not replace:
            raise DuplicateAssetError("particle_effect", name)
        self._local_effects[name] = func

    def has_behavior(self, name: str) -> bool:
        """Return ``True`` if ``name`` is registered locally or globally."""
        return name in self._local_behaviors or name in PARTICLE_VIEW_CLASSES

    def has_effect(self, name: str) -> bool:
        """Return ``True`` if ``name`` is registered locally or globally."""
        return name in self._local_effects or name in PARTICLE_EFFECTS

    def _get_behavior_id(self, name: str) -> int:
        view_cls = self._local_behaviors.get(name) or PARTICLE_VIEW_CLASSES.get(name)
        if view_cls is None:
            raise KeyError(f"Unknown particle behavior: {name!r}")
        bid = self._behavior_to_id.get(name)
        if bid is None:
            bid = len(self._id_to_view)
            self._behavior_to_id[name] = bid
            self._id_to_view.append(view_cls(self))
        elif type(self._id_to_view[bid]) is not view_cls:
            self._id_to_view[bid] = view_cls(self)
        return bid

    def _acquire_view(self, bid: int) -> tuple[ParticleView, bool]:
        if bid in self._view_busy:
            return type(self._id_to_view[bid])(self), False
        self._view_busy.add(bid)
        return self._id_to_view[bid], True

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
        rects: NativeBuffer | None = None,
        asset_id: str | None = None,
        region_ids: tuple[str, ...] | None = None,
        grid_spec: tuple[int, int, tuple[float, float], tuple[float, float]]
        | None = None,
    ) -> SpriteSheetAnimation:
        if rects is not None:
            resolved_rects = rects
        else:
            nb = load_buffer().NativeBuffer.empty_resizable(
                "f32", cols=4, capacity=max(len(frames), 1)
            )
            for f in frames:
                sr = f.source_rect
                nb.push_4(float(sr[0]), float(sr[1]), float(sr[2]), float(sr[3]))
            resolved_rects = nb.freeze()
        return SpriteSheetAnimation(
            frames=frames,
            rects=resolved_rects,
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
        if all_str:
            key: tuple[Any, ...] = ("frames_str", frames)
            existing_id = self._anim_cache.get(key)
            if existing_id is not None:
                return existing_id, self._anim_clips[existing_id]
            assets: Assets = self.one("@Assets")
            resolved = tuple(assets.get_asset(name) for name in frames)
            region_ids: tuple[str, ...] | None = frames
        else:
            resolved = tuple(
                self.one("@Assets").get_asset(item) if isinstance(item, str) else item
                for item in frames
            )
            key = (
                "frames_id",
                tuple(
                    (
                        getattr(f, "asset_id", ""),
                        getattr(f, "generation", 0),
                        _raw_texture_identity(f),
                    )
                    for f in resolved
                ),
            )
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
        if frame_count < 1:
            raise ValueError("frame_count must be >= 1")
        if sheet_cols < 1:
            raise ValueError("sheet_cols must be >= 1")
        w = float(frame_size[0])
        h = float(frame_size[1])
        if w <= 0.0 or h <= 0.0:
            raise ValueError("frame_size dimensions must be > 0")

        base_rect = getattr(tex, "source_rect", (0.0, 0.0, 0.0, 0.0))
        ox = float(base_rect[0]) + float(frame_origin[0])
        oy = float(base_rect[1]) + float(frame_origin[1])
        rects = load_buffer().NativeBuffer.empty_resizable(
            "f32", cols=4, capacity=frame_count
        )
        for fi in range(frame_count):
            col = fi % sheet_cols
            row = fi // sheet_cols
            rects.push_4(ox + col * w, oy + row * h, w, h)

        return self._build_clip_from_frames(
            (tex,) * frame_count,
            rects=rects.freeze(),
            asset_id=asset_id,
            grid_spec=(
                frame_count,
                sheet_cols,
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
            frame_count,
            sheet_cols,
            (float(frame_size[0]), float(frame_size[1])),
            (float(frame_origin[0]), float(frame_origin[1])),
        )
        key: tuple[Any, ...] = (
            ("grid_str", texture, *spec_key)
            if is_str
            else (
                "grid_tex",
                getattr(texture, "asset_id", ""),
                getattr(texture, "generation", 0),
                _raw_texture_identity(texture),
                *spec_key,
            )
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
        rects = load_buffer().NativeBuffer.empty_resizable(
            "f32", cols=4, capacity=max(len(anim_clip.frames), 1)
        )
        for frame in anim_clip.frames:
            if frame.texture is not None:
                tex = frame.texture
            elif frame.asset_id is not None:
                assets: Assets = self.one("@Assets")
                tex = assets.get_asset(frame.asset_id)
            else:
                raise RuntimeError("AnimationFrame requires either texture or asset_id")
            resolved_frames.append(tex)
            sr = frame.source_rect if frame.source_rect is not None else tex.source_rect
            rects.push_4(float(sr[0]), float(sr[1]), float(sr[2]), float(sr[3]))
        return self._build_clip_from_frames(
            tuple(resolved_frames), rects=rects.freeze()
        )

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
        key = ("anim_clip", clip_name, getattr(anim_clip, "generation", 0))
        existing_id = self._anim_cache.get(key)
        if existing_id is not None:
            return (
                existing_id,
                self._anim_clips[existing_id],
                default_fps,
                anim_clip.loop,
            )

        clip = self._build_animations_clip(anim_clip)
        clip_id, stored = self._register_anim_clip(clip, key)
        return clip_id, stored, default_fps, anim_clip.loop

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

        native = self._native
        n = native.count
        if n == 0:
            return

        for i in range(n):
            if native.anim_id[i] > 0 or not native.has_texture[i]:
                continue
            tex = native.get_texture(i)
            if tex is None:
                continue
            tid = getattr(tex, "texture_id", None)
            if (
                tid is not None
                and tid in delta_map
                and getattr(tex, "generation", 0) > 0
            ):
                with contextlib.suppress(KeyError):
                    native.set_texture_at(i, assets.get_asset(tid))
                if native.has_source[i]:
                    dx, dy = delta_map[tid]
                    native.offset_source_rect_at(i, dx, dy)
                continue
            raw_key = _raw_texture_identity(tex)
            entry = texture_map.get(raw_key)
            if entry is not None:
                page, dx, dy = entry
                old_rect = getattr(tex, "source_rect", (0.0, 0.0, 0.0, 0.0))
                native.set_texture_at(
                    i,
                    page.derive(
                        texture_id=getattr(tex, "texture_id", "particle"),
                        parent_id=page.texture_id,
                        source_rect=(
                            old_rect[0] + dx,
                            old_rect[1] + dy,
                            old_rect[2],
                            old_rect[3],
                        ),
                    ),
                )
                if native.has_source[i]:
                    native.offset_source_rect_at(i, dx, dy)

        for aid in native.active_anim_ids(0, n):
            clip = self._anim_clips.get(aid)
            if clip is not None and not clip.multi_texture:
                native.set_anim_texture_for_clip(n, aid, clip.frames[0])
        self._apply_animation_frames(0, n)

    def clear(self) -> None:
        """Remove all alive particles without shrinking capacity."""
        self._native.clear()
        self._tex_meta_cache.clear()

    def _apply_animation_frames(self, start: int, stop: int) -> None:
        if stop <= start or not self._anim_clips:
            return
        native = self._native
        for aid in native.active_anim_ids(start, stop):
            clip = self._anim_clips.get(aid)
            if clip is None or clip.frame_count <= 0:
                continue
            native.update_anim_clip(
                start,
                stop,
                aid,
                clip.rects,
                clip.frame_count,
                clip.frames if clip.multi_texture else None,
            )

    def emit(
        self,
        behavior: str = "idle",
        position: tuple[float, float] = (0.0, 0.0),
        velocity: tuple[float, float] = (0.0, 0.0),
        *,
        advance: float = 0.0,
        decay_rate: float = 1.0,
        lifetime: float | None = None,
        size: float | None = None,
        tint: tuple[float, float, float, float] | None = None,
        alpha: float | None = None,
        rotation: float | None = None,
        texture: Texture2D | None = None,
        source_rect: RectType | None = None,
    ) -> bool:
        """Spawn 1 particle directly into native Rust SoA."""
        native = self._native
        if native.count >= self.max_alive:
            self.spawn_rejected += 1
            return False
        if native.count >= native.capacity and not native.grow():
            self.spawn_rejected += 1
            return False

        bid = self._get_behavior_id(behavior)
        start = native.count
        slot = native.alloc_single(
            bid,
            float(position[0]),
            float(position[1]),
            float(velocity[0]),
            float(velocity[1]),
            float(advance),
            float(decay_rate),
        )
        view, borrowed = self._acquire_view(bid)
        view._bind_single(slot)
        try:
            view.init()
            _apply_emit_overrides(
                view,
                lifetime=lifetime,
                size=size,
                tint=tint,
                alpha=alpha,
                rotation=rotation,
                texture=texture,
                source_rect=source_rect,
            )
            if native.anim_id[slot] > 0:
                self._apply_animation_frames(slot, slot + 1)
        except BaseException:
            native.rollback(start)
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
        lifetime: float | None = None,
        size: float | None = None,
        tint: tuple[float, float, float, float] | None = None,
        alpha: float | None = None,
        rotation: float | None = None,
        texture: Texture2D | None = None,
        source_rect: RectType | None = None,
    ) -> int:
        """Spawn ``count`` particles in one Rust batch into native SoA."""
        if count <= 0:
            return 0
        native = self._native
        if native.count >= self.max_alive:
            self.spawn_rejected += count
            return 0

        bid = self._get_behavior_id(behavior)
        available = self.max_alive - native.count
        n_spawn = min(count, available)
        self.spawn_rejected += count - n_spawn

        while native.count + n_spawn > native.capacity:
            if not native.grow():
                n_spawn = native.capacity - native.count
                break
        if n_spawn <= 0:
            return 0

        prev_count = native.count
        start, end = native.alloc_burst(
            n_spawn,
            bid,
            float(position[0]),
            float(position[1]),
            float(speed_range[0]),
            float(speed_range[1]),
            float(angle_range[0]),
            float(angle_range[1]),
            float(spawn_radius),
            float(advance),
            float(decay_rate),
        )
        view, borrowed = self._acquire_view(bid)
        view._bind_range(start, end)
        try:
            view.init()
            if lifetime_range is not None:
                view.set_lifetime_random(
                    float(lifetime_range[0]), float(lifetime_range[1])
                )
            _apply_emit_overrides(
                view,
                lifetime=lifetime,
                size=size,
                tint=tint,
                alpha=alpha,
                rotation=rotation,
                texture=texture,
                source_rect=source_rect,
            )
            if native.active_anim_ids(start, end):
                self._apply_animation_frames(start, end)
        except BaseException:
            native.rollback(prev_count)
            raise
        finally:
            if borrowed:
                self._view_busy.discard(bid)
        return n_spawn

    def play_effect(
        self,
        effect_name: str,
        position: tuple[float, float],
        *,
        params: Mapping[str, Any] | None = None,
    ) -> None:
        """Run a registered composite particle effect recipe at ``position``."""
        effect_fn = self._local_effects.get(effect_name) or PARTICLE_EFFECTS.get(
            effect_name
        )
        if effect_fn is None:
            raise KeyError(f"Unknown particle effect: {effect_name!r}")
        if params:
            effect_fn(self, position, **params)
        else:
            effect_fn(self, position)

    def _run_behaviors(self, n: int, dt: float) -> None:
        groups = self._native.prepare_behavior_groups(n)
        for bid, group_slot in groups:
            view_proto = self._id_to_view[bid]
            if type(view_proto).behave is ParticleView.behave:
                continue
            view, borrowed = self._acquire_view(bid)
            view._bind_group(group_slot)
            try:
                view.behave(dt)
            finally:
                if borrowed:
                    self._view_busy.discard(bid)

    def update(self, dt: float) -> None:
        """Advance behaviors, Rust physics/collisions, compaction, and animations."""
        native = self._native
        if self._paused or native.count == 0 or dt <= 0.0:
            return
        n = native.count
        dt_f = float(dt)

        native.step_age_rot(n, dt_f)
        self._run_behaviors(n, dt_f)

        phys = self.physics_source
        if phys is None:
            native.step_physics(n, dt_f, None, 0, 0, 0, 0, 1.0, _COLLISION_EPS, None)
        else:
            grid_fn = getattr(phys, "get_solid_grid", None)
            grid_info = cast(
                "tuple[NativeBuffer, int, int, int, int, float] | None",
                grid_fn() if callable(grid_fn) else None,
            )
            if grid_info is not None:
                grid, ox, oy, gw, gh, ts = grid_info
                native.step_physics(
                    n, dt_f, grid, ox, oy, gw, gh, ts, _COLLISION_EPS, None
                )
            else:
                query_cb = (
                    phys.query_solid_rect if hasattr(phys, "query_solid_rect") else phys
                )
                native.step_physics(
                    n, dt_f, None, 0, 0, 0, 0, 1.0, _COLLISION_EPS, query_cb
                )

        new_count = native.compact(n, native.count)
        self._apply_animation_frames(0, new_count)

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
        pass_name: str,
        layer: int = 0,
        z: float = 0.0,
        y_sort: bool = False,
        y_sort_origin: float = 0.0,
        screen_space: bool = False,
        scissor: RectType | None = None,
        blend_mode: BlendMode | int = BlendMode.ALPHA,
        shader: Shader | None = None,
        state_id: int | None = None,
    ) -> None:
        """Submit visible particles directly into ``NativeFrameBuffer``."""
        renderer: Renderer = self.one("@Renderer")
        native = self._native
        n = native.count
        if n == 0:
            return

        renderer.ensure_not_flushing()

        layer_int = layer
        use_y_sort = y_sort or layer_int in Y_SORT_LAYERS
        item_state_id = (
            state_id
            if state_id is not None
            else renderer.intern_state(
                scissor=scissor, blend_mode=blend_mode, shader=shader
            )
        )
        sort_key = float(float(y_sort_origin) if use_y_sort else z)
        p_hash = pass_name_hash(pass_name)
        depth = is_depth_sorted_layer(layer_int, use_y_sort)

        fb = renderer._frame_buffer
        fb_native = fb.native
        total_written = 0
        need_circles, need_sprites = native.has_circles_and_sprites(n)

        if need_circles:
            circle_tex = self._get_or_create_circle_texture()
            circle_tex_id = renderer._ubr.texture_id(circle_tex)
            idx = 0
            while idx < n:
                if fb.remaining() <= 0:
                    fb._ensure_space(1)
                idx, written = native.submit_circles_to_fb(
                    n,
                    idx,
                    fb_native,
                    circle_tex_id,
                    sort_key,
                    layer_int,
                    item_state_id,
                    p_hash,
                    renderer._next_submit_index,
                    depth,
                    screen_space,
                )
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
                idx, written = native.submit_sprites_to_fb(
                    n,
                    idx,
                    fb_native,
                    self._tex_meta_cache,
                    resolve_cb,
                    self._center_sprites,
                    sort_key,
                    layer_int,
                    item_state_id,
                    p_hash,
                    renderer._next_submit_index,
                    depth,
                    screen_space,
                )
                renderer._next_submit_index += written
                total_written += written
                if idx < n and fb.remaining() <= 0:
                    fb._ensure_space(1)

        if renderer.profile_enabled and total_written:
            renderer.frame_profile["sprite_count"] = renderer.frame_profile.get(
                "sprite_count", 0.0
            ) + float(total_written)
