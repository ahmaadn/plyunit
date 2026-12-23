"""Tests for composition root wiring core services and optional backends."""

from __future__ import annotations

import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import pytest

import plyunit._bootstrap as bootstrap
from plyunit.core.app import App
from plyunit.core.schema_config import (
    AppConfig,
    AudioConfig,
    GraphicsConfig,
    ImGuiConfig,
    PhysicsConfig,
)


@pytest.fixture
def bindings(monkeypatch: pytest.MonkeyPatch):
    window, canvas = Mock(), object()
    batch = SimpleNamespace(
        capacity=16384,
        init=lambda *args, **kwargs: None,
        shutdown=lambda: None,
        submit_frame=lambda **kwargs: None,
    )
    window_factory = Mock(return_value=window)
    canvas_factory = Mock(return_value=canvas)
    batch_factory = Mock(return_value=batch)
    assets_factory = Mock(return_value=SimpleNamespace())
    audio_cls = Mock()

    monkeypatch.setattr("plyunit.services.window.Window", window_factory)
    monkeypatch.setattr("plyunit.rendering.canvas.Canvas2D", canvas_factory)
    monkeypatch.setattr("plyunit.rendering.ubr.UnifiedBufferBatch", batch_factory)
    monkeypatch.setattr("plyunit.services.assets.Assets", assets_factory)
    monkeypatch.setattr("plyunit.services.audio.Audio", audio_cls)
    return {
        "Window": window_factory,
        "Canvas2D": canvas_factory,
        "UnifiedBufferBatch": batch_factory,
        "Assets": assets_factory,
        "Audio": audio_cls,
    }


class ConfigOnlyApp(App):
    def init(self, config):
        self.config = config


def _make_config(
    *,
    title: str = "test",
    window_width: int = 800,
    window_height: int = 600,
    physics: PhysicsConfig | None = None,
    imgui: ImGuiConfig | None = None,
    audio: AudioConfig | None = None,
) -> AppConfig:
    return AppConfig(
        title=title,
        window_width=window_width,
        window_height=window_height,
        assets_path="assets",
        target_fps=60,
        fixed_update_hz=60,
        max_frame_delta_time=0.25,
        max_substeps_per_frame=4,
        log_level="INFO",
        graphics=GraphicsConfig(
            display_mode="windowed",
            scale_mode="letterbox",
            vsync=False,
            resizable=False,
            letterbox_color=(0, 0, 0, 255),
            map_mouse=False,
        ),
        physics=physics,
        imgui=imgui,
        audio=audio,
    )


def test_init_default(bindings, monkeypatch: pytest.MonkeyPatch) -> None:
    renderer, scene, animations = object(), object(), object()
    renderer_factory = Mock(return_value=renderer)
    monkeypatch.setattr("plyunit.rendering.renderer.Renderer", renderer_factory)
    monkeypatch.setattr("plyunit.services.scene_manager.SceneManager", lambda: scene)
    monkeypatch.setattr(
        "plyunit.services.animations.Animations", lambda **kwargs: animations
    )
    app = ConfigOnlyApp()
    config = _make_config(title="test", window_width=100, window_height=80)

    assert bootstrap.init(app, config) is app
    assert app.window is bindings["Window"].return_value
    assert app.canvas is bindings["Canvas2D"].return_value
    assert app.renderer is renderer
    assert app.assets is bindings["Assets"].return_value
    assert app.animations is animations
    assert app.scene_manager is scene
    bindings["Assets"].assert_called_once_with(
        asset_base_path=Path(config.assets_path)
    )
    renderer_factory.assert_called_once_with(
        canvas=app.canvas,
        ubr=bindings["UnifiedBufferBatch"].return_value,
        max_sprites=config.max_sprites,
    )
    bindings["Audio"].from_config.assert_not_called()


def test_service_overrides_receive_app_and_none_disables(
    bindings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "plyunit.rendering.renderer.Renderer", lambda **kwargs: object()
    )
    custom_assets = object()
    factory = Mock(return_value=custom_assets)
    app = ConfigOnlyApp()
    bootstrap.init(app, _make_config(), asset=factory, animations=None, scene_manager=None)
    factory.assert_called_once_with(app)
    assert app.assets is custom_assets
    assert app.animations is None
    assert app.scene_manager is None
    bindings["Assets"].assert_not_called()


def test_bootstrap_optional_services_use_configured_factories(
    bindings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "plyunit.rendering.renderer.Renderer", lambda **kwargs: object()
    )
    fake_physics = ModuleType("plyunit.backends.physics")
    physics_factory = Mock(return_value=object())
    monkeypatch.setattr(fake_physics, "Physics", physics_factory, raising=False)
    monkeypatch.setitem(sys.modules, fake_physics.__name__, fake_physics)

    fake_imgui = ModuleType("plyunit.services.imgui")
    imgui_factory = Mock(return_value=object())
    monkeypatch.setattr(fake_imgui, "ImGui", imgui_factory, raising=False)
    monkeypatch.setitem(sys.modules, fake_imgui.__name__, fake_imgui)

    app = ConfigOnlyApp()
    config = _make_config(
        physics=PhysicsConfig(
            gravity=(0.0, 980.0),
            world_bounds=(-1000.0, -1000.0, 1000.0, 1000.0),
            spatial_hash_dim=64.0,
            spatial_hash_count=256,
            sleep_time_threshold=0.5,
            idle_speed_threshold=10.0,
            iterations=10,
            damping=1.0,
            enable_spatial_hash=True,
            enabled=True,
        ),
        imgui=ImGuiConfig(dark_style=True, no_ini=True, enabled=True),
        audio=AudioConfig(
            master_volume=1.0,
            sfx_volume=1.0,
            music_volume=1.0,
            assets_path="assets",
            max_voices=16,
            spatial_min_distance=50.0,
            spatial_max_distance=500.0,
            spatial_rolloff=1.0,
            enabled=True,
        ),
    )

    assert config.physics is not None
    assert config.imgui is not None
    bootstrap.init(app, config, scene_manager=None, animations=None)

    physics_factory.assert_called_once_with(
        gravity=config.physics.gravity,
        spatial_hash_dim=config.physics.spatial_hash_dim,
        spatial_hash_count=config.physics.spatial_hash_count,
        sleep_time_threshold=config.physics.sleep_time_threshold,
        idle_speed_threshold=config.physics.idle_speed_threshold,
        iterations=config.physics.iterations,
        damping=config.physics.damping,
        enable_spatial_hash=config.physics.enable_spatial_hash,
        world_bounds=config.physics.world_bounds,
    )
    imgui_factory.assert_called_once_with(
        dark_style=config.imgui.dark_style, no_ini=config.imgui.no_ini
    )
    bindings["Audio"].from_config.assert_called_once_with(config.audio)


def test_optional_gpu_services_attach_after_window_and_batch_init(
    bindings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ImGui attaches immediately, so the graphics context must already exist."""
    events: list[str] = []
    window = bindings["Window"].return_value
    window.init_window.side_effect = lambda *args, **kwargs: events.append("window")
    bindings["UnifiedBufferBatch"].return_value.init = lambda *args: events.append(
        "batch"
    )
    monkeypatch.setattr(bootstrap, "_imgui", lambda app, config: events.append("imgui"))
    app = App()
    bootstrap.init(
        app,
        _make_config(imgui=ImGuiConfig(dark_style=True, no_ini=True, enabled=True)),
        asset=None,
        scene_manager=None,
        animations=None,
    )
    assert events == ["window", "batch", "imgui"]
    app.shutdown()
