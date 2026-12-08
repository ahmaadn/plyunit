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

WINDOW_WIDTH: Final = 1280
WINDOW_HEIGHT: Final = 800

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

# Font
# ---------------------------------------------

DATA_PATH: Final = Path(__file__).parent.parent / "data"
FONT_PATH: Final = DATA_PATH / "fonts" / "Roboto-Regular.ttf"
FONT_ICON_PATH: Final = DATA_PATH / "fonts" / "fa-solid-900.ttf"
FONT_SIZE: Final = 18

# Folder scanning
# ---------------------------------------------

ALWAYS_EXCLUDED: Final[tuple[str, ...]] = (PROJECT_DIR_NAME, ".git")
"""Patterns that are always active and cannot be disabled by the user."""

DEFAULT_EXCLUDES: Final[tuple[str, ...]] = (
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    ".env",
    "node_modules",
    "__pycache__",
    ".dist",
    "dist",
    "build",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "*.egg-info",
    ".idea",
    ".vscode",
)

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


THEME_STYLE_FLOATS: Final[dict[str, float]] = {
    "window_rounding": 0.0,
    "child_rounding": 3.0,
    "frame_rounding": 3.0,
    "popup_rounding": 3.0,
    "scrollbar_rounding": 4.0,
    "grab_rounding": 3.0,
    "tab_rounding": 3.0,
    "selectable_rounding": 4.0,
    "menu_item_rounding": 3.0,
    "window_border_size": 1.0,
    "frame_border_size": 1.0,
}

THEME_STYLE_VEC2: Final[dict[str, tuple[float, float]]] = {
    "window_padding": (6.0, 6.0),
    "frame_padding": (5.0, 4.0),
    "item_spacing": (6.0, 3.0),
    "item_inner_spacing": (4.0, 3.0),
    "cell_padding": (4.0, 2.0),
}

THEME_PALETTES: Final[dict[str, dict[str, ColorFloat]]] = {
    "dark": {
        "bg": (0.10, 0.11, 0.12, 1.00),
        "surface": (0.13, 0.14, 0.16, 1.00),
        "surface_hover": (0.18, 0.20, 0.23, 1.00),
        "surface_active": (0.22, 0.24, 0.28, 1.00),
        "accent": (0.32, 0.56, 0.88, 1.00),
        "accent_hover": (0.42, 0.65, 0.96, 1.00),
        "text": (0.88, 0.90, 0.93, 1.00),
        "text_muted": (0.52, 0.55, 0.60, 1.00),
        "border": (0.20, 0.22, 0.26, 0.80),
        "error": (1.00, 0.40, 0.40, 1.00),
    },
    "light": {
        "bg": (0.91, 0.92, 0.93, 1.00),
        "surface": (0.94, 0.95, 0.96, 1.00),
        "surface_hover": (0.87, 0.89, 0.91, 1.00),
        "surface_active": (0.82, 0.85, 0.88, 1.00),
        "accent": (0.25, 0.47, 0.74, 1.00),
        "accent_hover": (0.32, 0.54, 0.81, 1.00),
        "text": (0.22, 0.24, 0.27, 1.00),
        "text_muted": (0.50, 0.53, 0.58, 1.00),
        "border": (0.81, 0.83, 0.86, 0.80),
        "error": (0.80, 0.16, 0.16, 1.00),
    },
}


def theme_color_u8(theme_name: str, token: str) -> ColorU8:
    """Return a theme palette color as byte RGBA ``(0..255)``."""
    palette = THEME_PALETTES.get(theme_name, THEME_PALETTES["dark"])
    return color_to_u8(palette[token])


# Canvas overrides (colors not covered by the UI theme palette)
CANVAS_GRID_COLOR: Final[ColorU8] = (90, 95, 110, 180)
CANVAS_REGION_COLOR: Final[ColorU8] = (120, 220, 160, 200)
CANVAS_SELECTION_COLOR: Final[ColorU8] = (255, 220, 80, 180)
CANVAS_REGION_NAME_BG: Final[ColorU8] = (18, 18, 22, 200)
CANVAS_REGION_NAME_TEXT: Final[ColorU8] = (255, 255, 255, 230)


REGION_NAME_FONT_SIZE: int = 8
"""Font size for region names in image pixels; shrinks when zooming out."""

REGION_NAME_PADDING: float = 1.0
"""Padding between the region name and the edge of its box."""
