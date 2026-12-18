"""Editor-wide (cross-project) settings state.

:class:`GlobalConfig` holds the recently opened projects, the last
active project, window geometry, and global scan excludes. It is plain
state: persistence (loading and saving the on-disk ``settings.json``) is
handled by :meth:`~scripts.app.context.Context.load_global_config` and
:meth:`~scripts.app.context.Context.save_global_config`.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from scripts import constants as const
from scripts.core.exclude import normalize_patterns

__all__ = (
    "SUPPORTED_THEMES",
    "GlobalConfig",
    "RecentProject",
    "UIConfig",
    "UIFontConfig",
    "UISpacingConfig",
    "UIStyleConfig",
)

SUPPORTED_THEMES: Final[tuple[str, str]] = ("dark", "light")

_DEFAULT_EXCLUDES: Final[tuple[str, ...]] = (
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

_DEFAULT_PALETTES: Final[dict[str, dict[str, const.ColorFloat]]] = {
    "dark": {
        "bg": (0.08, 0.09, 0.11, 1.00),
        "surface": (0.12, 0.13, 0.16, 1.00),
        "frame": (0.16, 0.18, 0.22, 1.00),
        "surface_hover": (0.20, 0.22, 0.27, 1.00),
        "surface_active": (0.24, 0.27, 0.33, 1.00),
        "accent": (0.28, 0.56, 0.92, 1.00),
        "accent_hover": (0.38, 0.64, 0.98, 1.00),
        "text": (0.92, 0.94, 0.97, 1.00),
        "text_muted": (0.58, 0.62, 0.69, 1.00),
        "border": (0.22, 0.25, 0.30, 0.90),
        "error": (0.96, 0.42, 0.42, 1.00),
        "canvas_grid": (90 / 255, 95 / 255, 110 / 255, 180 / 255),
        "canvas_region": (120 / 255, 220 / 255, 160 / 255, 200 / 255),
        "canvas_selection": (1.00, 220 / 255, 80 / 255, 180 / 255),
        "canvas_region_name_bg": (18 / 255, 18 / 255, 22 / 255, 200 / 255),
        "canvas_region_name_text": (1.00, 1.00, 1.00, 230 / 255),
        "canvas_checker_a": (0.11, 0.12, 0.14, 1.00),
        "canvas_checker_b": (0.14, 0.15, 0.18, 1.00),
        "canvas_origin": (0.96, 0.42, 0.42, 0.65),
        "canvas_onion_prev": (0.30, 0.65, 0.95, 0.35),
        "canvas_onion_next": (0.35, 0.85, 0.55, 0.35),
        "timeline_bg": (0.09, 0.10, 0.12, 1.00),
        "timeline_ruler": (0.26, 0.29, 0.35, 1.00),
        "timeline_playhead": (0.96, 0.35, 0.35, 1.00),
        "timeline_frame": (0.18, 0.21, 0.26, 1.00),
        "timeline_frame_selected": (0.28, 0.56, 0.92, 0.35),
        "timeline_frame_missing": (0.96, 0.42, 0.42, 0.30),
        "status_playing": (0.25, 0.78, 0.48, 1.00),
    },
    "light": {
        "bg": (0.88, 0.90, 0.93, 1.00),
        "surface": (0.95, 0.96, 0.98, 1.00),
        "frame": (1.00, 1.00, 1.00, 1.00),
        "surface_hover": (0.87, 0.90, 0.94, 1.00),
        "surface_active": (0.81, 0.85, 0.90, 1.00),
        "accent": (0.18, 0.45, 0.82, 1.00),
        "accent_hover": (0.24, 0.52, 0.89, 1.00),
        "text": (0.11, 0.14, 0.18, 1.00),
        "text_muted": (0.37, 0.41, 0.48, 1.00),
        "border": (0.74, 0.78, 0.84, 0.90),
        "error": (0.80, 0.16, 0.16, 1.00),
        "canvas_grid": (110 / 255, 120 / 255, 138 / 255, 180 / 255),
        "canvas_region": (22 / 255, 150 / 255, 85 / 255, 220 / 255),
        "canvas_selection": (217 / 255, 119 / 255, 6 / 255, 220 / 255),
        "canvas_region_name_bg": (28 / 255, 36 / 255, 46 / 255, 220 / 255),
        "canvas_region_name_text": (1.00, 1.00, 1.00, 245 / 255),
        "canvas_checker_a": (0.84, 0.86, 0.89, 1.00),
        "canvas_checker_b": (0.91, 0.93, 0.95, 1.00),
        "canvas_origin": (0.80, 0.16, 0.16, 0.65),
        "canvas_onion_prev": (0.15, 0.45, 0.85, 0.35),
        "canvas_onion_next": (0.10, 0.65, 0.35, 0.35),
        "timeline_bg": (0.90, 0.92, 0.94, 1.00),
        "timeline_ruler": (0.68, 0.72, 0.78, 1.00),
        "timeline_playhead": (0.85, 0.18, 0.18, 1.00),
        "timeline_frame": (0.97, 0.98, 0.99, 1.00),
        "timeline_frame_selected": (0.18, 0.45, 0.82, 0.25),
        "timeline_frame_missing": (0.80, 0.16, 0.16, 0.25),
        "status_playing": (0.12, 0.58, 0.32, 1.00),
    },
}


def _positive_float(value: object, default: float, *, minimum: float = 0.0) -> float:
    if not isinstance(value, (int, float, str)):
        return default
    try:
        parsed = float(value)
    except ValueError:
        return default
    return parsed if parsed >= minimum else default


def _vec2_pair(
    value: object, default: tuple[float, float], *, minimum: float = 0.0
) -> tuple[float, float]:
    if isinstance(value, (list, tuple)) and len(value) == 2:
        x = _positive_float(value[0], default[0], minimum=minimum)
        y = _positive_float(value[1], default[1], minimum=minimum)
        return (x, y)
    return default


def _default_palettes() -> dict[str, dict[str, const.ColorFloat]]:
    return {name: dict(_DEFAULT_PALETTES[name]) for name in SUPPORTED_THEMES}


@dataclass(slots=True)
class UIFontConfig:
    """Customizable UI font settings."""

    path: str = "fonts/Roboto-Regular.ttf"
    icon_path: str = "fonts/fa-solid-900.ttf"
    size: int = 18
    icon_advance_scale: float = 1.25
    region_name_size: int = 8

    def resolve_path(self) -> Path:
        """Return an existing font file path, falling back to default."""
        candidate = Path(self.path)
        if not candidate.is_absolute():
            candidate = const.DATA_PATH / candidate
        if candidate.is_file():
            return candidate
        return const.DATA_PATH / "fonts" / "Roboto-Regular.ttf"

    def resolve_icon_path(self) -> Path:
        """Return an existing icon font file path, falling back to default."""
        candidate = Path(self.icon_path)
        if not candidate.is_absolute():
            candidate = const.DATA_PATH / candidate
        if candidate.is_file():
            return candidate
        return const.DATA_PATH / "fonts" / "fa-solid-900.ttf"

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "icon_path": self.icon_path,
            "size": self.size,
            "icon_advance_scale": self.icon_advance_scale,
            "region_name_size": self.region_name_size,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> UIFontConfig:
        out = cls()
        if isinstance(raw_path := data.get("path"), str) and raw_path.strip():
            out.path = raw_path.strip()
        if isinstance(raw_icon := data.get("icon_path"), str) and raw_icon.strip():
            out.icon_path = raw_icon.strip()
        try:
            size = int(data.get("size", out.size))
            if 8 <= size <= 48:
                out.size = size
        except (TypeError, ValueError):
            pass
        out.icon_advance_scale = _positive_float(
            data.get("icon_advance_scale"), out.icon_advance_scale, minimum=0.5
        )
        try:
            region_size = int(data.get("region_name_size", out.region_name_size))
            if 4 <= region_size <= 32:
                out.region_name_size = region_size
        except (TypeError, ValueError):
            pass
        return out


@dataclass(slots=True)
class UISpacingConfig:
    """Customizable ImGui padding, spacing, and chrome bar heights."""

    window_padding: tuple[float, float] = (8.0, 8.0)
    window_min_size: tuple[float, float] = (1.0, 1.0)
    frame_padding: tuple[float, float] = (7.0, 5.0)
    item_spacing: tuple[float, float] = (8.0, 5.0)
    item_inner_spacing: tuple[float, float] = (5.0, 4.0)
    cell_padding: tuple[float, float] = (4.0, 3.0)
    status_bar_height: float = 30.0
    tab_bar_height: float = 34.0
    region_name_padding: float = 1.0

    def to_vec2_dict(self) -> dict[str, tuple[float, float]]:
        return {
            "window_padding": self.window_padding,
            "window_min_size": self.window_min_size,
            "frame_padding": self.frame_padding,
            "item_spacing": self.item_spacing,
            "item_inner_spacing": self.item_inner_spacing,
            "cell_padding": self.cell_padding,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "window_padding": list(self.window_padding),
            "window_min_size": list(self.window_min_size),
            "frame_padding": list(self.frame_padding),
            "item_spacing": list(self.item_spacing),
            "item_inner_spacing": list(self.item_inner_spacing),
            "cell_padding": list(self.cell_padding),
            "status_bar_height": self.status_bar_height,
            "tab_bar_height": self.tab_bar_height,
            "region_name_padding": self.region_name_padding,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> UISpacingConfig:
        out = cls()
        out.window_padding = _vec2_pair(data.get("window_padding"), out.window_padding)
        out.window_min_size = _vec2_pair(
            data.get("window_min_size"), out.window_min_size, minimum=1.0
        )
        out.frame_padding = _vec2_pair(data.get("frame_padding"), out.frame_padding)
        out.item_spacing = _vec2_pair(data.get("item_spacing"), out.item_spacing)
        out.item_inner_spacing = _vec2_pair(
            data.get("item_inner_spacing"), out.item_inner_spacing
        )
        out.cell_padding = _vec2_pair(data.get("cell_padding"), out.cell_padding)
        out.status_bar_height = _positive_float(
            data.get("status_bar_height"), out.status_bar_height, minimum=18.0
        )
        out.tab_bar_height = _positive_float(
            data.get("tab_bar_height"), out.tab_bar_height, minimum=20.0
        )
        out.region_name_padding = _positive_float(
            data.get("region_name_padding"), out.region_name_padding, minimum=0.0
        )
        return out


@dataclass(slots=True)
class UIStyleConfig:
    """Customizable ImGui rounding and border sizes."""

    window_rounding: float = 0.0
    child_rounding: float = 4.0
    frame_rounding: float = 4.0
    popup_rounding: float = 4.0
    scrollbar_rounding: float = 4.0
    grab_rounding: float = 3.0
    tab_rounding: float = 4.0
    tab_bar_overline_size: float = 2.0
    selectable_rounding: float = 4.0
    menu_item_rounding: float = 4.0
    window_border_size: float = 1.0
    frame_border_size: float = 1.0

    def to_float_dict(self) -> dict[str, float]:
        return {
            "window_rounding": self.window_rounding,
            "child_rounding": self.child_rounding,
            "frame_rounding": self.frame_rounding,
            "popup_rounding": self.popup_rounding,
            "scrollbar_rounding": self.scrollbar_rounding,
            "grab_rounding": self.grab_rounding,
            "tab_rounding": self.tab_rounding,
            "tab_bar_overline_size": self.tab_bar_overline_size,
            "selectable_rounding": self.selectable_rounding,
            "menu_item_rounding": self.menu_item_rounding,
            "window_border_size": self.window_border_size,
            "frame_border_size": self.frame_border_size,
        }

    def to_dict(self) -> dict[str, float]:
        return self.to_float_dict()

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> UIStyleConfig:
        out = cls()
        for key in out.to_float_dict():
            if key in data:
                setattr(out, key, _positive_float(data[key], getattr(out, key)))
        return out


@dataclass(slots=True)
class UIConfig:
    """Customizable UI configuration (font, spacing, style, dark/light palettes)."""

    font: UIFontConfig = field(default_factory=UIFontConfig)
    spacing: UISpacingConfig = field(default_factory=UISpacingConfig)
    style: UIStyleConfig = field(default_factory=UIStyleConfig)
    themes: dict[str, dict[str, const.ColorFloat]] = field(
        default_factory=_default_palettes
    )

    def palette(self, theme_name: str) -> dict[str, const.ColorFloat]:
        """Return the active ``dark`` or ``light`` color palette."""
        key = theme_name if theme_name in SUPPORTED_THEMES else "dark"
        return self.themes.get(key, _DEFAULT_PALETTES["dark"])

    def color_float(self, theme_name: str, token: str) -> const.ColorFloat:
        """Return a palette color as normalized 0..1 RGBA."""
        pal = self.palette(theme_name)
        return pal.get(token, _DEFAULT_PALETTES["dark"][token])

    def color_u8(self, theme_name: str, token: str) -> const.ColorU8:
        """Return a palette color as 0..255 RGBA."""
        pal = self.palette(theme_name)
        rgba = pal.get(token, _DEFAULT_PALETTES["dark"][token])
        return const.color_to_u8(rgba)

    def to_dict(self) -> dict[str, Any]:
        return {
            "font": self.font.to_dict(),
            "spacing": self.spacing.to_dict(),
            "style": self.style.to_dict(),
            "themes": {
                name: {
                    token: const.format_hex_color(rgba)
                    for token, rgba in self.palette(name).items()
                }
                for name in SUPPORTED_THEMES
            },
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> UIConfig:
        out = cls()
        if isinstance(raw_font := data.get("font"), dict):
            out.font = UIFontConfig.from_dict(raw_font)
        if isinstance(raw_spacing := data.get("spacing"), dict):
            out.spacing = UISpacingConfig.from_dict(raw_spacing)
        if isinstance(raw_style := data.get("style"), dict):
            out.style = UIStyleConfig.from_dict(raw_style)
        if isinstance(raw_themes := data.get("themes"), dict):
            for name in SUPPORTED_THEMES:
                raw_palette = raw_themes.get(name)
                if not isinstance(raw_palette, dict):
                    continue
                target = out.themes[name]
                for token in target:
                    if token in raw_palette:
                        parsed = const.parse_color(raw_palette[token])
                        if parsed is not None:
                            target[token] = parsed
        return out


@dataclass(slots=True)
class RecentProject:
    """One previously opened project entry.

    Attributes:
        path: Absolute path of the project folder.
        name: Project display name.
        opened_at: Unix timestamp (seconds) of the last open.
    """

    path: str
    name: str
    opened_at: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        """Serialize to the on-disk representation."""
        return {"path": self.path, "name": self.name, "opened_at": self.opened_at}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RecentProject | None:
        """Build from a dict; ``None`` when the entry is unusable."""
        raw_path = data.get("path")
        if not isinstance(raw_path, str) or not raw_path.strip():
            return None
        path = raw_path.strip()
        name = data.get("name")
        if not isinstance(name, str) or not name.strip():
            name = Path(path).name or path
        opened_at = data.get("opened_at", 0.0)
        try:
            opened_at = float(opened_at)
        except (TypeError, ValueError):
            opened_at = 0.0
        return cls(path=path, name=name, opened_at=opened_at)

    @property
    def exists(self) -> bool:
        """True when the project folder still exists on disk."""
        try:
            return Path(self.path).is_dir()
        except OSError:
            return False


@dataclass(slots=True)
class GlobalConfig:
    """Editor-wide configuration.

    Attributes:
        version: Schema version of the file.
        recent_projects: Recently opened projects (newest first).
        last_project: Path of the project opened last time.
        window_width: Saved window width.
        window_height: Saved window height.
        window_maximized: Whether the window was maximized.
        theme: UI color theme (``"dark"`` or ``"light"``).
        exclude_folders: Folder patterns skipped when scanning a
            project. Applies to all projects unless overridden per
            project.
    """

    version: int = const.GLOBAL_CONFIG_VERSION
    recent_projects: list[RecentProject] = field(default_factory=list)
    last_project: str | None = None
    window_width: int = 1280
    window_height: int = 800
    window_maximized: bool = False
    theme: str = "dark"
    exclude_folders: list[str] = field(default_factory=lambda: list(_DEFAULT_EXCLUDES))
    ui: UIConfig = field(default_factory=UIConfig)

    @property
    def is_dark_theme(self) -> bool:
        """Return True when the active theme is dark."""
        return self.theme != "light"

    def touch_project(self, path: str | Path, name: str | None = None) -> None:
        """Record a project as just opened.

        Moves the entry to the front, updates its timestamp, and trims
        the list to :data:`~scripts.constants.MAX_RECENT_PROJECTS`.

        Args:
            path: Project folder path.
            name: Display name (default: folder name).
        """
        resolved = str(Path(path).resolve())
        display = name or Path(resolved).name or resolved
        self.recent_projects = [r for r in self.recent_projects if r.path != resolved]
        self.recent_projects.insert(
            0, RecentProject(path=resolved, name=display, opened_at=time.time())
        )
        del self.recent_projects[const.MAX_RECENT_PROJECTS :]
        self.last_project = resolved

    def remove_project(self, path: str | Path) -> None:
        """Remove one project from the recents list."""
        resolved = str(Path(path).resolve())
        self.recent_projects = [r for r in self.recent_projects if r.path != resolved]
        if self.last_project == resolved:
            self.last_project = None

    def prune_missing(self) -> int:
        """Drop recents whose folders no longer exist.

        Returns:
            The number of dropped entries.
        """
        before = len(self.recent_projects)
        self.recent_projects = [r for r in self.recent_projects if r.exists]
        if self.last_project and not Path(self.last_project).is_dir():
            self.last_project = None
        return before - len(self.recent_projects)

    def valid_last_project(self) -> Path | None:
        """Return the last project path when still valid, else ``None``."""
        if not self.last_project:
            return None
        p = Path(self.last_project)
        return p if p.is_dir() else None

    def to_dict(self) -> dict[str, Any]:
        """Serialize to the on-disk representation."""
        return {
            "version": const.GLOBAL_CONFIG_VERSION,
            "recent_projects": [r.to_dict() for r in self.recent_projects],
            "last_project": self.last_project,
            "window_width": self.window_width,
            "window_height": self.window_height,
            "window_maximized": self.window_maximized,
            "theme": self.theme,
            "exclude_folders": list(self.exclude_folders),
            "ui": self.ui.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GlobalConfig:
        """Build from a dict, tolerating missing or mistyped fields."""
        out = cls()
        try:
            out.version = int(data.get("version", const.GLOBAL_CONFIG_VERSION))
        except (TypeError, ValueError):
            out.version = const.GLOBAL_CONFIG_VERSION

        raw_recents = data.get("recent_projects", [])
        if isinstance(raw_recents, list):
            for item in raw_recents:
                if not isinstance(item, dict):
                    continue
                entry = RecentProject.from_dict(item)
                if entry is not None:
                    out.recent_projects.append(entry)
            del out.recent_projects[const.MAX_RECENT_PROJECTS :]

        last = data.get("last_project")
        out.last_project = last if isinstance(last, str) and last.strip() else None

        if window_height := data.get("window_height"):
            out.window_height = window_height

        if window_width := data.get("window_width"):
            out.window_width = window_width

        if window_maximized := data.get("window_maximized"):
            out.window_maximized = window_maximized

        raw_theme = data.get("theme")
        if raw_theme in ("dark", "light"):
            out.theme = raw_theme

        # A missing field means an old config: keep the default. An
        # explicit empty list is honored (the user disabled all
        # excludes on purpose).
        if "exclude_folders" in data:
            raw_excludes = data.get("exclude_folders")
            if isinstance(raw_excludes, list):
                out.exclude_folders = list(normalize_patterns(raw_excludes))

        if isinstance(raw_ui := data.get("ui"), dict):
            out.ui = UIConfig.from_dict(raw_ui)
        return out
