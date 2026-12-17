from __future__ import annotations

import sys
from pathlib import Path

import pytest

EDITOR_ROOT = Path(__file__).resolve().parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

import plyunit  # noqa: E402
from scripts import constants as const  # noqa: E402
from scripts.app.context import Context, ProjectError  # noqa: E402
from scripts.core.exclude import ExcludeRules  # noqa: E402
from scripts.services.file_tree import FileKind, FileTree  # noqa: E402
from scripts.services.scan import scan_project  # noqa: E402
from scripts.state.document import CameraState, Document, DocumentKind  # noqa: E402
from scripts.state.settings import GlobalConfig  # noqa: E402
from scripts.ui.panel import Panel  # noqa: E402


class _FakeDoc(Document):
    def __init__(self, path: Path | None = None) -> None:
        super().__init__(kind=DocumentKind.IMAGE)
        self._path = path

    @property
    def path(self) -> Path | None:
        return self._path

    @property
    def title(self) -> str:
        return "fake"

    def save(self, path: Path | None = None) -> Path:
        return path or self._path or Path("fake")


def test_context_open_save_close_uses_ply_editor_dir(tmp_path: Path) -> None:
    ctx = Context()
    global_cfg_path = tmp_path / "global_settings.json"

    project_dir_path = tmp_path / "my_game"
    project_dir_path.mkdir()

    created = ctx.open_project(project_dir_path)
    assert created is True
    assert ctx.project_active is True
    assert ctx.project_dir == project_dir_path.resolve() / ".ply-editor"
    assert (ctx.project_dir / "project.json").is_file()
    assert (ctx.project_dir / "editor.json").is_file()

    # Second open should report created=False
    ctx2 = Context()
    assert ctx2.open_project(project_dir_path) is False

    # Sync active document camera on save
    doc = _FakeDoc(project_dir_path / "hero.png")
    doc.camera = CameraState(x=12.5, y=-4.0, zoom=3.0)
    ctx.workspace.add(doc)
    ctx.save_global_config(global_cfg_path)
    ctx.save_project_config()
    ctx.save_editor_config()

    ctx.close_project()
    assert not ctx.project_active
    assert ctx.global_.last_project is None


def test_context_open_missing_folder_raises(tmp_path: Path) -> None:
    ctx = Context()
    with pytest.raises(ProjectError):
        ctx.open_project(tmp_path / "does_not_exist")


def test_scan_and_file_tree_with_explicit_resolver(tmp_path: Path) -> None:
    assets_dir = tmp_path / "assets"
    assets_dir.mkdir()
    (assets_dir / "player.png").write_bytes(b"png")
    (assets_dir / "notes.txt").write_text("hello", encoding="utf-8")

    result = scan_project(tmp_path, ExcludeRules())
    assert len(result.images) == 1
    assert len(result.other) == 1

    tree = FileTree()
    count = tree.build(
        tmp_path,
        result,
        resolve_asset_id=lambda entry: "asset:player"
        if entry.relative == "assets/player.png"
        else None,
    )
    assert count == 2
    player_entry = tree.get("assets/player.png")
    assert player_entry is not None
    assert player_entry.kind is FileKind.IMAGE
    assert player_entry.asset_id == "asset:player"


def test_workspace_consume_forced_tab() -> None:
    ctx = Context()
    ctx.workspace.select_tab_externally(2)
    assert ctx.workspace.consume_forced_tab() == 2
    assert ctx.workspace.consume_forced_tab() is None


def test_panel_constructible_with_explicit_ctx_and_bus() -> None:
    class _DummyPanel(Panel):
        def draw(self) -> str:
            return "ok"

    ctx = Context()
    bus = plyunit.EventBus()
    panel = _DummyPanel(ctx, bus)
    assert panel.ctx is ctx
    assert panel.bus is bus
    assert panel.draw() == "ok"


def test_global_config_ui_customization_roundtrip_and_fallback() -> None:
    cfg = GlobalConfig.from_dict(
        {
            "theme": "light",
            "ui": {
                "font": {"size": 20, "path": "fonts/missing.ttf"},
                "spacing": {"window_padding": [12, 10], "status_bar_height": 32},
                "style": {"frame_rounding": 6.0},
                "themes": {
                    "dark": {"accent": "#FF8800"},
                    "light": {"bg": [240, 240, 245, 255]},
                    "sepia": {"bg": "#704214"},
                },
            },
        }
    )

    defaults = GlobalConfig()
    assert cfg.theme == "light"
    assert cfg.ui.font.size == 20
    assert cfg.ui.font.resolve_path() == const.DATA_PATH / "fonts" / "Roboto-Regular.ttf"
    assert cfg.ui.spacing.window_padding == (12.0, 10.0)
    assert cfg.ui.spacing.status_bar_height == 32.0
    assert cfg.ui.style.frame_rounding == 6.0

    # Only dark and light are supported; partial overrides preserve other tokens.
    assert set(cfg.ui.themes) == {"dark", "light"}
    assert cfg.ui.color_u8("dark", "accent") == (255, 136, 0, 255)
    assert cfg.ui.color_u8("dark", "bg") == defaults.ui.color_u8("dark", "bg")
    assert cfg.ui.color_u8("light", "bg") == (240, 240, 245, 255)

    serialized = cfg.to_dict()
    assert serialized["ui"]["themes"]["dark"]["accent"] == "#FF8800"
    assert set(serialized["ui"]["themes"]) == {"dark", "light"}
