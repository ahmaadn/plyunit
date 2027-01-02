"""Compose core raylib services and optional physics/ImGui adapters."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, cast

from typing_extensions import Sentinel

if TYPE_CHECKING:
    from plyunit.core.app import App, AppConfig, PhysicsConfig
    from plyunit.core.schema_config import AudioConfig, ImGuiConfig
    from plyunit.services.animations import Animations
    from plyunit.services.assets import Assets
    from plyunit.services.audio import Audio
    from plyunit.services.imgui import ImGui
    from plyunit.services.physics import Physics
    from plyunit.services.scene_manager import SceneManager


__all__ = ("DEFAULT", "Service", "init")


type Service[T: App, S] = Callable[[T], S]

DEFAULT = Sentinel("DEFAULT")


def _physics[T: App](app: T, cfg: PhysicsConfig) -> Physics:
    """Build and inject the Rapier 2D physics service from configuration."""
    from plyunit.services.physics import Physics

    return Physics(
        gravity=cfg.gravity,
        length_unit=cfg.length_unit,
        sleep_time_threshold=cfg.sleep_time_threshold,
        idle_speed_threshold=cfg.idle_speed_threshold,
        iterations=cfg.iterations,
        damping=cfg.damping,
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
    config: AppConfig | str,
    *,
    asset: Service[T, Assets] | DEFAULT | None = DEFAULT,
    animations: Service[T, Animations] | DEFAULT | None = DEFAULT,
    scene_manager: Service[T, SceneManager] | DEFAULT | None = DEFAULT,
) -> T:
    """Wire an application to raylib services and initialize its window.

    Optional physics (``plyunit.services.physics``), audio, and
    ImGui services are retained by the application service registry when enabled.

    Args:
        app: Application to initialize.
        config: Application configuration or a JSON config path.
        asset: ``DEFAULT`` for the default ``Assets`` service, ``None`` to disable,
            or a factory receiving the application.
        animations: Service override with the same semantics as ``asset``.
        scene_manager: Service override with the same semantics as ``asset``.

    Returns:
        The initialized application.
    """
    from plyunit.core.app import AppConfig
    from plyunit.core.logging import configure_logging
    from plyunit.rendering.canvas import Canvas2D
    from plyunit.rendering.renderer import Renderer
    from plyunit.rendering.ubr import UnifiedBufferBatch
    from plyunit.services.animations import Animations
    from plyunit.services.assets import Assets
    from plyunit.services.scene_manager import SceneManager
    from plyunit.services.window import Window
    from plyunit.utils.io import (
        is_file,
        is_pak_vfs,
        mount_vfs,
        read_text,
        set_asset_root,
        set_meta_registry,
    )
    from plyunit.utils.meta_registry import META_FILENAME, MetaRegistry

    cfg = AppConfig.from_file(config) if isinstance(config, str) else config
    cfg.validate()

    set_asset_root(cfg.assets_path)
    mount_vfs(cfg.assets_path)
    if is_pak_vfs():
        meta_uri = f"vfs://{META_FILENAME}"
        if is_file(meta_uri):
            registry = MetaRegistry.from_json_text(read_text(meta_uri))
        else:
            registry = MetaRegistry()
        set_meta_registry(registry)
    else:
        root = Path(cfg.assets_path).resolve()
        registry = MetaRegistry.load_from_folder(root)
        if root.is_dir():
            registry.sync_folder(root, write=True)
        set_meta_registry(registry)

    app.window = Window()
    app.canvas = Canvas2D()
    app.renderer = Renderer(
        canvas=app.canvas,
        ubr=UnifiedBufferBatch(),
        max_sprites=cfg.max_sprites,
    )
    app.scene_manager = _service(app, scene_manager, SceneManager)
    app.assets = _service(app, asset, Assets)
    app.animations = _service(app, animations, Animations)
    app.init(cfg)
    if cfg.physics is not None and cfg.physics.enabled:
        _physics(app, cfg.physics)
    if cfg.imgui is not None and cfg.imgui.enabled:
        _imgui(app, cfg.imgui)
    if cfg.audio is not None and cfg.audio.enabled:
        _audio(app, cfg.audio)
    if cfg.log_file_path is not None:
        configure_logging(cfg.log_level, str(cfg.log_file_path))
    return app
