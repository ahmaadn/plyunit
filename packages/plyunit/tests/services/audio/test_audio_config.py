"""Audio configuration tests independent of the selected host backend."""

import pytest

from plyunit.core.schema_config import AppConfig, AudioConfig, GraphicsConfig


def _graphics_dict() -> dict:
    return {
        "display_mode": "windowed",
        "scale_mode": "letterbox",
        "vsync": False,
        "resizable": True,
        "letterbox_color": (0, 0, 0, 255),
        "map_mouse": True,
    }


def _audio_kwargs(**overrides: object) -> dict:
    data: dict[str, object] = {
        "master_volume": 1.0,
        "sfx_volume": 1.0,
        "music_volume": 1.0,
        "assets_path": "assets/audio",
        "max_voices": 32,
        "spatial_min_distance": 64.0,
        "spatial_max_distance": 1024.0,
        "spatial_rolloff": 1.0,
    }
    data.update(overrides)
    return data


def test_audio_config_defaults() -> None:
    cfg = AppConfig(
        title="t",
        window_width=800,
        window_height=600,
        assets_path="assets",
        target_fps=60,
        fixed_update_hz=60,
        max_frame_delta_time=0.25,
        max_substeps_per_frame=8,
        log_level="INFO",
        graphics=GraphicsConfig(**_graphics_dict()),
    )
    assert cfg.audio is None
    audio_cfg = AudioConfig(**_audio_kwargs())
    assert audio_cfg.enabled is True
    assert audio_cfg.master_volume == 1.0
    assert audio_cfg.max_voices == 32


def test_app_config_from_dict_nested_audio() -> None:
    cfg = AppConfig.from_dict({
        "title": "t",
        "window_width": 800,
        "window_height": 600,
        "assets_path": "assets",
        "target_fps": 60,
        "fixed_update_hz": 60,
        "max_frame_delta_time": 0.25,
        "max_substeps_per_frame": 8,
        "log_level": "INFO",
        "graphics": _graphics_dict(),
        "audio": _audio_kwargs(
            enabled=True,
            master_volume=0.5,
            max_voices=8,
        ),
    })
    assert cfg.audio is not None
    assert cfg.audio.enabled is True
    assert cfg.audio.master_volume == 0.5
    assert cfg.audio.max_voices == 8


def test_audio_config_validate_rejects_bad_volumes() -> None:
    with pytest.raises(ValueError, match="master_volume"):
        AudioConfig(**_audio_kwargs(master_volume=1.5)).validate()


def test_audio_config_validate_spatial_distances() -> None:
    with pytest.raises(ValueError, match="spatial_max_distance"):
        AudioConfig(
            **_audio_kwargs(spatial_min_distance=100.0, spatial_max_distance=50.0)
        ).validate()
