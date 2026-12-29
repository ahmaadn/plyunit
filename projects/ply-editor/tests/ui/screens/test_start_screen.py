"""Flow-oriented unit tests for StartScreen."""

from __future__ import annotations

import sys
import time
from pathlib import Path
from unittest.mock import patch

from imgui_bundle import imgui

EDITOR_ROOT = Path(__file__).resolve().parents[3]
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

import plyunit  # noqa: E402
from scripts.core import events  # noqa: E402
from scripts.services.project import ProjectService  # noqa: E402
from scripts.ui.screens.start_screen import StartScreen, _format_age  # noqa: E402


def _new_ctx():
    ctx = imgui.create_context()
    io = imgui.get_io()
    io.display_size = imgui.ImVec2(1280.0, 720.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
    io.fonts.add_font_default()
    return ctx


def _draw(screen: StartScreen) -> None:
    imgui.new_frame()
    screen.draw()
    imgui.render()


def test_format_age_buckets() -> None:
    now = time.time()
    assert _format_age(0) == ""
    assert _format_age(-5) == ""
    assert _format_age(now - 10) == "recently"
    assert "minutes ago" in _format_age(now - 300)
    assert "hours ago" in _format_age(now - 7200)
    assert "days ago" in _format_age(now - 172800)


def test_start_screen_empty_and_actions(tmp_path: Path) -> None:
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    bus = plyunit.EventBus()
    emitted: list[tuple[str, dict[str, object]]] = []
    bus.subscribe(events.APP_OPEN_FOLDER_PROJECT, lambda **kw: emitted.append((events.APP_OPEN_FOLDER_PROJECT, kw)))
    bus.subscribe(events.APP_TOGGLE_THEME, lambda **kw: emitted.append((events.APP_TOGGLE_THEME, kw)))
    screen = StartScreen(proj, bus)

    ctx = _new_ctx()
    try:
        screen.error = "Previous error"
        _draw(screen)

        with (
            patch("scripts.ui.screens.start_screen.widgets.icon_button", return_value=True),
            patch("scripts.ui.screens.start_screen.widgets.theme_toggle", return_value=True),
        ):
            _draw(screen)
        names = [name for name, _ in emitted]
        assert events.APP_OPEN_FOLDER_PROJECT in names
        assert events.APP_TOGGLE_THEME in names
    finally:
        imgui.destroy_context(ctx)


def test_start_screen_recents_open_missing_and_remove(tmp_path: Path) -> None:
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    valid_dir = tmp_path / "my_game"
    valid_dir.mkdir()
    missing_dir = tmp_path / "gone_game"

    proj.global_.touch_project(valid_dir)
    proj.global_.touch_project(missing_dir)

    bus = plyunit.EventBus()
    opened_paths: list[str] = []
    bus.subscribe(events.APP_OPEN_PROJECT_BY_PATH, lambda path: opened_paths.append(path))
    screen = StartScreen(proj, bus)

    real_selectable = imgui.selectable

    def _select_matching(needle: str):
        def _fn(lbl: str, sel: bool = False, flags: int = 0):
            real_selectable(lbl, sel, flags)
            return (needle in lbl, False)
        return _fn

    ctx = _new_ctx()
    try:
        # Click valid recent entry
        with patch(
            "scripts.ui.screens.start_screen.imgui.selectable",
            side_effect=_select_matching("my_game"),
        ):
            _draw(screen)
        assert opened_paths == [str(valid_dir)]

        # Click missing recent entry sets error string
        with patch(
            "scripts.ui.screens.start_screen.imgui.selectable",
            side_effect=_select_matching("gone_game"),
        ):
            _draw(screen)
        assert str(missing_dir) in screen.error

        # Click X remove button removes entry after draw loop
        count_before = len(proj.global_.recent_projects)
        real_small_button = imgui.small_button

        def _click_remove(lbl: str) -> bool:
            real_small_button(lbl)
            return lbl == "X##remove0"

        with patch(
            "scripts.ui.screens.start_screen.imgui.small_button",
            side_effect=_click_remove,
        ):
            _draw(screen)
        assert len(proj.global_.recent_projects) == count_before - 1
    finally:
        imgui.destroy_context(ctx)
