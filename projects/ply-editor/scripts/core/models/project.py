"""Per-project configuration models (``project.json`` and ``editor.json``)."""

from __future__ import annotations

import contextlib
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Self

from scripts.core import limits
from scripts.core.exclude import normalize_patterns
from scripts.core.models.color import ColorU8

__all__ = (
    "EditorConfig",
    "MapDefaults",
    "ProjectConfig",
    "normalize_assets_root",
)


def normalize_assets_root(raw: str, project_root: Path) -> str | None:
    """Normalize an ``assets_root`` string inside ``project_root``.

    Returns ``None`` if the path escapes ``project_root``. Empty input resets
    to ``"/data"``.
    """
    raw_clean = raw.replace("\\", "/").strip()
    if raw_clean == "/":
        normalized = "/"
    else:
        cleaned = raw_clean.strip("/")
        normalized = f"/{cleaned}" if cleaned else "/data"

    base = project_root.resolve()
    rel = normalized.strip("/")
    candidate = (base / rel).resolve() if rel else base
    if not candidate.is_relative_to(base):
        return None
    return normalized


logger = logging.getLogger(__name__)


@dataclass
class MapDefaults:
    """Default settings applied to newly created maps."""

    tile_size: tuple[int, int] = (limits.DEFAULT_TILE_SIZE, limits.DEFAULT_TILE_SIZE)
    chunk_size: int = limits.DEFAULT_CHUNK_SIZE
    encoding: str = limits.DEFAULT_ENCODING
    background_color: ColorU8 = (20, 20, 30, 255)

    def to_dict(self) -> dict[str, Any]:
        return {
            "tile_size": list(self.tile_size),
            "chunk_size": self.chunk_size,
            "encoding": self.encoding,
            "background_color": list(self.background_color),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        out = cls()
        ts = data.get("tile_size")
        if isinstance(ts, (list, tuple)) and len(ts) >= 2:
            with contextlib.suppress(TypeError, ValueError):
                out.tile_size = (max(1, int(ts[0])), max(1, int(ts[1])))

        with contextlib.suppress(TypeError, ValueError):
            out.chunk_size = max(1, int(data.get("chunk_size", out.chunk_size)))
        enc = data.get("encoding")
        if isinstance(enc, str):
            out.encoding = enc if enc in limits.SUPPORTED_ENCODINGS else "array"

        bg = data.get("background_color")
        if isinstance(bg, (list, tuple)) and len(bg) == 4:
            with contextlib.suppress(TypeError, ValueError):
                out.background_color = (
                    int(bg[0]),
                    int(bg[1]),
                    int(bg[2]),
                    int(bg[3]),
                )
        return out


_PROJECT_KNOWN = frozenset({
    "name",
    "version",
    "assets_root",
    "defaults",
    "exclude_folders",
    "exclude_override",
    "auto_clear_empty_chunks",
})


@dataclass(slots=True)
class ProjectConfig:
    """Contents of ``.ply-editor/project.json``."""

    name: str
    version: int = limits.PROJECT_CONFIG_VERSION
    assets_root: str = "/data"
    defaults: MapDefaults = field(default_factory=MapDefaults)
    exclude_folders: list[str] = field(default_factory=list)
    exclude_override: bool = True
    auto_clear_empty_chunks: bool = False
    extra: dict[str, Any] = field(default_factory=dict)

    def resolve_assets_dir(self, project_root: Path) -> Path:
        """Return the resolved assets base directory under ``project_root``."""
        rel = self.assets_root.replace("\\", "/").strip().strip("/")
        base = project_root.resolve()
        return (base / rel).resolve() if rel else base

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = dict(self.extra)
        out.update({
            "version": limits.PROJECT_CONFIG_VERSION,
            "name": self.name,
            "assets_root": self.assets_root,
            "defaults": self.defaults.to_dict(),
            "exclude_folders": list(self.exclude_folders),
            "exclude_override": self.exclude_override,
            "auto_clear_empty_chunks": self.auto_clear_empty_chunks,
        })
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any], *, fallback_name: str = "") -> Self:
        out = cls(name=fallback_name)
        with contextlib.suppress(TypeError, ValueError):
            out.version = int(data.get("version", limits.PROJECT_CONFIG_VERSION))

        name = data.get("name")
        if isinstance(name, str) and name.strip():
            out.name = name.strip()

        assets_root = data.get("assets_root")
        if isinstance(assets_root, str) and assets_root.strip():
            out.assets_root = assets_root.strip()

        raw_defaults = data.get("defaults")
        if isinstance(raw_defaults, dict):
            out.defaults = MapDefaults.from_dict(raw_defaults)

        raw_excludes = data.get("exclude_folders")
        if isinstance(raw_excludes, list):
            out.exclude_folders = list(normalize_patterns(raw_excludes))

        if "exclude_override" in data:
            out.exclude_override = bool(data.get("exclude_override"))
        if "auto_clear_empty_chunks" in data:
            out.auto_clear_empty_chunks = bool(data.get("auto_clear_empty_chunks"))
        out.extra = {k: v for k, v in data.items() if k not in _PROJECT_KNOWN}
        return out


_EDITOR_KNOWN = frozenset({
    "version",
    "last_open",
    "open_list",
    "explorer_relevant_only",
    "panels",
    "sidebar",
})
_EDITOR_LEGACY_MAP_KEYS = frozenset({
    "camera",
    "grid",
    "active_layer",
    "map_assets_visible",
    "map_assets_thumb_size",
})


@dataclass(slots=True)
class EditorConfig:
    """Contents of ``.ply-editor/editor.json`` — per-project UI state."""

    version: int = limits.EDITOR_CONFIG_VERSION
    last_open: str | None = None
    open_list: list[str] = field(default_factory=list)
    explorer_relevant_only: bool = False
    panels: dict[str, bool] = field(default_factory=dict)
    sidebar: dict[str, float] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = dict(self.extra)
        out.update({
            "version": limits.EDITOR_CONFIG_VERSION,
            "last_open": self.last_open,
            "open_list": list(self.open_list),
            "explorer_relevant_only": self.explorer_relevant_only,
            "panels": dict(self.panels),
            "sidebar": dict(self.sidebar),
        })
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        out = cls()
        with contextlib.suppress(TypeError, ValueError):
            out.version = int(data.get("version", limits.EDITOR_CONFIG_VERSION))
        last_open = data.get("last_open")
        out.last_open = (
            last_open if isinstance(last_open, str) and last_open.strip() else None
        )
        raw_open = data.get("open_list")
        if isinstance(raw_open, list):
            out.open_list = [
                item.strip()
                for item in raw_open
                if isinstance(item, str) and item.strip()
            ]
        if "explorer_relevant_only" in data:
            out.explorer_relevant_only = bool(data["explorer_relevant_only"])
        raw_panels = data.get("panels")
        if isinstance(raw_panels, dict):
            out.panels = {
                k: bool(v) for k, v in raw_panels.items() if isinstance(k, str)
            }
        raw_sidebar = data.get("sidebar")
        if isinstance(raw_sidebar, dict):
            for key in ("left", "right"):
                with contextlib.suppress(TypeError, ValueError):
                    if key in raw_sidebar:
                        out.sidebar[key] = float(raw_sidebar[key])
        excluded = _EDITOR_KNOWN | _EDITOR_LEGACY_MAP_KEYS
        out.extra = {k: v for k, v in data.items() if k not in excluded}
        return out
