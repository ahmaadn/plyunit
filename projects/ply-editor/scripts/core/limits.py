"""Domain constants and limits shared across editor layers."""

from __future__ import annotations

from typing import Final

from scripts.__version__ import __version__

# Application identity
APP_NAME: Final[str] = "ply-editor"
APP_VERSION: Final[str] = __version__
PROJECT_DIR_NAME: Final[str] = ".ply-editor"
PROJECT_CONFIG_NAME: Final[str] = "project.json"
EDITOR_CONFIG_NAME: Final[str] = "editor.json"
AUTOTILE_DIR_NAME: Final[str] = "autotiles"
METADATA_DIR_NAME: Final[str] = "metadata"
METADATA_ANIMATIONS_DIR_NAME: Final[str] = "animations"
METADATA_ASSETS_DIR_NAME: Final[str] = "assets"
METADATA_MAPS_DIR_NAME: Final[str] = "maps"
METADATA_DEBOUNCE_SECONDS: Final[float] = 0.5

# Limits
MAX_RECENT_PROJECTS: Final[int] = 20
DEFAULT_UNDO_LIMIT: Final[int] = 200
MAX_UNDO_HISTORY: Final[int] = 100
JOIN_TIMEOUT: Final[float] = 5.0
MAP_PROBE_BYTES: Final[int] = 4096
MIN_REGION_SIZE: Final[int] = 4
ASSET_UPLOAD_BUDGET_MS: Final[float] = 4.0
ASSET_DECODE_QUEUE_MAX: Final[int] = 16

# Config schema versions
PROJECT_CONFIG_VERSION: Final[int] = 1
EDITOR_CONFIG_VERSION: Final[int] = 1
GLOBAL_CONFIG_VERSION: Final[int] = 1
METADATA_SCHEMA_VERSION: Final[int] = 1

# Camera / viewport defaults
CAMERA_VIRTUAL_WIDTH: Final[int] = 640
CAMERA_VIRTUAL_HEIGHT: Final[int] = 400
TARGET_FPS: Final[int] = 60
GRID_HIDE_ZOOM: Final[float] = 0.55
CHUNK_GRID_HIDE_ZOOM: Final[float] = 0.35
PAN_SPEED: Final[float] = 600.0
ZOOM_MIN: Final[float] = 0.25
ZOOM_MAX: Final[float] = 8.0
ZOOM_STEP: Final[float] = 0.1

# File scanning rules
ALWAYS_EXCLUDED: Final[tuple[str, ...]] = (PROJECT_DIR_NAME, ".git")
IMAGE_EXTENSIONS: Final[tuple[str, ...]] = (".png", ".jpg", ".jpeg")
FONT_EXTENSIONS: Final[tuple[str, ...]] = (".ttf", ".otf")
AUDIO_EXTENSIONS: Final[tuple[str, ...]] = (".wav", ".ogg", ".mp3", ".flac")
MAP_SUFFIX: Final[str] = ".json"

# Default map settings
DEFAULT_TILE_SIZE: Final[int] = 16
DEFAULT_CHUNK_SIZE: Final[int] = 16
DEFAULT_ENCODING: Final[str] = "base64_zlib"
SUPPORTED_ENCODINGS: Final[frozenset[str]] = frozenset({"array", "csv", "base64_zlib"})
DEFAULT_MAP_TYPE: Final[str] = "orthogonal"
MAP_VERSION: Final[str] = "2.0"
LAYER_BASE: Final[str] = "1"
