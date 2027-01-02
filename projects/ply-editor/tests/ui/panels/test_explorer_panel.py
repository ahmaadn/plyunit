"""Flow-oriented unit tests for ExplorerPanel."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from imgui_bundle import imgui

EDITOR_ROOT = Path(__file__).resolve().parents[3]
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

import plyunit  # noqa: E402
from scripts.core import events  # noqa: E402
from scripts.core.models.file_tree_types import FileEntry, FileKind  # noqa: E402
from scripts.core.models.scan_types import ScanEntry, ScanResult  # noqa: E402
from scripts.core.models.workspace import ProjectLoadPhase  # noqa: E402
from scripts.services.project import ProjectService  # noqa: E402
from scripts.ui.panels.explorer import ExplorerPanel  # noqa: E402
from scripts.utils.file_tree import FileTree  # noqa: E402


def _new_ctx():
    ctx = imgui.create_context()
    io = imgui.get_io()
    io.display_size = imgui.ImVec2(400.0, 600.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
    io.fonts.add_font_default()
    return ctx


def _build_project_tree(root: Path) -> FileTree:
    (root / "assets").mkdir(parents=True, exist_ok=True)
    (root / "assets" / "hero.png").write_bytes(b"png")
    (root / "assets" / "hero.json").write_text("{}", encoding="utf-8")
    (root / "maps").mkdir(parents=True, exist_ok=True)
    (root / "maps" / "level1.map.json").write_text("{}", encoding="utf-8")
    (root / "anims").mkdir(parents=True, exist_ok=True)
    (root / "anims" / "walk.anim.json").write_text("{}", encoding="utf-8")
    (root / "notes.txt").write_text("hi", encoding="utf-8")
    result = ScanResult(
        directories=["assets", "maps", "anims"],
        images=[ScanEntry(path=root / "assets" / "hero.png", relative="assets/hero.png", suffix=".png")],
        image_configs=[ScanEntry(path=root / "assets" / "hero.json", relative="assets/hero.json", suffix=".json")],
        maps=[ScanEntry(path=root / "maps" / "level1.map.json", relative="maps/level1.map.json", suffix=".json")],
        animations=[ScanEntry(path=root / "anims" / "walk.anim.json", relative="anims/walk.anim.json", suffix=".json")],
        other=[ScanEntry(path=root / "notes.txt", relative="notes.txt", suffix=".txt")],
    )
    ft = FileTree()
    ft.build(root, result, resolve_asset_id=lambda e: Path(e.relative).stem)
    return ft


def _draw(panel: ExplorerPanel) -> None:
    imgui.new_frame()
    imgui.begin("explorer_test")
    panel.draw()
    imgui.end()
    imgui.render()


def test_draw_before_sync_project_is_safe_noop(tmp_path: Path) -> None:
    """draw() before sync_project() renders empty state without crashing."""
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    panel = ExplorerPanel(proj, plyunit.EventBus())
    ctx = _new_ctx()
    try:
        _draw(panel)
    finally:
        imgui.destroy_context(ctx)


def test_explorer_scanning_and_empty_states(tmp_path: Path) -> None:
    proj_dir = tmp_path / "proj"
    proj_dir.mkdir()
    ft = _build_project_tree(proj_dir)

    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    bus = plyunit.EventBus()
    emitted: list[str] = []
    bus.subscribe(events.ASSET_OPEN_REQUESTED, lambda *_a: emitted.append("open"))
    panel = ExplorerPanel(proj, bus)
    panel.sync_project(FileTree())

    ctx = _new_ctx()
    try:
        # Empty tree
        _draw(panel)

        # Stage 1: SCANNING (skeleton shimmer rows)
        proj.workspace.begin_scan()
        proj.workspace.load_scanned_files = 42
        _draw(panel)

        # Stage 2: LOADING_ASSETS (real tree visible, disabled/non-interactive)
        panel.sync_project(ft)
        proj.workspace.begin_asset_load(10)
        proj.workspace.load_done = 4
        with patch(
            "scripts.ui.panels.explorer.imgui.selectable",
            return_value=(True, True),
        ):
            _draw(panel)
        assert emitted == []

        # FAILED state renders error and leaves Refresh usable
        proj.workspace.fail_load("boom")
        _draw(panel)

        proj.workspace.finish_load()
        _draw(panel)
    finally:
        imgui.destroy_context(ctx)


def test_explorer_tree_toolbar_search_filter_and_activation(tmp_path: Path) -> None:
    proj_dir = tmp_path / "proj"
    proj_dir.mkdir()
    ft = _build_project_tree(proj_dir)

    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    proj.open_project(proj_dir)
    bus = plyunit.EventBus()
    emitted: list[tuple[str, object]] = []
    for ev in (
        events.APP_REFRESH_ASSETS,
        events.MAP_OPEN_REQUESTED,
        events.ANIMATION_OPEN_REQUESTED,
        events.ASSET_OPEN_REQUESTED,
        events.EXPLORER_REVEAL_REQUESTED,
        events.APP_NEW_MAP,
        events.APP_NEW_ANIMATION,
        events.EXPLORER_DELETE_MAP_REQUESTED,
    ):
        bus.subscribe(ev, lambda *a, _ev=ev: emitted.append((_ev, a[0] if a else None)))

    panel = ExplorerPanel(proj, bus)
    panel.sync_project(ft)

    ctx = _new_ctx()
    try:
        # Initial render syncs relevant_only from editor config
        _draw(panel)
        assert panel._synced_root == proj.project_root

        # Refresh icon button publishes APP_REFRESH_ASSETS
        with patch(
            "scripts.ui.panels.explorer.widgets.icon_button",
            return_value=True,
        ):
            _draw(panel)
        assert (events.APP_REFRESH_ASSETS, None) in emitted

        # Toggle 'Editor files only' checkbox updates editor config
        with patch(
            "scripts.ui.panels.explorer.imgui.checkbox",
            return_value=(True, True),
        ):
            _draw(panel)
        assert panel.relevant_only is True
        assert proj.editor.explorer_relevant_only is True

        # Search matching files & no matches
        panel.search = "hero"
        _draw(panel)
        panel.search = "zzzz_nope"
        _draw(panel)
        panel.search = ""

        # Direct _activate routes by FileKind
        map_entry = FileEntry(
            name="level1.map.json",
            path=proj_dir / "maps" / "level1.map.json",
            relative="maps/level1.map.json",
            suffix=".json",
            kind=FileKind.MAP,
        )
        anim_entry = FileEntry(
            name="walk.anim.json",
            path=proj_dir / "anims" / "walk.anim.json",
            relative="anims/walk.anim.json",
            suffix=".json",
            kind=FileKind.ANIMATION,
        )
        img_entry = FileEntry(
            name="hero.png",
            path=proj_dir / "assets" / "hero.png",
            relative="assets/hero.png",
            suffix=".png",
            kind=FileKind.IMAGE,
            asset_id="hero",
        )
        panel._activate(map_entry)
        panel._activate(anim_entry)
        panel._activate(img_entry)
        assert (events.MAP_OPEN_REQUESTED, map_entry.path) in emitted
        assert (events.ANIMATION_OPEN_REQUESTED, anim_entry.path) in emitted
        assert (events.ASSET_OPEN_REQUESTED, "hero") in emitted

        # Clicking selectable row triggers selection and activation
        panel.relevant_only = False
        panel.search = "level1"
        with patch(
            "scripts.ui.panels.explorer.imgui.selectable",
            return_value=(True, True),
        ):
            _draw(panel)
        assert panel.selected is not None and "level1" in panel.selected

        # Search input change updates panel.search
        with patch(
            "scripts.ui.panels.explorer.widgets.search_input",
            return_value=(True, "notes"),
        ):
            _draw(panel)
        assert panel.search == "notes"

        # Directory open toggle when tree node opens
        panel.search = ""
        first_dir = next(iter(ft.root.children.values()))
        first_dir.is_open = False
        imgui.new_frame()
        imgui.begin("dir_open_test")
        imgui.set_next_item_open(True, imgui.Cond_.always)
        panel._draw_dir(first_dir)
        imgui.end()
        imgui.render()
        assert first_dir.is_open is True
    finally:
        imgui.destroy_context(ctx)
