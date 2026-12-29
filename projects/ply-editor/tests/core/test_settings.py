"""Flow-oriented tests for editor GlobalConfig, UIConfig, and RecentProject."""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.core import limits
from scripts.core.models.settings import (
    GlobalConfig,
    RecentProject,
    UIConfig,
    UIFontConfig,
    UISpacingConfig,
    UIStyleConfig,
)


def test_ui_font_config_resolve_and_roundtrip(tmp_path: Path) -> None:
    fonts_dir = tmp_path / "fonts"
    fonts_dir.mkdir()
    custom_font = fonts_dir / "Custom.ttf"
    custom_font.write_bytes(b"")
    custom_icon = fonts_dir / "Icons.ttf"
    custom_icon.write_bytes(b"")

    cfg = UIFontConfig(path="fonts/Custom.ttf", icon_path="fonts/Icons.ttf", size=20)
    assert cfg.resolve_path(tmp_path) == custom_font
    assert cfg.resolve_icon_path(tmp_path) == custom_icon

    missing = UIFontConfig(path="fonts/Missing.ttf", icon_path="fonts/NoIcon.ttf")
    assert missing.resolve_path(tmp_path) == fonts_dir / "Roboto-Regular.ttf"
    assert missing.resolve_icon_path(tmp_path) == fonts_dir / "fa-solid-900.ttf"

    raw = cfg.to_dict()
    reloaded = UIFontConfig.from_dict(raw)
    assert reloaded == cfg

    # Out-of-range and invalid values keep defaults
    bad = UIFontConfig.from_dict(
        {
            "path": "   ",
            "icon_path": 123,
            "size": 100,
            "icon_advance_scale": "bad",
            "region_name_size": "bad",
        }
    )
    assert bad == UIFontConfig()

    bad_type = UIFontConfig.from_dict({"size": "oops", "icon_advance_scale": []})
    assert bad_type.size == 18
    assert bad_type.icon_advance_scale == 1.25


def test_ui_spacing_and_style_roundtrip_and_clamping() -> None:
    spacing = UISpacingConfig.from_dict(
        {
            "window_padding": [12, 10],
            "window_min_size": [0, -5],  # below minimum 1.0 -> default
            "frame_padding": "bad",
            "status_bar_height": 10.0,  # below min 18.0 -> default
            "tab_bar_height": 40.0,
            "region_name_padding": 2.5,
        }
    )
    assert spacing.window_padding == (12.0, 10.0)
    assert spacing.window_min_size == (1.0, 1.0)
    assert spacing.frame_padding == (7.0, 5.0)
    assert spacing.status_bar_height == 30.0
    assert spacing.tab_bar_height == 40.0
    assert spacing.region_name_padding == 2.5
    assert "window_padding" in spacing.to_vec2_dict()
    assert UISpacingConfig.from_dict(spacing.to_dict()) == spacing

    style = UIStyleConfig.from_dict({"window_rounding": 6.0, "frame_rounding": -2.0})
    assert style.window_rounding == 6.0
    assert style.frame_rounding == 4.0
    assert UIStyleConfig.from_dict(style.to_dict()) == style


def test_ui_config_palettes_colors_and_roundtrip() -> None:
    cfg = UIConfig()
    # Unknown theme falls back to dark
    assert cfg.palette("solarized") == cfg.palette("dark")
    r, g, b, a = cfg.color_float("light", "accent")
    assert 0.0 <= r <= 1.0 and 0.0 <= g <= 1.0 and 0.0 <= b <= 1.0 and a == 1.0
    u8 = cfg.color_u8("dark", "bg")
    assert len(u8) == 4 and all(0 <= c <= 255 for c in u8)

    with pytest.raises(KeyError):
        cfg.color_float("dark", "nonexistent_token")

    data = cfg.to_dict()
    data["themes"]["dark"]["accent"] = "#ff0080ff"
    data["themes"]["dark"]["bg"] = "not-a-color"
    data["themes"]["light"] = "not-a-dict"
    reloaded = UIConfig.from_dict(data)
    assert reloaded.color_u8("dark", "accent") == (255, 0, 128, 255)
    assert reloaded.color_float("dark", "bg") == cfg.color_float("dark", "bg")


def test_recent_project_serialization_and_exists(tmp_path: Path) -> None:
    assert RecentProject.from_dict({}) is None
    assert RecentProject.from_dict({"path": "   "}) is None

    proj_dir = tmp_path / "my_game"
    proj_dir.mkdir()
    entry = RecentProject.from_dict(
        {"path": str(proj_dir), "name": "", "opened_at": "bad"}
    )
    assert entry is not None
    assert entry.name == "my_game"
    assert entry.opened_at == 0.0
    assert entry.exists is True
    assert RecentProject.from_dict(entry.to_dict()) == entry

    missing = RecentProject(path=str(tmp_path / "gone"), name="gone")
    assert missing.exists is False


def test_global_config_recent_projects_prune_and_roundtrip(tmp_path: Path) -> None:
    cfg = GlobalConfig()
    assert cfg.is_dark_theme is True
    assert cfg.valid_last_project() is None

    # Create MAX_RECENT_PROJECTS + 2 directories to verify cap
    dirs: list[Path] = []
    for i in range(limits.MAX_RECENT_PROJECTS + 2):
        d = tmp_path / f"proj_{i}"
        d.mkdir()
        dirs.append(d)
        cfg.touch_project(d)

    assert len(cfg.recent_projects) == limits.MAX_RECENT_PROJECTS
    assert cfg.last_project == str(dirs[-1].resolve())
    assert cfg.valid_last_project() == dirs[-1].resolve()

    # Re-touching an older project moves it to index 0 without duplicating
    cfg.touch_project(dirs[5], name="Renamed")
    assert cfg.recent_projects[0].name == "Renamed"
    assert len(cfg.recent_projects) == limits.MAX_RECENT_PROJECTS

    cfg.remove_project(dirs[5])
    assert cfg.last_project is None
    assert all(r.name != "Renamed" for r in cfg.recent_projects)

    # Prune missing directories
    gone = tmp_path / "deleted_proj"
    cfg.recent_projects.append(RecentProject(path=str(gone), name="deleted"))
    cfg.last_project = str(gone)
    pruned = cfg.prune_missing()
    assert pruned == 1
    assert cfg.last_project is None

    # Roundtrip serialization
    cfg.theme = "light"
    assert cfg.is_dark_theme is False
    cfg.window_width = 1600
    cfg.window_height = 900
    cfg.window_maximized = True
    cfg.exclude_folders = ["dist", "build"]

    raw = cfg.to_dict()
    reloaded = GlobalConfig.from_dict(raw)
    assert reloaded.theme == "light"
    assert reloaded.window_width == 1600
    assert reloaded.window_height == 900
    assert reloaded.window_maximized is True
    assert reloaded.exclude_folders == ["dist", "build"]

    # Malformed fields fall back cleanly where validated
    malformed = GlobalConfig.from_dict(
        {
            "version": "bad",
            "recent_projects": ["skip", {"path": ""}],
            "last_project": "   ",
            "theme": "pink",
            "exclude_folders": ["  ./node_modules/ ", "node_modules", "dist"],
        }
    )
    assert malformed.version == limits.GLOBAL_CONFIG_VERSION
    assert malformed.recent_projects == []
    assert malformed.last_project is None
    assert malformed.theme == "dark"
    assert malformed.exclude_folders == ["node_modules", "dist"]
