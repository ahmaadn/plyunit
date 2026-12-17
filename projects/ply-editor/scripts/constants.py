"""Application-wide constants for the editor."""

from pathlib import Path
from typing import Final

# Application
# ---------------------------------------------

APP_NAME: Final = "ply-editor"

PROJECT_DIR_NAME: Final = ".ply-editor"
"""Editor scaffold folder created inside every opened project."""

PROJECT_CONFIG_NAME: Final = "project.json"
EDITOR_CONFIG_NAME: Final = "editor.json"
AUTOTILE_DIR_NAME: Final = "autotiles"

MAX_RECENT_PROJECTS: Final = 20

# Config schema versions
PROJECT_CONFIG_VERSION: Final = 1
EDITOR_CONFIG_VERSION: Final = 1
GLOBAL_CONFIG_VERSION: Final = 1

# Window / camera
# ---------------------------------------------

CAMERA_VIRTUAL_WIDTH: Final = 640
CAMERA_VIRTUAL_HEIGHT: Final = 400

FPS: Final = 60

# Editor canvas
# ---------------------------------------------

GRID_HIDE_ZOOM: Final = 0.55
"""Zoom level below which the tile grid is hidden (zoomed out too far)."""

CHUNK_GRID_HIDE_ZOOM: Final = 0.35
"""Zoom level below which the chunk grid is hidden."""

PAN_SPEED: Final = 600.0
"""Camera pan speed (pixels per second) when driven by the keyboard."""

# Data paths
# ---------------------------------------------

DATA_PATH: Final = Path(__file__).parent.parent / "data"

# Folder scanning
# ---------------------------------------------

ALWAYS_EXCLUDED: Final[tuple[str, ...]] = (PROJECT_DIR_NAME, ".git")
"""Patterns that are always active and cannot be disabled by the user."""

IMAGE_EXTENSIONS: Final[tuple[str, ...]] = (".png", ".jpg", ".jpeg")
"""Image file extensions indexed by the asset scan."""

FONT_EXTENSIONS: Final[tuple[str, ...]] = (".ttf", ".otf")
"""Font file extensions indexed by the asset scan."""

AUDIO_EXTENSIONS: Final[tuple[str, ...]] = (".wav", ".ogg", ".mp3", ".flac")
"""Audio file extensions indexed by the asset scan."""

# Map config
# ---------------------------------------------

MAP_SUFFIX: Final = ".json"
"""File extension of map candidates (and asset sidecars)."""

MAP_PROBE_BYTES: Final = 4096
"""Number of leading bytes read from a JSON file to guess its kind."""

JOIN_TIMEOUT: Final = 5.0
"""Seconds to wait for the scan thread when shutting down mid-scan."""

# Default map settings
DEFAULT_TILE_SIZE: Final = 16
DEFAULT_CHUNK_SIZE: Final = 16
DEFAULT_ENCODING: Final = "base64_zlib"
DEFAULT_MAP_TYPE: Final = "orthogonal"
MAP_VERSION: Final = "2.0"

LAYER_BASE: Final = "1"
"""The base layer that is always present on every map."""


# Batas zoom kamera editor
ZOOM_MIN: Final[float] = 0.25
ZOOM_MAX: Final[float] = 8.0
ZOOM_STEP: Final[float] = 0.1


# Theme & Palette
# ---------------------------------------------

ColorFloat = tuple[float, float, float, float]
ColorU8 = tuple[int, int, int, int]


def color_to_u8(rgba: ColorFloat) -> ColorU8:
    """Convert normalized RGBA ``(0..1)`` to byte RGBA ``(0..255)``."""
    return (
        round(rgba[0] * 255),
        round(rgba[1] * 255),
        round(rgba[2] * 255),
        round(rgba[3] * 255),
    )


def format_hex_color(rgba: ColorFloat) -> str:
    """Format a normalized RGBA tuple as ``#RRGGBB`` or ``#RRGGBBAA``."""
    r, g, b, a = color_to_u8(rgba)
    if a >= 255:
        return f"#{r:02X}{g:02X}{b:02X}"
    return f"#{r:02X}{g:02X}{b:02X}{a:02X}"


def parse_color(value: object) -> ColorFloat | None:
    """Parse ``#RRGGBB``, ``#RRGGBBAA``, or a 3/4-number sequence into RGBA floats."""
    if isinstance(value, str):
        raw = value.strip().removeprefix("#")
        if len(raw) not in (6, 8):
            return None
        try:
            r = int(raw[0:2], 16) / 255.0
            g = int(raw[2:4], 16) / 255.0
            b = int(raw[4:6], 16) / 255.0
            a = int(raw[6:8], 16) / 255.0 if len(raw) == 8 else 1.0
        except ValueError:
            return None
        return (r, g, b, a)

    if isinstance(value, (list, tuple)) and len(value) in (3, 4):
        try:
            nums = [float(c) for c in value]
        except (TypeError, ValueError):
            return None
        if len(nums) == 3:
            nums.append(1.0)
        if any(c > 1.0 for c in nums):
            nums = [max(0.0, min(1.0, c / 255.0)) for c in nums]
        else:
            nums = [max(0.0, min(1.0, c)) for c in nums]
        return (nums[0], nums[1], nums[2], nums[3])

    return None
