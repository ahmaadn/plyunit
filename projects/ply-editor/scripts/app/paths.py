"""Filesystem locations for editor assets, data, and user configuration."""

from __future__ import annotations

from pathlib import Path
from typing import Final

__all__ = (
    "DATA_PATH",
    "EDITOR_ROOT",
    "GLOBAL_CONFIG_DIR",
    "GLOBAL_CONFIG_PATH",
    "LAYOUTS_PATH",
    "SETTINGS_FILENAME",
)

EDITOR_ROOT: Final[Path] = Path(__file__).resolve().parent.parent.parent
DATA_PATH: Final[Path] = EDITOR_ROOT / "data"
LAYOUTS_PATH: Final[Path] = DATA_PATH / "layouts"
SETTINGS_FILENAME: Final[str] = "settings.json"
GLOBAL_CONFIG_DIR: Final[Path] = DATA_PATH
GLOBAL_CONFIG_PATH: Final[Path] = GLOBAL_CONFIG_DIR / SETTINGS_FILENAME
