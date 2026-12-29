"""Tests for Rust ``plyunit._native.particle`` simulation and direct FB submit."""

from __future__ import annotations

import copy
import importlib
import sys
from types import SimpleNamespace
from typing import Any, cast

import pytest

from plyunit.core.units.unit_registry import UnitRegistry
from plyunit.handler import Texture2D
from plyunit.native import load_particle
from plyunit.rendering.canvas import Canvas2D
from plyunit.rendering.frame_buffer import FrameBuffer, is_depth_sorted_layer
from plyunit.rendering.renderer import Renderer
from plyunit.services.particles import (
    ParticlePool,
    ParticleView,
    TileMapCollider,
    register_particle,
)
from plyunit.services.particles._registry import PARTICLE_EFFECTS, PARTICLE_VIEW_CLASSES
from plyunit.nodes.tilemap import TileMapNode
from plyunit.nodes.tilemap.schemas import (
    ChunkRT,
    MapConfig,
    MapSettingsRT,
    TilesetRuntime,
)


@pytest.fixture(autouse=True)
def isolated_registry(monkeypatch: pytest.MonkeyPatch) -> UnitRegistry:
    registry = UnitRegistry()
    monkeypatch.setattr(
        importlib.import_module("plyunit.core.units.unit"), "units", registry
    )
    return registry


@pytest.fixture(autouse=True)
def _preserve_particle_registries() -> Any:
    saved_views = dict(PARTICLE_VIEW_CLASSES)
    saved_effects = dict(PARTICLE_EFFECTS)
    yield
    PARTICLE_VIEW_CLASSES.clear()
    PARTICLE_VIEW_CLASSES.update(saved_views)
    PARTICLE_EFFECTS.clear()
    PARTICLE_EFFECTS.update(saved_effects)


def _make_fake_texture(
    gpu_id: int,
    width: float = 32.0,
    height: float = 32.0,
    source_rect: tuple[float, float, float, float] | None = None,
) -> Texture2D:
    raw: Any = SimpleNamespace(id=gpu_id, width=int(width), height=int(height))
    base = Texture2D.from_raw(raw, texture_id=f"tex_{gpu_id}")
    if source_rect is not None:
        return base.derive(
            texture_id=f"tex_{gpu_id}",
            parent_id=f"tex_{gpu_id}",
            source_rect=source_rect,
        )
    return base


class _StubUbr:
    def texture_id(self, handle: Any) -> int:
        if getattr(handle, "texture_id", None) == "__particle_circle__":
            return 999
        raw = getattr(handle, "raw_texture", None)
        if raw is not None and isinstance(getattr(raw, "id", None), int):
            return int(raw.id)
        return 100


def _make_tilemap() -> TileMapNode:
    tilemap = TileMapNode(
        "native_test_map",
        pass_name="world",
        margin_chunks=1,
        max_loaded_chunks=64,
    )
    tilemap.tile_size = 16
    tilemap.chunk_size = 4

    chunk_pos = [0] * 16
    chunk_pos[1 * 4 + 1] = 1
    chunk_pos[1 * 4 + 2] = 2

    chunk_neg = [0] * 16
    chunk_neg[2 * 4 + 2] = 1

    tilemap.config = MapConfig(
        settings=MapSettingsRT(
            tile_size=(16, 16),
            chunk_size=4,
            encoding="array",
            background_color=(0, 0, 0, 0),
        ),
        tilesets={
            1: TilesetRuntime(
                gid=1, asset_id="solid_wall", physics={"is_one_way": False}
            ),
            2: TilesetRuntime(
                gid=2, asset_id="one_way_plat", physics={"is_one_way": True}
            ),
        },
        chunks={
            "0,0": ChunkRT(chunk_x=0, chunk_y=0, gid_arrays={"1": chunk_pos}),
            "-1,-1": ChunkRT(chunk_x=-1, chunk_y=-1, gid_arrays={"1": chunk_neg}),
        },
    )
    return tilemap


def test_particle_fast_version_grow_and_fail_fast(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert load_particle().version() == "1.0.0-particle"

    pool = ParticlePool(initial_capacity=2, max_alive=16)
    for i in range(5):
        assert pool.emit("idle", (float(i), 0.0))
    assert pool.capacity >= 8

    monkeypatch.setitem(sys.modules, "plyunit._native", None)
    with pytest.raises(RuntimeError, match="plyunit._native is required"):
        ParticlePool(initial_capacity=4, max_alive=8)


def test_native_step_age_rot_drag_clamp_and_velocity_caps() -> None:
    @register_particle("mixed_phys")
    class MixedPhys(ParticleView):
        def init(self) -> None:
            self.set_lifetime(5.0)
            self.set_decay_rate(1.25)
            self.set_angular_velocity(-45.0)
            self.set_rotation(12.0)
            self.set_acc(0.0, 140.0)
            self.set_drag(15.0, 10.0)
            self.set_vel_cap(85.0, 95.0)

    class ZeroGravityPhys(MixedPhys):
        def init(self) -> None:
            super().init()
            self.set_acc_y(0.0)

    class NegAccPhys(MixedPhys):
        def init(self) -> None:
            super().init()
            self.set_acc(-50.0, -50.0)

    pool = ParticlePool(initial_capacity=8, max_alive=16, seed=42)
    pool.register_behavior("zero_grav_phys", ZeroGravityPhys)
    pool.register_behavior("neg_acc_phys", NegAccPhys)
    pool.emit("zero_grav_phys", (0.0, 0.0), (0.2, -0.1))
    pool.emit("mixed_phys", (10.0, 0.0), (120.0, 150.0))
    pool.emit("neg_acc_phys", (20.0, 0.0), (-120.0, -150.0))

    pool.update(0.016)
    assert float(pool.native.age[0]) == pytest.approx(0.016 * 1.25)
    assert float(pool.native.rotation[0]) == pytest.approx(12.0 - 45.0 * 0.016)
    assert float(pool.native.vel_x[0]) == pytest.approx(0.0, abs=1e-6)
    assert float(pool.native.vel_y[0]) == pytest.approx(0.0, abs=1e-6)
    assert float(pool.native.vel_x[1]) == pytest.approx(85.0)
    assert float(pool.native.vel_y[1]) == pytest.approx(95.0)
    assert float(pool.native.vel_x[2]) == pytest.approx(-85.0)
    assert float(pool.native.vel_y[2]) == pytest.approx(-95.0)


def test_tilemap_collider_solid_grid_and_rust_callback_collisions() -> None:
    tilemap = _make_tilemap()
    collider = TileMapCollider(tilemap, layer_id="1", require_physics=True)

    info = collider.get_solid_grid()
    assert info is not None
    grid, ox, oy, gw, gh, ts = info
    assert (ox, oy, gw, gh, ts) == (-4, -4, 8, 8, 16.0)
    assert grid.dtype == "u8"
    assert int(grid[5, 5]) == 1
    assert int(grid[5, 6]) == 0
    assert int(grid[2, 2]) == 1

    cached = collider.get_solid_grid()
    assert cached is not None and cached[0] is grid
    tilemap.tile_changed.emit(1, 1, "1")
    assert collider._grid_dirty is True
    rebuilt = collider.get_solid_grid()
    assert rebuilt is not None and rebuilt[0] is not grid
    collider.invalidate()
    assert collider._grid_dirty is True

    filtered = TileMapCollider(
        tilemap, layer_id="1", solid_gids={2}, require_physics=False
    )
    f_info = filtered.get_solid_grid()
    assert f_info is not None
    assert int(f_info[0][5, 5]) == 0
    assert int(f_info[0][5, 6]) == 1

    @register_particle("bouncer")
    class Bouncer(ParticleView):
        def init(self) -> None:
            self.set_lifetime(3.0)
            self.set_collides(True)
            self.set_bounce(0.75)

    pool = ParticlePool(physics_source=collider, initial_capacity=8, max_alive=16)
    pool.emit("bouncer", (15.0, 24.0), (150.0, 0.0))
    pool.emit("bouncer", (31.0, 24.0), (150.0, 0.0))
    pool.emit("bouncer", (-24.0, -15.0), (0.0, -150.0))
    pool.emit("bouncer", (-33.0, -24.0), (150.0, 0.0))

    pool.update(0.02)
    assert float(pool.native.pos_x[0]) == pytest.approx(16.0 - 1e-3, abs=1e-4)
    assert float(pool.native.vel_x[0]) == pytest.approx(-112.5)
    assert float(pool.native.vel_x[1]) == pytest.approx(150.0)
    assert float(pool.native.pos_y[2]) == pytest.approx(-16.0 + 1e-3, abs=1e-4)
    assert float(pool.native.vel_y[2]) == pytest.approx(112.5)
    assert float(pool.native.pos_x[3]) == pytest.approx(-32.0 - 1e-3, abs=1e-4)
    assert float(pool.native.vel_x[3]) == pytest.approx(-112.5)

    calls = 0

    def custom_wall(x: float, y: float) -> tuple[float, float, float, float] | None:
        nonlocal calls
        calls += 1
        if 10.0 <= x <= 20.0 and 0.0 <= y <= 10.0:
            return (10.0, 0.0, 20.0, 10.0)
        return None

    cb_pool = ParticlePool(physics_source=custom_wall, initial_capacity=4, max_alive=8)
    cb_pool.emit("bouncer", (9.5, 5.0), (100.0, 20.0))
    cb_pool.update(0.02)
    assert calls >= 2
    assert float(cb_pool.native.pos_x[0]) == pytest.approx(10.0 - 1e-3, abs=1e-4)
    assert float(cb_pool.native.vel_x[0]) == pytest.approx(-75.0)


def test_native_compact_reentrant_children_and_texture_refcounts() -> None:
    sentinel_tex = _make_fake_texture(41)

    @register_particle("child_tex")
    class ChildTex(ParticleView):
        def init(self) -> None:
            self.set_lifetime(4.0)
            self.set_texture(sentinel_tex)

    @register_particle("spawner_p")
    class SpawnerParent(ParticleView):
        def init(self) -> None:
            self.set_texture(sentinel_tex)

        def behave(self, dt: float) -> None:
            _ = dt
            self._pool.emit("child_tex", (99.0, 11.0))

    pool = ParticlePool(initial_capacity=2, max_alive=16)
    baseline_refs = sys.getrefcount(sentinel_tex)
    pool.emit("spawner_p", (1.0, 2.0), lifetime=0.05)
    pool.emit("child_tex", (3.0, 4.0), lifetime=2.0)
    assert sys.getrefcount(sentinel_tex) == baseline_refs + 2

    pool.update(0.1)
    assert pool.count == 2
    assert pool.capacity >= 4
    assert pool.get_texture(0) is sentinel_tex
    assert pool.get_texture(1) is sentinel_tex
    assert sys.getrefcount(sentinel_tex) == baseline_refs + 2

    pool.clear()
    assert sys.getrefcount(sentinel_tex) == baseline_refs


def test_native_update_anim_clip_lifetime_fps_and_multi_texture() -> None:
    tex_sheet = _make_fake_texture(11, width=128.0, height=32.0)
    tex_f0 = _make_fake_texture(21, width=32.0, height=32.0)
    tex_f1 = _make_fake_texture(22, width=32.0, height=32.0)
    tex_f2 = _make_fake_texture(23, width=32.0, height=32.0)

    @register_particle("anim_life")
    class AnimLife(ParticleView):
        def init(self) -> None:
            self.set_lifetime(1.0)
            self.set_spritesheet_grid(
                tex_sheet, frame_count=4, sheet_cols=4, frame_size=(32, 32)
            )

    @register_particle("anim_fps_loop")
    class AnimFpsLoop(ParticleView):
        def init(self) -> None:
            self.set_lifetime(2.0)
            self.set_spritesheet_grid(
                tex_sheet,
                frame_count=4,
                sheet_cols=4,
                frame_size=(32, 32),
                fps=10.0,
                loop=True,
                phase=1.0,
            )

    @register_particle("anim_multi_clamp")
    class AnimMultiClamp(ParticleView):
        def init(self) -> None:
            self.set_lifetime(2.0)
            self.set_frames([tex_f0, tex_f1, tex_f2], fps=4.0, loop=False)

    pool = ParticlePool(initial_capacity=8, max_alive=16)
    pool.emit("anim_life", (0.0, 0.0))
    pool.emit("anim_fps_loop", (10.0, 0.0))
    pool.emit("anim_multi_clamp", (20.0, 0.0))

    assert pool.native.source_rect[0] == pytest.approx((0.0, 0.0, 32.0, 32.0))
    assert pool.get_texture(2) is tex_f0

    pool.update(0.5)
    assert pool.native.source_rect[0] == pytest.approx((64.0, 0.0, 32.0, 32.0))
    assert pool.native.source_rect[1] == pytest.approx((64.0, 0.0, 32.0, 32.0))
    assert pool.get_texture(2) is tex_f2

    pool.update(0.75)
    assert pool.count == 2
    assert pool.get_texture(1) is tex_f2


def test_native_fb_submit_ubr_ysort_cache_and_chunked_flush(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fb = FrameBuffer(capacity=16)
    renderer = Renderer(canvas=Canvas2D(), ubr=cast("Any", _StubUbr()), frame_buffer=fb)
    renderer.profile_enabled = True
    renderer.reset_frame()

    tex_a = _make_fake_texture(
        10, width=64.0, height=32.0, source_rect=(0.0, 0.0, 16.0, 16.0)
    )
    tex_b = _make_fake_texture(20, width=32.0, height=32.0)

    pool = ParticlePool(initial_capacity=8, max_alive=32)

    pool.emit("idle", (100.0, 200.0), size=5.0, tint=(10, 20, 30, 255))
    pool.emit("idle", (0.0, 0.0), size=5.0, tint=(255, 255, 255, 0))
    pool.emit("idle", (0.0, 0.0), size=0.0, texture=tex_a)
    pool.emit(
        "idle",
        (50.0, 60.0),
        size=2.0,
        rotation=45.0,
        tint=(200, 100, 50, 128),
        texture=tex_a,
        source_rect=(16.0, 0.0, 16.0, 32.0),
    )
    pool.emit("idle", (10.0, 20.0), size=1.0, texture=tex_b)

    pool.submit(pass_name="world", layer=1, z=0.5)
    assert fb.count == 3
    assert renderer.frame_profile.get("sprite_count") == pytest.approx(3.0)

    resolved_ids: list[str | None] = []
    orig_tid = renderer._ubr.texture_id

    def counting_tid(h: Any) -> int:
        resolved_ids.append(getattr(h, "texture_id", None))
        return orig_tid(h)

    monkeypatch.setattr(renderer._ubr, "texture_id", counting_tid)
    renderer.reset_frame()
    pool.submit(pass_name="world", layer=1, z=0.5)
    assert resolved_ids == ["__particle_circle__"]
    assert fb.count == 3

    renderer.reset_frame()
    pool.submit(pass_name="world", layer=1, z=0.0, y_sort=True, y_sort_origin=123.5)
    assert fb.count == 3
    assert all(float(k) == pytest.approx(123.5) for k in fb.sort_key[:3])
    expected_depth = is_depth_sorted_layer(1, True)
    assert all(bool(d) == expected_depth for d in fb.depth_sorted[:3])

    pool.destroy()
    renderer.destroy()

    small_fb = FrameBuffer(capacity=4)
    small_renderer = Renderer(
        canvas=Canvas2D(),
        ubr=cast("Any", _StubUbr()),
        frame_buffer=small_fb,
    )
    small_renderer.profile_enabled = True
    small_renderer.reset_frame()

    flushed_counts: list[int] = []
    monkeypatch.setattr(
        small_renderer,
        "_submit_prepared",
        lambda _direct, n_sprites, _n_runs: flushed_counts.append(n_sprites),
    )

    big_pool = ParticlePool(initial_capacity=16, max_alive=32)
    for i in range(6):
        big_pool.emit("idle", (float(i), 0.0), size=4.0)
    for i in range(5):
        big_pool.emit("idle", (float(i), 10.0), size=1.0, texture=copy.copy(tex_a))
    big_pool.emit("idle", (0.0, 0.0), size=0.0)

    big_pool.submit(pass_name="world", layer=1)
    assert sum(flushed_counts) + small_fb.count == 11
    assert int(small_renderer.frame_profile.get("force_flush_count", 0.0)) >= 2

    big_pool.destroy()


def test_particle_view_batch_methods_and_properties() -> None:
    tex = _make_fake_texture(42, 32.0, 32.0)

    class _FullView(ParticleView):
        def init(self) -> None:
            assert self.count >= 1
            u = self.rand_uniform(1.0, 2.0)
            i = self.rand_int(0, 5)
            assert 1.0 <= u <= 2.0
            assert 0 <= i < 5
            self.set_pos(10.0, 20.0)
            self.add_pos(1.0, 2.0)
            self.set_vel(5.0, 6.0)
            self.set_vel_x(1.0)
            self.set_vel_y(2.0)
            self.add_vel(1.0, 1.0)
            self.add_vel_x(0.5)
            self.add_vel_y(0.5)
            self.mul_vel(2.0, 2.0)
            self.set_acc(1.0, 2.0)
            self.set_acc_x(3.0)
            self.set_vel_cap_y(100.0)
            self.set_norm_y(0.9)
            self.set_age(0.1)
            self.set_size(4.0)
            self.add_size(1.0)
            self.set_rotation(15.0)
            self.set_rotation_random(0.0, 90.0)
            self.set_angular_velocity_random(-10.0, 10.0)
            self.set_vel_random((-5.0, 5.0), (-5.0, 5.0))
            self.add_vel_x_random(-1.0, 1.0, scale=0.5)
            self.set_anim_phase_random(0.0, 1.0)
            self.set_texture(tex)
            self.set_source_rect((0.0, 0.0, 16.0, 16.0))
            assert self.asset_id == "tex_42"
            assert self.spritesheet is None

        def behave(self, dt: float) -> None:
            self.lerp_size_by_life(8.0, 2.0)
            self.lerp_tint_by_life((255.0, 255.0, 255.0, 255.0), (0.0, 0.0, 0.0, 0.0))

    register_particle("full_view")(_FullView)

    pool = ParticlePool(initial_capacity=8, max_alive=16)
    pool.emit("full_view", (0.0, 0.0), lifetime=2.0)
    pool.emit("full_view", (1.0, 1.0), lifetime=2.0)
    pool.update(0.1)

    empty_view = ParticleView(pool)
    empty_view._bind_range(0, 0)
    assert empty_view.count == 0
    assert empty_view.asset_id is None
    assert empty_view.spritesheet is None

    pool.destroy()

