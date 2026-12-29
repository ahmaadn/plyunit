"""Schema configuration dataclasses for ``App`` setup.

Defines ``AppConfig`` plus its nested ``PhysicsConfig``, ``ImGuiConfig``, and
``AudioConfig`` sections, with field validation and JSON/dict loading support.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Self

from raylib.enums import TextureFilter

from plyunit._constants import MAX_SPRITES
from plyunit.core.types import ColorType
from plyunit.services.window._types import DisplayMode, ScaleMode, StretchMode
from plyunit.utils.io import read_json

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class PhysicsConfig:
    """Configuration for the built-in Rust + Rapier 2D physics service.

    Active only if ``enabled`` is ``True``. Requires ``plyunit._native`` built
    with ``./scripts/build_native_wsl.sh --rapier``.
    """

    gravity: tuple[float, float]
    """Gravity components ``(gx, gy)`` in pixels/second^2."""

    length_unit: float = 100.0
    """Pixels per meter used by Rapier to scale internal solver tolerances."""

    sleep_time_threshold: float = 0.5
    """Idle time (seconds) before a dynamic body sleeps (``0`` disables sleep)."""

    idle_speed_threshold: float = 10.0
    """Linear speed threshold (pixels/s) below which a body is considered idle."""

    iterations: int = 4
    """Number of solver iterations per fixed step."""

    damping: float = 1.0
    """Global velocity damping factor (``1.0`` = no damping)."""

    enabled: bool = True
    """Whether the physics service is enabled."""

    def validate(self) -> None:
        """Validates the physics fields and raises ``ValueError`` if invalid."""
        from plyunit.services.physics.exceptions import PhysicsValidationError

        if len(self.gravity) != 2:
            raise PhysicsValidationError("physics.gravity must be a (gx, gy) tuple")
        if not (math.isfinite(self.gravity[0]) and math.isfinite(self.gravity[1])):
            raise PhysicsValidationError(
                f"physics.gravity must be finite, got {self.gravity!r}"
            )
        if not math.isfinite(self.length_unit) or self.length_unit <= 0:
            raise PhysicsValidationError(
                f"physics.length_unit must be finite and > 0, got {self.length_unit!r}"
            )
        if (
            not math.isfinite(self.sleep_time_threshold)
            or self.sleep_time_threshold < 0
        ):
            raise PhysicsValidationError(
                "physics.sleep_time_threshold must be finite and >= 0, "
                f"got {self.sleep_time_threshold!r}"
            )
        if (
            not math.isfinite(self.idle_speed_threshold)
            or self.idle_speed_threshold < 0
        ):
            raise PhysicsValidationError(
                "physics.idle_speed_threshold must be finite and >= 0, "
                f"got {self.idle_speed_threshold!r}"
            )
        if isinstance(self.iterations, bool) or self.iterations <= 0:
            raise PhysicsValidationError(
                f"physics.iterations must be > 0, got {self.iterations!r}"
            )
        if not math.isfinite(self.damping) or not (0.0 <= self.damping <= 1.0):
            raise PhysicsValidationError(
                f"physics.damping must be finite and in [0, 1], got {self.damping!r}"
            )


@dataclass(slots=True)
class ImGuiConfig:
    """Optional configuration for the ImGui service (immediate-mode UI).

    Active only if ``enabled`` is ``True``. When enabled, ``init`` builds
    ``ImGui``; the user calls ``ImGui.frame()`` from ``App.update(dt)``
    after ``renderer.flush_all`` and before ``window.end_drawing()``
    (inside the drawing block, without scene traversal).
    """

    dark_style: bool
    """Use the built-in ImGui dark style."""

    no_ini: bool
    """Disable creation of the ``imgui.ini`` file."""

    enabled: bool = True
    """Whether the ImGui service is enabled."""

    def validate(self) -> None:
        """Validates the ImGui fields (currently always considered valid)."""
        return


@dataclass(slots=True)
class AudioConfig:
    """Optional configuration for the audio service (SFX + music + spatial).

    Active only if ``enabled`` is ``True``. When enabled, ``init`` builds
    ``Audio`` via :func:`build_audio_service` and adds it to ``App``
    (device init happens in ``on_attach``).
    """

    master_volume: float
    """Master volume in the ``[0.0, 1.0]`` range."""

    sfx_volume: float
    """SFX volume in the ``[0.0, 1.0]`` range."""

    music_volume: float
    """Music volume in the ``[0.0, 1.0]`` range."""

    assets_path: str
    """Path to the directory containing audio assets."""

    max_voices: int
    """Maximum number of voices that can play simultaneously."""

    spatial_min_distance: float
    """Minimum distance (pixels) for spatial audio (full volume)."""

    spatial_max_distance: float
    """Maximum distance (pixels) for spatial audio (inaudible)."""

    spatial_rolloff: float
    """Rolloff factor for spatial audio (``> 0``)."""

    enabled: bool = True
    """Whether the audio service is enabled."""

    def validate(self) -> None:
        """Validates the audio fields and raises ``ValueError`` if invalid.

        Raises:
            ValueError: If a volume is outside ``[0.0, 1.0]``,
                ``max_voices <= 0``, ``spatial_min_distance < 0``,
                ``spatial_max_distance <= spatial_min_distance``,
                ``spatial_rolloff <= 0``, or ``assets_path`` is empty.
        """
        for name, value in (
            ("master_volume", self.master_volume),
            ("sfx_volume", self.sfx_volume),
            ("music_volume", self.music_volume),
        ):
            if value < 0.0 or value > 1.0:
                raise ValueError(f"audio.{name} must be in [0, 1]")
        if self.max_voices <= 0:
            raise ValueError("audio.max_voices must be > 0")
        if self.spatial_min_distance < 0:
            raise ValueError("audio.spatial_min_distance must be >= 0")
        if self.spatial_max_distance <= self.spatial_min_distance:
            raise ValueError(
                "audio.spatial_max_distance must be > audio.spatial_min_distance"
            )
        if self.spatial_rolloff <= 0:
            raise ValueError("audio.spatial_rolloff must be > 0")
        if not self.assets_path:
            raise ValueError("audio.assets_path must not be empty")


def _normalize_size_pair(value: Any, name: str) -> tuple[int, int]:
    """Validate and normalize a ``(width, height)`` sequence to positive ints."""
    if not isinstance(value, (tuple, list)) or len(value) != 2:
        raise ValueError(f"graphics.{name} must be a (width, height) pair")
    w, h = value[0], value[1]
    if isinstance(w, bool) or isinstance(h, bool):
        raise ValueError(f"graphics.{name} dimensions must be integers")
    iw, ih = int(w), int(h)
    if iw <= 0 or ih <= 0:
        raise ValueError(f"graphics.{name} dimensions must be > 0")
    return (iw, ih)


def _normalize_rgba(value: Any, name: str) -> ColorType:
    """Validate and normalize an RGBA sequence to a 4-int tuple in ``[0, 255]``."""
    if not isinstance(value, (tuple, list)) or len(value) != 4:
        raise ValueError(f"graphics.{name} must be a (r, g, b, a) 4-tuple")
    channels: list[int] = []
    for c in value:
        if isinstance(c, bool) or not isinstance(c, int):
            raise ValueError(f"graphics.{name} channels must be integers")
        if c < 0 or c > 255:
            raise ValueError(f"graphics.{name} channels must be in [0, 255]")
        channels.append(c)
    return (channels[0], channels[1], channels[2], channels[3])


def _normalize_texture_filter(value: Any) -> TextureFilter | None:
    """Validate and normalize a virtual-canvas texture filter setting."""
    if value is None:
        return None
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized == "auto":
            return None
        if normalized == "point":
            return TextureFilter.TEXTURE_FILTER_POINT
        if normalized == "bilinear":
            return TextureFilter.TEXTURE_FILTER_BILINEAR
        raise ValueError(f"Invalid graphics.texture_filter: {value!r}")
    if isinstance(value, bool):
        raise ValueError("graphics.texture_filter cannot be a bool")
    return TextureFilter(value)


@dataclass(slots=True)
class GraphicsConfig:
    """Display, scaling, VSync, and rendering quality configuration."""

    display_mode: DisplayMode | str
    """Window presentation mode (``windowed``, ``borderless``, or ``fullscreen``)."""

    scale_mode: ScaleMode | str
    """Virtual-canvas scaling mode (letterbox, integer, stretch, expand)."""

    vsync: bool
    """Enable vertical sync (disables fixed FPS cap to avoid refresh judder)."""

    resizable: bool
    """Allow interactive window resizing by the user."""

    letterbox_color: ColorType
    """RGBA clear color used around the virtual viewport."""

    map_mouse: bool
    """Automatically map raylib mouse coordinates into virtual canvas space."""

    virtual_size: tuple[int, int] | None = None
    """Optional base virtual canvas size ``(width, height)``."""

    min_window_size: tuple[int, int] | None = None
    """Minimum resizable window size ``(width, height)``, or ``None`` to leave unset."""

    detect_monitor: bool = False
    """Resize initial windowed bounds to match the current monitor."""

    msaa_4x: bool = False
    """Request 4x MSAA anti-aliasing hint before window creation."""

    high_dpi: bool = False
    """Request HiDPI framebuffer scaling before window creation."""

    always_run: bool = False
    """Keep the application loop running when the window is unfocused/minimized."""

    transparent: bool = False
    """Request a transparent framebuffer before window creation."""

    texture_filter: TextureFilter | int | str | None = None
    """Sampling filter override (None/'auto', 'point', 'bilinear', or TextureFilter)."""

    stretch_mode: StretchMode | str = StretchMode.VIEWPORT
    """Render target strategy (``viewport`` offscreen RT or ``canvas_items`` native)."""

    def validate(self) -> None:
        """Validate and normalize enum, dimension, and color fields."""
        self.display_mode = DisplayMode(self.display_mode)
        self.scale_mode = ScaleMode(self.scale_mode)
        self.stretch_mode = StretchMode(self.stretch_mode)
        self.texture_filter = _normalize_texture_filter(self.texture_filter)
        if self.virtual_size is not None:
            self.virtual_size = _normalize_size_pair(self.virtual_size, "virtual_size")
        if self.min_window_size is not None:
            self.min_window_size = _normalize_size_pair(
                self.min_window_size, "min_window_size"
            )
        self.letterbox_color = _normalize_rgba(self.letterbox_color, "letterbox_color")


@dataclass(slots=True)
class AppConfig:
    """Top-level application configuration.

    Collects window, timing, logging, and optional service settings, and
    supports loading from JSON files or dicts with full field validation.
    """

    title: str
    """Application title."""

    window_width: int
    """Application window width in pixels."""

    window_height: int
    """Application window height in pixels."""

    assets_path: Path | str
    """Project root assets path."""

    target_fps: int
    """
    Desired frames per second. A value of 0 means no FPS limit.
    """

    fixed_update_hz: int
    """
    Fixed update frequency for game logic, in Hertz.
    """

    max_frame_delta_time: float
    """
    Maximum time between frames, in seconds.
    """

    max_substeps_per_frame: int
    """
    Maximum number of fixed update substeps executed per frame to prevent
    a spiral of death.
    """

    log_level: str
    """Root logging level (e.g. ``"INFO"``, ``"DEBUG"``)."""

    graphics: GraphicsConfig
    """Display, scaling, VSync, and rendering quality configuration."""

    animation_path: Path | None = field(default=None)

    log_file_path: Path | str | None = None
    """Log file path. ``None`` means logging is not configured automatically."""

    max_sprites: int = MAX_SPRITES
    """FrameBuffer / UBR capacity."""

    physics: PhysicsConfig | None = None
    """Optional physics configuration (``PhysicsConfig``)."""

    imgui: ImGuiConfig | None = None
    """Optional ImGui configuration. Active only if provided and ``enabled``."""

    audio: AudioConfig | None = None
    """Optional audio configuration. Active only if provided and ``enabled``."""

    def validate(self) -> None:
        """Validates all ``AppConfig`` fields (including sub-configs).

        Raises:
            ValueError: If any field has an invalid value (window size,
                ``target_fps``, ``fixed_update_hz``, ``max_frame_delta_time``,
                ``max_substeps_per_frame``, ``log_level``, or the related
                sub-configs).
        """
        if self.max_sprites <= 0:
            raise ValueError("Max Sprite size must be greater than zero")
        if self.window_width <= 0 or self.window_height <= 0:
            raise ValueError("window size must be greater than zero")
        if self.target_fps < 0:
            raise ValueError("target_fps must be >= 0")
        if self.fixed_update_hz <= 0:
            raise ValueError("fixed_update_hz must be > 0")
        if self.max_frame_delta_time <= 0:
            raise ValueError("max_frame_delta_time must be > 0")
        if self.max_substeps_per_frame <= 0:
            raise ValueError("max_substeps_per_frame must be > 0")
        if not self.log_level:
            raise ValueError("log_level must not be empty")
        if self.physics is not None:
            self.physics.validate()
        if self.imgui is not None:
            self.imgui.validate()
        if self.audio is not None:
            self.audio.validate()
        self.graphics.validate()

    @classmethod
    def from_file(cls, path: str) -> Self:
        """Loads configuration from a JSON file.

        Args:
            path: Path to the JSON file.

        Returns:
            Self: A validated ``AppConfig`` instance.

        Raises:
            ValueError: If loading or validating the file fails.
        """
        try:
            return cls.from_dict(read_json(path))
        except Exception as e:
            raise ValueError(f"Failed to load AppConfig from file: {e}") from e

    @classmethod
    def from_dict(cls, config_dict: dict) -> Self:
        """Loads configuration from a dictionary.

        ``physics`` / ``imgui`` / ``audio`` may be either config objects or
        nested dicts, which are converted automatically.

        Args:
            config_dict: Dictionary containing ``AppConfig`` fields.

        Returns:
            Self: A validated ``AppConfig`` instance.

        Raises:
            ValueError: If a field is invalid or has the wrong type.
        """
        try:
            data = dict(config_dict)
            physics = data.get("physics")
            if isinstance(physics, dict):
                data["physics"] = PhysicsConfig(**dict(physics))
            imgui = data.get("imgui")
            if isinstance(imgui, dict):
                data["imgui"] = ImGuiConfig(**imgui)
            audio = data.get("audio")
            if isinstance(audio, dict):
                data["audio"] = AudioConfig(**audio)
            graphics = data.get("graphics")
            if isinstance(graphics, dict):
                data["graphics"] = GraphicsConfig(**graphics)
            instance = cls(**data)
            instance.validate()
            return instance
        except Exception as e:
            raise ValueError(f"Failed to create AppConfig from dict: {e}") from e
