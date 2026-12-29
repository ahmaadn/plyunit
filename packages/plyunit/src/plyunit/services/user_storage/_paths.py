"""OS-specific writable application storage directory resolution."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Literal

__all__ = ("StorageArea", "resolve_area_root", "validate_segment")

type StorageArea = Literal["data", "config", "cache"]

_VALID_AREAS: frozenset[str] = frozenset({"data", "config", "cache"})


def validate_segment(value: str, label: str) -> str:
    """Validate an app or org directory segment name."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"UserStorage {label} must be a non-empty string")
    if "\x00" in value or "/" in value or "\\" in value or value in (".", ".."):
        raise ValueError(
            f"UserStorage {label} must not contain path separators or traversal"
        )
    return value


def _join_app(base: Path, org_name: str | None, app_name: str) -> Path:
    if org_name is not None:
        return base / org_name / app_name
    return base / app_name


def resolve_area_root(
    *,
    app_name: str,
    org_name: str | None,
    base_dir: Path | None,
    area: StorageArea,
) -> Path:
    """Resolve the real OS filesystem root directory for ``area``."""
    if area not in _VALID_AREAS:
        raise ValueError(
            f"invalid storage area {area!r}; expected 'data', 'config', or 'cache'"
        )
    if base_dir is not None:
        return Path(base_dir).resolve() / area

    home = Path.home()
    if sys.platform == "win32":
        if area == "cache":
            env_base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
            base = Path(env_base) if env_base else home / "AppData" / "Local"
        else:
            env_base = os.environ.get("APPDATA") or os.environ.get("LOCALAPPDATA")
            base = Path(env_base) if env_base else home / "AppData" / "Roaming"
        return (_join_app(base, org_name, app_name) / area).resolve()

    if sys.platform == "darwin":
        if area == "cache":
            base = home / "Library" / "Caches"
        else:
            base = home / "Library" / "Application Support"
        return (_join_app(base, org_name, app_name) / area).resolve()

    # Linux / POSIX (XDG Base Directory Specification)
    if area == "config":
        env_base = os.environ.get("XDG_CONFIG_HOME")
        base = Path(env_base) if env_base else home / ".config"
    elif area == "cache":
        env_base = os.environ.get("XDG_CACHE_HOME")
        base = Path(env_base) if env_base else home / ".cache"
    else:
        env_base = os.environ.get("XDG_DATA_HOME")
        base = Path(env_base) if env_base else home / ".local" / "share"
    return _join_app(base, org_name, app_name).resolve()
