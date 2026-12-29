"""User-side presets and helpers for plyunit examples."""

from __future__ import annotations

from pathlib import Path

import plyunit as pu

LAYER_BACKGROUND = 0
LAYER_WORLD = 100
LAYER_EFFECTS = 500
LAYER_UI = 800
LAYER_OVERLAY = 900
LAYER_DEBUG = 1000


def default_graphics_config(
    *,
    display_mode: pu.DisplayMode | str = pu.DisplayMode.WINDOWED,
    scale_mode: pu.ScaleMode | str = pu.ScaleMode.LETTERBOX,
    stretch_mode: pu.StretchMode | str = pu.StretchMode.CANVAS_ITEMS,
    virtual_size: tuple[int, int] | None = None,
    min_window_size: tuple[int, int] | None = None,
    detect_monitor: bool = False,
    vsync: bool = True,
    msaa_4x: bool = False,
    high_dpi: bool = False,
    always_run: bool = False,
    transparent: bool = False,
    resizable: bool = False,
    texture_filter: int | str | None = None,
    letterbox_color: tuple[int, int, int, int] = (0, 0, 0, 255),
    map_mouse: bool = True,
) -> pu.GraphicsConfig:
    """Build a ``GraphicsConfig`` with example defaults."""
    return pu.GraphicsConfig(
        display_mode=display_mode,
        scale_mode=scale_mode,
        stretch_mode=stretch_mode,
        virtual_size=virtual_size,
        min_window_size=min_window_size,
        detect_monitor=detect_monitor,
        vsync=vsync,
        msaa_4x=msaa_4x,
        high_dpi=high_dpi,
        always_run=always_run,
        transparent=transparent,
        resizable=resizable,
        texture_filter=texture_filter,
        letterbox_color=letterbox_color,
        map_mouse=map_mouse,
    )


def default_app_config(
    *,
    title: str = "Plyunit Example",
    window_width: int = 1280,
    window_height: int = 720,
    assets_path: Path | str = "./data",
    animation_path: Path | None = None,
    target_fps: int = 60,
    fixed_update_hz: int = 60,
    max_frame_delta_time: float = 0.25,
    max_substeps_per_frame: int = 5,
    log_level: str = "INFO",
    log_file_path: Path | str | None = None,
    physics: pu.PhysicsConfig | None = None,
    imgui: pu.ImGuiConfig | None = None,
    audio: pu.AudioConfig | None = None,
    graphics: pu.GraphicsConfig | None = None,
) -> pu.AppConfig:
    """Build an ``AppConfig`` with example defaults."""
    return pu.AppConfig(
        title=title,
        window_width=window_width,
        window_height=window_height,
        assets_path=Path(assets_path),
        animation_path=animation_path,
        target_fps=target_fps,
        fixed_update_hz=fixed_update_hz,
        max_frame_delta_time=max_frame_delta_time,
        max_substeps_per_frame=max_substeps_per_frame,
        log_level=log_level,
        log_file_path=log_file_path,
        physics=physics,
        imgui=imgui,
        audio=audio,
        graphics=graphics or default_graphics_config(),
    )


def setup_default_passes(renderer: pu.Renderer) -> None:
    """Register standard ``world``, ``ui``, and ``debug`` passes on ``renderer``."""
    renderer.create_pass(
        "world",
        order=0,
        min_layer=LAYER_BACKGROUND,
        max_layer=LAYER_UI - 1,
        screen_space=False,
    )
    renderer.create_pass(
        "ui",
        order=10,
        min_layer=LAYER_UI,
        max_layer=LAYER_OVERLAY,
        screen_space=True,
    )
    renderer.create_pass(
        "debug",
        order=20,
        min_layer=LAYER_DEBUG,
        max_layer=LAYER_DEBUG,
        screen_space=True,
    )
