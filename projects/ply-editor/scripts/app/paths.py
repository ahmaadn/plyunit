"""Filesystem locations for editor assets, data, and user configuration."""

from __future__ import annotations

import sys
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


def _resolve_editor_root() -> Path:
    """Return project root in dev mode, or executable directory when compiled."""
    if "__compiled__" in globals() or getattr(sys, "frozen", False):
        return Path(sys.argv[0]).resolve().parent
    return Path(__file__).resolve().parent.parent.parent


EDITOR_ROOT: Final[Path] = _resolve_editor_root()
DATA_PATH: Final[Path] = EDITOR_ROOT / "data"
LAYOUTS_PATH: Final[Path] = DATA_PATH / "layouts"
SETTINGS_FILENAME: Final[str] = "settings.json"
GLOBAL_CONFIG_DIR: Final[Path] = DATA_PATH
GLOBAL_CONFIG_PATH: Final[Path] = GLOBAL_CONFIG_DIR / SETTINGS_FILENAME
