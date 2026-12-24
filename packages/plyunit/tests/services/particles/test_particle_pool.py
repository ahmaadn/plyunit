"""Tests for ParticlePool(ServiceUnit), ParticleView, Assets spritesheets,
tile collisions, renderer submission, and ParticleEmitter.
"""

from __future__ import annotations

import importlib
import json
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import MagicMock

import numpy as np
import pytest

from plyunit.core.app import App
from plyunit.core.components.builtin import ParticleEmitter
from plyunit.core.units.node_unit import NodeUnit
from plyunit.core.units.unit_registry import NoResultFound, UnitRegistry
from plyunit.rendering.canvas import Canvas2D
from plyunit.rendering.frame_buffer import FrameBuffer
from plyunit.rendering.renderer import Renderer
from plyunit.services.animations import AnimationClip, AnimationFrame, Animations
from plyunit.services.assets import Assets
from plyunit.services.assets.schemas import TextureProperty
from plyunit.services.particles import (
    ParticlePool,
    ParticleView,
    TileMapCollider,
    particle_effect,
    register_particle,
)
from plyunit.services.particles.service import (
    PARTICLE_EFFECTS,
    PARTICLE_VIEW_CLASSES,
    SpriteSheetAnimation,
)


@pytest.fixture(autouse=True)
def isolated_registry(monkeypatch: pytest.MonkeyPatch) -> UnitRegistry:
    """Keep ServiceUnit singletons isolated per test."""
    registry = UnitRegistry()
    monkeypatch.setattr(
        importlib.import_module("plyunit.core.units.unit"), "units", registry
    )
    return registry


@pytest.fixture(autouse=True)
def preserve_global_particle_registries():
    """Restore global particle behavior/effect registries after each test."""
    saved_views = dict(PARTICLE_VIEW_CLASSES)
    saved_effects = dict(PARTICLE_EFFECTS)
    try:
        yield
    finally:
        PARTICLE_VIEW_CLASSES.clear()
        PARTICLE_VIEW_CLASSES.update(saved_views)
        PARTICLE_EFFECTS.clear()
        PARTICLE_EFFECTS.update(saved_effects)


@dataclass(eq=False)
class FakeRawTexture:
    id: int
    width: int
    height: int
    format: int = 7
    mipmaps: int = 1
    unloaded: bool = False


@dataclass(eq=False)
class FakeTexture:
    raw_texture: FakeRawTexture
    width: int
    height: int
    texture_id: str
    parent_id: str
    source_rect: tuple[float, float, float, float]
    metadata: TextureProperty = field(default_factory=TextureProperty)
    format_id: int = 7

    def derive(
        self,
        *,
        texture_id: str,
        parent_id: str,
        source_rect: tuple[float, float, float, float],
    ) -> FakeTexture:
        return replace(
            self,
            texture_id=texture_id,
            parent_id=parent_id,
            source_rect=source_rect,
        )


def make_texture(
    native_id: int = 1, width: int = 16, height: int = 16, *, texture_id: str = "tex"
) -> FakeTexture:
    return FakeTexture(
        raw_texture=FakeRawTexture(native_id, width, height),
        width=width,
        height=height,
        texture_id=texture_id,
        parent_id=texture_id,
        source_rect=(0.0, 0.0, float(width), float(height)),
    )


class _StubUbr:
    """Minimal UBR texture-id stub for headless UBR FrameBuffer tests."""

    def texture_id(self, handle: Any) -> int:
        if getattr(handle, "texture_id", None) == "__particle_circle__":
            return 999
        raw = getattr(handle, "raw_texture", None)
        if raw is not None and isinstance(getattr(raw, "id", None), int):
            return int(raw.id)
        return 100


@pytest.fixture
def assets_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Assets, MagicMock, Path]:
    """Create an Assets service backed by mocked raylib image/texture APIs."""
    service_mod = importlib.import_module("plyunit.services.assets.service")
    handler_mod = importlib.import_module("plyunit.handler")
    native = MagicMock()
    native.ffi.addressof.side_effect = lambda x: x
    native.WHITE = (255, 255, 255, 255)
    images_by_ptr: list[SimpleNamespace] = []

    def _new_image(w: int, h: int) -> SimpleNamespace:
        img = SimpleNamespace(
            width=w, height=h, format=7, data=b"pixels", unloaded=False
        )
        images_by_ptr.append(img)
        return img

    native.LoadImage.side_effect = lambda _path: _new_image(128, 64)
    native.LoadImageFromMemory.side_effect = lambda _ext, _data, _size: _new_image(
        128, 64
    )
    native.GenImageColor.side_effect = lambda w, h, _c=(0, 0, 0, 0): _new_image(w, h)
    native.LoadImageFromTexture.side_effect = lambda raw: _new_image(
        raw.width, raw.height
    )
    native.IsImageValid.side_effect = lambda img: not getattr(img, "unloaded", False)

    def _unload_img(img) -> None:
        img.unloaded = True

    native.UnloadImage.side_effect = _unload_img
    native.IsTextureValid.side_effect = lambda raw: not getattr(raw, "unloaded", False)

    def _load_tex(img) -> SimpleNamespace:
        return SimpleNamespace(
            id=native.LoadTextureFromImage.call_count,
            width=img.width,
            height=img.height,
            format=7,
            unloaded=False,
        )

    native.LoadTextureFromImage.side_effect = _load_tex

    def _unload_tex(raw) -> None:
        raw.unloaded = True

    native.UnloadTexture.side_effect = _unload_tex
    monkeypatch.setattr(service_mod, "rl", native)
    monkeypatch.setattr(handler_mod, "rl", native)
    return Assets(tmp_path), native, tmp_path


def _write_spritesheet(
    tmp_path: Path, *, name: str = "fx", regions: dict | list | None = None
) -> Path:
    (tmp_path / f"{name}.png").touch()
    cfg = tmp_path / f"{name}.json"
    data = {
        "id": name,
        "image_path": f"{name}.png",
        "type": "spritesheet",
        "regions": (
            regions
            if regions is not None
            else {
                "f0": [0, 0, 16, 16],
                "f1": [16, 0, 16, 16],
                "f2": [32, 0, 16, 16],
                "f3": [48, 0, 16, 16],
            }
        ),
    }
    cfg.write_text(json.dumps(data), encoding="utf-8")
    return cfg


def test_particle_pool_is_service_unit_and_attaches_to_app() -> None:
    app = App()
    pool = ParticlePool(auto_update=True, seed=42)
    assert app.one("@ParticlePool") is pool
    assert app.one(ParticlePool) is pool
    assert pool.singleton_kind == "service"

    pool.emit(
        behavior="idle", position=(10.0, 20.0), velocity=(40.0, 0.0), lifetime=2.0
    )
    assert pool.count == 1
    app.on_fixed_update.emit(0.25)
    assert float(pool.pos_x[0]) == pytest.approx(20.0)
    assert float(pool.age[0]) == pytest.approx(0.25)

    pool.pause()
    app.on_fixed_update.emit(0.25)
    assert float(pool.pos_x[0]) == pytest.approx(20.0)
    pool.resume()
    app.on_fixed_update.emit(0.25)
    assert float(pool.pos_x[0]) == pytest.approx(30.0)

    pool.destroy()
    assert pool.count == 0
    assert app.one_or_none("@ParticlePool") is None


def test_particle_pool_requires_explicit_services_via_query_one() -> None:
    pool = ParticlePool()

    with pytest.raises(NoResultFound):
        pool.submit(pass_name="world")

    @register_particle("needs_asset")
    class NeedsAssetView(ParticleView):
        def init(self) -> None:
            self.set_asset("missing")

    with pytest.raises(NoResultFound):
        pool.emit("needs_asset")

    @register_particle("needs_sheet")
    class NeedsSheetView(ParticleView):
        def init(self) -> None:
            self.set_spritesheet("fx")

    with pytest.raises(NoResultFound):
        pool.emit("needs_sheet")

    @register_particle("needs_grid")
    class NeedsGridView(ParticleView):
        def init(self) -> None:
            self.set_spritesheet_grid("fx", 2, 2, (8.0, 8.0))

    with pytest.raises(NoResultFound):
        pool.emit("needs_grid")

    @register_particle("needs_clip")
    class NeedsClipView(ParticleView):
        def init(self) -> None:
            self.set_animation_clip("pop")

    with pytest.raises(NoResultFound):
        pool.emit("needs_clip")

    tex_direct = make_texture(3, 8, 8, texture_id="direct")

    @register_particle("needs_mixed_frame_asset")
    class NeedsMixedFrameAssetView(ParticleView):
        def init(self) -> None:
            self.set_frames(cast(Any, [tex_direct, "missing_id"]))

    with pytest.raises(NoResultFound):
        pool.emit("needs_mixed_frame_asset")

    # Animations registered without Assets works when frames carry direct Texture2D,
    # and raises NoResultFound for asset_id frames when @Assets is absent.
    anims = Animations()
    anims.add_clip(
        AnimationClip(
            name="asset_clip",
            frames=[AnimationFrame(asset_id="f0", duration=0.2)],
        )
    )

    @register_particle("needs_clip_asset")
    class NeedsClipAssetView(ParticleView):
        def init(self) -> None:
            self.set_animation_clip("asset_clip")

    with pytest.raises(NoResultFound):
        pool.emit("needs_clip_asset")

    anims.add_clip(
        AnimationClip(
            name="direct_clip",
            frames=[AnimationFrame(texture=cast(Any, tex_direct), duration=0.2)],
        )
    )

    @register_particle("direct_clip_view")
    class DirectClipView(ParticleView):
        def init(self) -> None:
            self.set_animation_clip("direct_clip")

    pool.emit("direct_clip_view")
    assert pool.count == 1


def test_particle_pool_invalid_constructor_args() -> None:
    with pytest.raises(ValueError, match="max_alive"):
        ParticlePool(max_alive=0)
    with pytest.raises(ValueError, match="initial_capacity"):
        ParticlePool(initial_capacity=0)
    with pytest.raises(TypeError, match="physics_source"):
        ParticlePool(physics_source=12345)


def test_emit_and_emit_burst_grow_and_reject_at_max_alive() -> None:
    pool = ParticlePool(initial_capacity=2, max_alive=5, seed=1)
    assert pool.emit("idle", (1.0, 2.0), (0.0, 0.0)) is True
    assert pool.count == 1

    spawned = pool.emit_burst(3, "idle", (10.0, 20.0), speed_range=(10.0, 20.0))
    assert spawned == 3
    assert pool.count == 4
    assert pool.capacity == 4

    spawned2 = pool.emit_burst(4, "idle", (5.0, 5.0))
    assert spawned2 == 1
    assert pool.count == 5
    assert pool.capacity == 5
    assert pool.spawn_rejected == 3

    assert pool.emit("idle", (0.0, 0.0)) is False
    assert pool.spawn_rejected == 4


def test_single_pool_holds_multiple_effects_and_behaviors_simultaneously() -> None:
    @register_particle("test_b1")
    class _TestB1(ParticleView):
        pass

    @register_particle("test_b2")
    class _TestB2(ParticleView):
        pass

    @particle_effect("test_explosion")
    def _test_explosion(
        target_pool: ParticlePool,
        pos: tuple[float, float],
        *,
        scale: float = 1.0,
    ) -> None:
        target_pool.emit_burst(int(1200 * scale), "idle", pos)
        target_pool.emit_burst(int(300 * scale), "test_b1", pos)
        target_pool.emit_burst(int(150 * scale), "test_b2", pos)

    pool = ParticlePool(seed=9)
    pool.play_effect("test_explosion", (100.0, 200.0), params={"scale": 0.1})
    expected_count = int(1200 * 0.1) + int(300 * 0.1) + int(150 * 0.1)
    assert pool.count == expected_count
    assert len(set(np.unique(pool.behavior_id[: pool.count]).tolist())) == 3

    pool.update(0.2)
    assert pool.count > 0
    assert pool.count <= expected_count

    pool.clear()
    assert pool.count == 0


def test_registry_validation_and_unknown_behavior_or_effect_raise() -> None:
    with pytest.raises(ValueError):
        register_particle(" ")
    with pytest.raises(TypeError):
        register_particle("bad")(object)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        particle_effect("")
    with pytest.raises(TypeError):
        particle_effect("not_callable")(123)  # type: ignore[arg-type]

    pool = ParticlePool()
    with pytest.raises(KeyError, match="Unknown particle behavior"):
        pool.emit("nonexistent_behavior")
    with pytest.raises(KeyError, match="Unknown particle effect"):
        pool.play_effect("nonexistent_effect", (0.0, 0.0))


def test_local_registration_and_behavior_re_registration_override() -> None:
    class ViewA(ParticleView):
        def init(self) -> None:
            self.size = 4.0

    class ViewB(ParticleView):
        def init(self) -> None:
            self.size = 9.0

    pool = ParticlePool()
    assert not pool.has_behavior("custom_fx")
    pool.register_behavior("custom_fx", ViewA)
    assert pool.has_behavior("custom_fx")
    pool.emit("custom_fx")
    assert float(pool.size[0]) == pytest.approx(4.0)

    # Override updates the cached flyweight view instead of keeping ViewA
    pool.register_behavior("custom_fx", ViewB)
    pool.emit("custom_fx")
    assert float(pool.size[1]) == pytest.approx(9.0)

    called = []
    pool.register_effect("ring", lambda p, pos: called.append((p, pos)))
    assert pool.has_effect("ring")
    pool.play_effect("ring", (7.0, 8.0))
    assert called == [(pool, (7.0, 8.0))]


def test_reentrant_spawn_inside_init_and_behave_survives_compaction_and_grow() -> None:
    @register_particle("child_dot")
    class ChildDot(ParticleView):
        def init(self) -> None:
            self.size = 2.0
            self.lifetime = 5.0

    @register_particle("parent_spawner")
    class ParentSpawner(ParticleView):
        def init(self) -> None:
            self.lifetime = 0.05
            # Re-entrant emit of same or another behavior even when capacity grows
            self._pool.emit("child_dot", (50.0, 60.0))

        def behave(self, dt: float) -> None:
            _ = dt
            self._pool.emit("child_dot", (70.0, 80.0))

    pool = ParticlePool(initial_capacity=1, max_alive=16)
    pool.emit("parent_spawner", (10.0, 20.0))
    # parent + 1 child from init
    assert pool.count == 2
    assert float(pool.pos_x[0]) == pytest.approx(10.0)
    assert float(pool.pos_x[1]) == pytest.approx(50.0)

    # On update(0.1): parent dies (age 0.1 >= 0.05), init child survives,
    # and behave() spawns a second child which MUST survive compaction!
    pool.update(0.1)
    assert pool.count == 2
    xs = sorted(float(pool.pos_x[i]) for i in range(pool.count))
    assert xs == pytest.approx([50.0, 70.0])


def test_failed_emit_rolls_back_count_and_clears_texture_refs() -> None:
    tex = make_texture(3)

    @register_particle("broken_init")
    class BrokenInit(ParticleView):
        def init(self) -> None:
            self.texture = tex
            raise RuntimeError("boom")

    pool = ParticlePool()
    with pytest.raises(RuntimeError, match="boom"):
        pool.emit("broken_init")
    assert pool.count == 0
    assert pool.textures[0] is None

    with pytest.raises(AttributeError):
        pool.emit("idle", invalid_override=123)
    assert pool.count == 0


def test_physics_euler_friction_caps_and_tile_collisions() -> None:
    @register_particle("bouncer")
    class Bouncer(ParticleView):
        def init(self) -> None:
            self.acc_y = 100.0
            self.norm_x = 10.0
            self.vel_cap_x = 25.0
            self.bounce = 0.5
            self.lifetime = 5.0

    # Solid wall at x in [10, 20], y in [0, 100] and floor at x in [0, 100], y in [50, 60]
    def collider(x: float, y: float) -> tuple[float, float, float, float] | None:
        if 10.0 <= x <= 20.0 and 0.0 <= y <= 100.0:
            return (10.0, 0.0, 20.0, 100.0)
        if 0.0 <= x <= 100.0 and 50.0 <= y <= 60.0:
            return (0.0, 50.0, 100.0, 60.0)
        return None

    pool = ParticlePool(physics_source=collider)
    pool.emit("bouncer", (9.5, 20.0), (20.0, 10.0))
    pool.update(0.1)

    # Semi-implicit Euler: norm_x reduces vel_x (20 -> 19), dx=1.9 -> 11.4 (hits left
    # face x=10.0), snaps to 10.0 - 1e-3, vel_x bounces to -19.0 * 0.5 = -9.5.
    # vel_y updates first (10 + 100*0.1 = 20), so dy = 2.0 -> y = 22.0 and no wall stick!
    assert float(pool.pos_x[0]) == pytest.approx(10.0 - 1e-3, abs=1e-4)
    assert float(pool.pos_y[0]) == pytest.approx(22.0)
    assert float(pool.vel_x[0]) == pytest.approx(-9.5)
    assert float(pool.vel_y[0]) == pytest.approx(20.0)


def test_tilemap_collider_with_tilemap_node_like_and_inelastic_stop() -> None:
    fake_tilemap = SimpleNamespace(
        tile_changed=SimpleNamespace(connect=lambda _cb: None),
        tile_size=16,
        chunk_size=0,
        config=SimpleNamespace(
            tilesets={
                "1": {"gid": 1, "physics": {"is_one_way": False}},
                "2": {"gid": 2, "physics": {"is_one_way": True}},
            }
        ),
        get_gid_at=lambda x, y, _layer="1": (
            1 if (16.0 <= x < 32.0 and 16.0 <= y < 32.0) else 2
        ),
    )
    collider = TileMapCollider(
        fake_tilemap,  # pyrefly: ignore [bad-argument-type]
        layer_id="1",
        require_physics=True,
    )
    assert collider.query_solid_rect(20.0, 20.0) == (16.0, 16.0, 32.0, 32.0)
    assert collider.query_solid_rect(4.0, 4.0) is None

    pool = ParticlePool(physics_source=collider)
    assert isinstance(pool.physics_source, TileMapCollider)
    pool.emit(
        "idle",
        (15.5, 20.0),
        (20.0, 0.0),
        bounce=0.0,
        collides=True,
        lifetime=2.0,
    )
    pool.update(0.1)
    assert float(pool.pos_x[0]) == pytest.approx(16.0 - 1e-3, abs=1e-4)
    assert float(pool.vel_x[0]) == pytest.approx(0.0)


def test_tilemap_collider_with_real_tilemap_node_and_require_physics() -> None:
    from plyunit.services.tilemap._node import TileMapNode
    from plyunit.services.tilemap.schemas import parse_map_config

    tilemap = TileMapNode(
        "Arena",
        pass_name="world",
        margin_chunks=1,
        max_loaded_chunks=64,
    )
    tilemap.tile_size = 32
    tilemap.chunk_size = 4
    tilemap.config = parse_map_config({
        "settings": {
            "tile_size": [32, 32],
            "chunk_size": 4,
            "encoding": "array",
            "background_color": [0, 0, 0, 0],
        },
        "tilesets": {
            "1": {
                "gid": 1,
                "asset_id": "wall",
                "physics": {"is_one_way": False},
            },
            "2": {
                "gid": 2,
                "asset_id": "bridge",
                "physics": {"is_one_way": True},
            },
        },
        "chunks": {
            "0,0": {
                "chunk_x": 0,
                "chunk_y": 0,
                "layers": {
                    "1": [
                        0,
                        0,
                        0,
                        0,
                        0,
                        2,
                        0,
                        0,
                        0,
                        1,
                        0,
                        0,
                        0,
                        0,
                        0,
                        0,
                    ]
                },
            }
        },
    })

    collider = TileMapCollider(tilemap, layer_id="1", require_physics=True)
    # Cell (1, 1) has GID 2 (one-way) -> skipped; cell (1, 2) has GID 1 (solid)
    assert collider.query_solid_rect(10.0, 10.0) is None
    assert collider.query_solid_rect(48.0, 48.0) is None
    assert collider.query_solid_rect(48.0, 80.0) == (32.0, 64.0, 64.0, 96.0)

    pool = ParticlePool(physics_source=collider)
    pool.emit("idle", (48.0, 62.0), (0.0, 40.0), bounce=0.5, lifetime=2.0)
    pool.emit("idle", (48.0, 30.0), (0.0, 40.0), bounce=0.5, lifetime=2.0)
    pool.update(0.1)

    # Particle 0 hits solid tile top y=64 -> bounces; particle 1 passes through one-way y=34
    assert float(pool.pos_y[0]) == pytest.approx(64.0 - 1e-3, abs=1e-4)
    assert float(pool.vel_y[0]) == pytest.approx(-20.0)
    assert float(pool.pos_y[1]) == pytest.approx(34.0)
    assert float(pool.vel_y[1]) == pytest.approx(40.0)


def test_tilemap_collider_with_real_tilemap_node_and_require_physics() -> None:
    from plyunit.services.tilemap._node import TileMapNode
    from plyunit.services.tilemap.schemas import parse_map_config

    tilemap = TileMapNode(
        "Arena",
        pass_name="world",
        margin_chunks=1,
        max_loaded_chunks=64,
    )
    tilemap.tile_size = 32
    tilemap.chunk_size = 4
    tilemap.config = parse_map_config({
        "settings": {
            "tile_size": [32, 32],
            "chunk_size": 4,
            "encoding": "array",
            "background_color": [0, 0, 0, 0],
        },
        "tilesets": {
            "1": {
                "gid": 1,
                "asset_id": "wall",
                "physics": {"is_one_way": False},
            },
            "2": {
                "gid": 2,
                "asset_id": "bridge",
                "physics": {"is_one_way": True},
            },
        },
        "chunks": {
            "0,0": {
                "chunk_x": 0,
                "chunk_y": 0,
                "layers": {
                    "1": [
                        0,
                        0,
                        0,
                        0,
                        0,
                        2,
                        0,
                        0,
                        0,
                        1,
                        0,
                        0,
                        0,
                        0,
                        0,
                        0,
                    ]
                },
            }
        },
    })

    collider = TileMapCollider(tilemap, layer_id="1", require_physics=True)
    # Cell (1, 1) has GID 2 (one-way) -> skipped; cell (1, 2) has GID 1 (solid)
    assert collider.query_solid_rect(10.0, 10.0) is None
    assert collider.query_solid_rect(48.0, 48.0) is None
    assert collider.query_solid_rect(48.0, 80.0) == (32.0, 64.0, 64.0, 96.0)

    pool = ParticlePool(physics_source=collider)
    pool.emit("idle", (48.0, 62.0), (0.0, 40.0), bounce=0.5, lifetime=2.0)
    pool.emit("idle", (48.0, 30.0), (0.0, 40.0), bounce=0.5, lifetime=2.0)
    pool.update(0.1)

    # Particle 0 hits solid tile top y=64 -> bounces; particle 1 passes through one-way y=34
    assert float(pool.pos_y[0]) == pytest.approx(64.0 - 1e-3, abs=1e-4)
    assert float(pool.vel_y[0]) == pytest.approx(-20.0)
    assert float(pool.pos_y[1]) == pytest.approx(34.0)
    assert float(pool.vel_y[1]) == pytest.approx(40.0)


def test_assets_spritesheet_regions_and_frames_queries(
    assets_env: tuple[Assets, MagicMock, Path],
) -> None:
    assets, _, tmp_path = assets_env
    cfg = _write_spritesheet(tmp_path, name="boom")
    assets.load_spritesheet(str(cfg))

    assert assets.get_spritesheet_regions("boom") == ("f0", "f1", "f2", "f3")
    frames = assets.get_spritesheet_frames("boom")
    assert len(frames) == 4
    assert [f.texture_id for f in frames] == ["f0", "f1", "f2", "f3"]

    sub_frames = assets.get_spritesheet_frames("boom", ("f3", "f1"))
    assert [f.texture_id for f in sub_frames] == ["f3", "f1"]

    with pytest.raises(KeyError):
        assets.get_spritesheet_regions("missing")
    assets.create_solid_color("other", 8, 8, (255, 255, 255, 255))
    with pytest.raises(ValueError, match="does not belong"):
        assets.get_spritesheet_frames("boom", ("other",))
    with pytest.raises(KeyError):
        assets.get_spritesheet_frames("boom", ("nope",))


def test_spritesheet_animation_from_assets_lifetime_and_fps_and_atlas_remap(
    assets_env: tuple[Assets, MagicMock, Path],
) -> None:
    assets, _, tmp_path = assets_env
    cfg = _write_spritesheet(tmp_path, name="smoke_sheet")
    assets.load_spritesheet(str(cfg))
    assets.create_solid_color("pad", 32, 32, (255, 255, 255, 255))

    @register_particle("sheet_lifetime")
    class SheetLifetimeView(ParticleView):
        def init(self) -> None:
            self.lifetime = 1.0
            self.set_spritesheet("smoke_sheet")

    @register_particle("sheet_fps_loop")
    class SheetFpsLoopView(ParticleView):
        def init(self) -> None:
            self.lifetime = 5.0
            self.set_spritesheet("smoke_sheet", fps=4.0, loop=True)

    pool = ParticlePool()
    pool.emit("sheet_lifetime", (10.0, 10.0))
    pool.emit("sheet_fps_loop", (20.0, 20.0))

    # Frame 0 must already be populated before the first update()
    assert tuple(pool.source_rect[0].tolist()) == pytest.approx((0.0, 0.0, 16.0, 16.0))
    assert tuple(pool.source_rect[1].tolist()) == pytest.approx((0.0, 0.0, 16.0, 16.0))

    # Advance 0.5s: particle 0 is at 50% life -> frame 2 (x=32), particle 1 is at 2.0 frames -> frame 2
    pool.update(0.5)
    assert tuple(pool.source_rect[0].tolist()) == pytest.approx((32.0, 0.0, 16.0, 16.0))
    assert tuple(pool.source_rect[1].tolist()) == pytest.approx((32.0, 0.0, 16.0, 16.0))

    # Advance another 0.75s: particle 0 dies (age 1.25 >= 1.0);
    # particle 1 reaches 1.25 * 4 = 5.0 -> 5 % 4 = frame 1 (x=16)
    pool.update(0.75)
    assert pool.count == 1
    assert tuple(pool.source_rect[0].tolist()) == pytest.approx((16.0, 0.0, 16.0, 16.0))

    # Now pack into a texture atlas; both cached clips and live particles must remap!
    pages = assets.build_texture_atlas(atlas_id="atlas", max_size=512, padding=2)
    assert pages == ["atlas"]
    expected_f1 = assets["f1"].source_rect
    assert (
        pool.textures[0] is assets["f1"]
        or pool.textures[0].raw_texture is assets["atlas"].raw_texture
    )
    assert tuple(pool.source_rect[0].tolist()) == pytest.approx(expected_f1)

    # New spawns after atlas packing also receive atlas rects
    pool.emit("sheet_lifetime", (30.0, 30.0))
    assert tuple(pool.source_rect[1].tolist()) == pytest.approx(
        assets["f0"].source_rect
    )


def test_set_frames_grid_and_animation_clip_and_static_reset(
    assets_env: tuple[Assets, MagicMock, Path],
) -> None:
    assets, _, tmp_path = assets_env
    cfg = _write_spritesheet(tmp_path, name="fx_sheet")
    assets.load_spritesheet(str(cfg))

    anims = Animations()
    anims.add_clip(
        AnimationClip(
            name="pop",
            frames=[
                AnimationFrame(asset_id="f0", duration=0.25),
                AnimationFrame(asset_id="f2", duration=0.25),
            ],
            loop=False,
        )
    )

    tex_a = make_texture(11, 16, 16, texture_id="a")
    tex_b = make_texture(12, 16, 16, texture_id="b")

    @register_particle("multi_tex_frames")
    class MultiTexFramesView(ParticleView):
        def init(self) -> None:
            self.lifetime = 1.0
            self.set_frames(cast(Any, [tex_a, tex_b]))

    @register_particle("grid_anim")
    class GridAnimView(ParticleView):
        def init(self) -> None:
            self.lifetime = 1.0
            self.set_spritesheet_grid(
                "fx_sheet", frame_count=4, sheet_cols=2, frame_size=(16.0, 16.0)
            )

    @register_particle("clip_anim")
    class ClipAnimView(ParticleView):
        def init(self) -> None:
            self.lifetime = 2.0
            self.set_animation_clip("pop")

    pool = ParticlePool()
    pool.emit("multi_tex_frames")
    pool.emit("grid_anim")
    pool.emit("clip_anim")

    assert pool.textures[0] is tex_a
    assert tuple(pool.source_rect[1].tolist()) == pytest.approx((0.0, 0.0, 16.0, 16.0))
    assert tuple(pool.source_rect[2].tolist()) == pytest.approx((0.0, 0.0, 16.0, 16.0))

    # Advance 0.6s -> multi_tex switches to tex_b, grid advances to row 1 col 0 (0, 16),
    # non-looping clip clamps on final frame f2 (32, 0)
    pool.update(0.6)
    assert pool.textures[0] is tex_b
    assert tuple(pool.source_rect[1].tolist()) == pytest.approx((0.0, 16.0, 16.0, 16.0))
    assert tuple(pool.source_rect[2].tolist()) == pytest.approx((32.0, 0.0, 16.0, 16.0))

    # Assigning a static texture clears anim_id so updates no longer overwrite source_rect
    pool.emit("idle", (0.0, 0.0), texture=tex_a, source_rect=(1.0, 2.0, 3.0, 4.0))
    assert int(pool.anim_id[3]) == 0
    pool.update(0.1)
    assert tuple(pool.source_rect[3].tolist()) == pytest.approx((1.0, 2.0, 3.0, 4.0))

    # Packing fx_sheet into an atlas remaps grid_str and anim_clip animations too
    # (age is now 0.6 + 0.1 + 0.1 = 0.8 -> frame 3 at col=1, row=1)
    assets.create_solid_color("extra", 16, 16, (255, 0, 0, 255))
    assets.build_texture_atlas(atlas_id="atlas", max_size=512, padding=2)
    pool.update(0.1)
    assert tuple(pool.source_rect[1].tolist()) == pytest.approx((
        assets["fx_sheet"].source_rect[0] + 16.0,
        assets["fx_sheet"].source_rect[1] + 16.0,
        16.0,
        16.0,
    ))
    assert tuple(pool.source_rect[2].tolist()) == pytest.approx(
        assets["f2"].source_rect
    )


def test_submit_ubr_batches_circles_and_sprites_with_origins() -> None:
    fb = FrameBuffer(capacity=16)
    renderer = Renderer(canvas=Canvas2D(), ubr=cast(Any, _StubUbr()), frame_buffer=fb)
    renderer.reset_frame()

    pool = ParticlePool(center_sprites=True)
    tex_a = make_texture(1, 16, 16, texture_id="a")
    tex_b = make_texture(2, 8, 8, texture_id="b")
    tex_a_region = tex_a.derive(
        texture_id="a_r", parent_id="a", source_rect=(0.0, 0.0, 8.0, 8.0)
    )

    pool.emit("idle", (1.0, 2.0), size=3.0, tint=(10, 20, 30, 40))
    pool.emit("idle", (10.0, 20.0), size=2.0, rotation=45.0, texture=tex_a_region)
    pool.emit("idle", (30.0, 40.0), size=1.0, texture=tex_b)
    pool.emit("idle", (50.0, 60.0), size=1.5, texture=tex_a)
    # Invisible particles (alpha == 0 or size <= 0) must be skipped
    pool.emit("idle", (99.0, 99.0), size=0.0, texture=tex_a)
    pool.emit("idle", (99.0, 99.0), size=4.0, alpha=0)

    pool.submit(pass_name="world", layer=1, z=5.0, scissor=(0.0, 0.0, 100.0, 100.0))

    assert fb.count == 4
    expected_state = renderer.intern_state(scissor=(0.0, 0.0, 100.0, 100.0))
    assert np.all(fb.state_id[:4] == expected_state)
    assert np.all(fb.layer[:4] == 1)
    assert np.allclose(fb.sort_key[:4], 5.0)

    # Slot 0: circle -> 6x6 centered at (3, 3)
    assert tuple(fb.pos_xy[0]) == pytest.approx((1.0, 2.0))
    assert tuple(fb.size_wh[0]) == pytest.approx((6.0, 6.0))
    assert tuple(fb.origin_xy[0]) == pytest.approx((3.0, 3.0))
    assert tuple(fb.rgba[0]) == (10, 20, 30, 40)
    assert int(fb.tex_id[0]) == 999

    # Slots 1..3: textured sprites in pool order with scaled centered origins
    assert np.allclose(fb.pos_xy[1:4], [[10.0, 20.0], [30.0, 40.0], [50.0, 60.0]])
    assert np.allclose(fb.origin_xy[1:4], [[8.0, 8.0], [4.0, 4.0], [12.0, 12.0]])
    assert [int(x) for x in fb.tex_id[1:4]] == [1, 2, 1]
    assert float(fb.rotation_deg[1]) == pytest.approx(45.0)


def test_submit_noop_non_centered_and_requires_renderer_service() -> None:
    pool_unregistered = ParticlePool(center_sprites=False)
    # Without a registered @Renderer, submit raises NoResultFound automatically via .one()
    with pytest.raises(NoResultFound):
        pool_unregistered.submit(pass_name="world")
    pool_unregistered.emit("idle", (1.0, 1.0))
    with pytest.raises(NoResultFound):
        pool_unregistered.submit(pass_name="world")

    fb = FrameBuffer(capacity=8)
    renderer = Renderer(canvas=Canvas2D(), ubr=cast(Any, _StubUbr()), frame_buffer=fb)
    renderer.reset_frame()
    pool_unregistered.clear()
    # Empty pool submit with registered @Renderer is a no-op
    pool_unregistered.submit(pass_name="world")
    assert fb.count == 0

    tex = make_texture(5, 10, 10)
    pool_unregistered.emit(
        "idle", (3.0, 4.0), texture=cast(Any, tex), source_rect=(1.0, 1.0, 4.0, 6.0)
    )
    pool_unregistered.submit(pass_name="world", layer=77)
    assert fb.count == 1
    assert tuple(fb.pos_xy[0]) == pytest.approx((3.0, 4.0))
    assert tuple(fb.origin_xy[0]) == pytest.approx((0.0, 0.0))
    assert tuple(fb.uv_rect[0]) == pytest.approx((0.1, 0.1, 0.5, 0.7))
    assert int(fb.layer[0]) == 77


def test_particle_emitter_component_targets_singleton_pool() -> None:
    @particle_effect("test_emitter_burst")
    def _test_emitter_burst(
        target_pool: ParticlePool,
        pos: tuple[float, float],
        *,
        count: int = 5,
    ) -> None:
        target_pool.emit_burst(count, "idle", pos)

    pool = ParticlePool(seed=123)
    node = NodeUnit("VFXNode")
    node.transform.world.position = (100.0, 200.0)

    emitter = ParticleEmitter(
        behavior="idle",
        offset=(15.0, -10.0),
        rate=20.0,
        playing=False,
    )
    node.add_component(emitter)

    assert emitter.world_origin() == (115.0, 190.0)
    emitter.emit(velocity=(5.0, 0.0))
    assert pool.count == 1
    assert float(pool.pos_x[0]) == pytest.approx(115.0)
    assert float(pool.pos_y[0]) == pytest.approx(190.0)

    # Not playing -> update does not emit
    emitter.update(0.5)
    assert pool.count == 1

    emitter.start()
    emitter.update(0.25)  # 0.25 * 20 = 5 particles
    assert pool.count == 6

    emitter.stop()
    emitter.play_effect("test_emitter_burst", params={"count": 5})
    assert pool.count > 6


def test_particle_view_asset_helpers_and_sequence_textures(
    assets_env: tuple[Assets, MagicMock, Path],
) -> None:
    assets, _, tmp_path = assets_env
    cfg = _write_spritesheet(tmp_path, name="seq_fx")
    assets.load_spritesheet(str(cfg))

    @register_particle("by_asset")
    class ByAssetView(ParticleView):
        def init(self) -> None:
            self.asset_id = "f1"
            self.size = float(self.rand_int(2, 3))

    pool = ParticlePool()
    pool.emit("by_asset")
    assert pool.textures[0] is assets["f1"]
    assert float(pool.size[0]) == pytest.approx(2.0)

    tex_a = make_texture(1, 8, 8, texture_id="a")
    tex_b = make_texture(2, 8, 8, texture_id="b")
    pool.emit_burst(2, "idle", texture=[tex_a, tex_b])
    assert pool.textures[1] is tex_a
    assert pool.textures[2] is tex_b
    assert isinstance(
        pool._get_or_create_frames_clip(("f0", "f2"))[1], SpriteSheetAnimation
    )
