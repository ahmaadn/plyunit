"""Compose core raylib services and optional physics/ImGui adapters."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, cast

from typing_extensions import Sentinel

if TYPE_CHECKING:
    from plyunit.backends.physics import Physics
    from plyunit.core.app import App, AppConfig, PhysicsConfig
    from plyunit.core.schema_config import AudioConfig, ImGuiConfig
    from plyunit.services.animations import Animations
    from plyunit.services.assets import Assets
    from plyunit.services.audio import Audio
    from plyunit.services.imgui import ImGui
    from plyunit.services.scene_manager import SceneManager


type Service[T: App, S] = Callable[[T], S]

DEFAULT = Sentinel("DEFAULT")


def _physics[T: App](app: T, cfg: PhysicsConfig) -> Physics:
    """Build and inject the configured physics adapter."""
    from plyunit.backends.physics import Physics

    return Physics(
        gravity=cfg.gravity,
        spatial_hash_dim=cfg.spatial_hash_dim,
        spatial_hash_count=cfg.spatial_hash_count,
        sleep_time_threshold=cfg.sleep_time_threshold,
        idle_speed_threshold=cfg.idle_speed_threshold,
        iterations=cfg.iterations,
        damping=cfg.damping,
        enable_spatial_hash=cfg.enable_spatial_hash,
        world_bounds=cfg.world_bounds,
    )


def _imgui[T: App](app: T, cfg: ImGuiConfig) -> ImGui:
    """Build the optional ImGui service from application configuration."""
    from plyunit.services.imgui import ImGui

    return ImGui(dark_style=cfg.dark_style, no_ini=cfg.no_ini)


def _audio(app: App, cfg: AudioConfig) -> Audio:
    """Build the optional Audio service from application configuration."""
    from plyunit.services.audio import Audio

    return Audio.from_config(cfg)


def _service[T: App, S](
    app: T,
    spec: Service[T, S] | DEFAULT | None,
    default_factory: Callable[[], S],
) -> S:
    """Resolve a factory for ready service fields, with None as a disabled sentinel."""
    if spec is DEFAULT:
        return default_factory()
    if spec is None:
        return cast(S, None)
    return spec(app)


def init[T: App](
    app: T,
    config: AppConfig | str | None = None,
    *,
    asset: Service[T, Assets] | DEFAULT | None = DEFAULT,
    animations: Service[T, Animations] | DEFAULT | None = DEFAULT,
    scene_manager: Service[T, SceneManager] | DEFAULT | None = DEFAULT,
) -> T:
    """Wire an application to raylib services and initialize its window.

    Optional physics (switchable via ``plyunit.backends.physics``), audio, and
    ImGui services are retained by the application service registry when enabled.

    Args:
        app: Application to initialize.
        config: Application configuration, a JSON config path, or ``None`` for
            defaults.
        asset: ``DEFAULT`` for the default ``Assets`` service, ``None`` to disable,
            or a factory receiving the application.
        animations: Service override with the same semantics as ``asset``.
        scene_manager: Service override with the same semantics as ``asset``.

    Returns:
        The initialized application.
    """
    from plyunit.core.app import AppConfig
    from plyunit.rendering.canvas import Canvas2D
    from plyunit.rendering.renderer import Renderer
    from plyunit.rendering.ubr import UnifiedBufferBatch
    from plyunit.services.animations import Animations
    from plyunit.services.assets import Assets
    from plyunit.services.scene_manager import SceneManager
    from plyunit.services.window import Window

    cfg = (
        AppConfig.from_file(config)
        if isinstance(config, str)
        else config or AppConfig()
    )
    cfg.validate()
    app.window = Window()
    app.canvas = Canvas2D()
    app.renderer = Renderer(
        canvas=app.canvas,
        ubr=UnifiedBufferBatch(),
        max_sprites=cfg.max_sprites,
    )
    app.scene_manager = _service(app, scene_manager, SceneManager)
    app.assets = _service(app, asset, lambda: Assets(asset_base_path=cfg.assets_path))
    animation_path = cfg.animation_path or cfg.assets_path
    app.animations = _service(
        app, animations, lambda: Animations(asset_base_path=animation_path)
    )
    app.init(cfg)
    if cfg.physics.enabled:
        _physics(app, cfg.physics)
    if cfg.imgui.enabled:
        _imgui(app, cfg.imgui)
    if cfg.audio.enabled:
        _audio(app, cfg.audio)
    if cfg.log_file_path is not None:
        app.setup_logging(cfg.log_level, str(cfg.log_file_path))
    return app


def create_app(config: AppConfig | str | None = None) -> App:
    """Create and initialize a default application.

    Args:
        config: Application configuration, a config path, or ``None`` for defaults.

    Returns:
        The initialized application.
    """
    from plyunit.core.app import App

    return init(App(), config)


__all__ = ["DEFAULT", "Service", "create_app", "init"]
