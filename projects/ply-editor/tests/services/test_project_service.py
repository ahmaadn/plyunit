from __future__ import annotations

import sys
from pathlib import Path

EDITOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.core.commands.region_commands import MoveRegionCommand  # noqa: E402
from scripts.core.models.asset_document import ImageDocument  # noqa: E402
from scripts.core.models.document import DocumentKind  # noqa: E402
from scripts.core.models.texture_params import TextureParams  # noqa: E402
from scripts.services.history import HistoryService  # noqa: E402
from scripts.services.project import ProjectService  # noqa: E402


def test_project_service_isolates_global_config_path(tmp_path: Path) -> None:
    cfg_path = tmp_path / "custom_settings.json"
    svc = ProjectService(global_config_path=cfg_path)
    proj = tmp_path / "game"
    proj.mkdir()

    svc.open_project(proj)
    svc.save()

    assert cfg_path.is_file()
    assert svc.global_config_path == cfg_path
    assert svc.dirty is False


def test_history_service_marks_project_and_document_dirty(tmp_path: Path) -> None:
    from dataclasses import dataclass

    @dataclass
    class _R:
        texture_id: str = "r0"
        source_rect: tuple[float, float, float, float] = (0.0, 0.0, 16.0, 16.0)

    project = ProjectService(global_config_path=tmp_path / "settings.json")
    doc = ImageDocument(
        kind=DocumentKind.IMAGE,
        asset_id="sheet",
        image_path=tmp_path / "sheet.png",
        asset_type="spritesheet",
        texture_property=TextureParams(),
        _regions=[_R()],
    )
    project.workspace.add(doc)
    history = HistoryService(project=project)

    assert not doc.dirty
    assert not project.dirty

    history.execute(
        MoveRegionCommand(doc, 0, (0.0, 0.0, 16.0, 16.0), (10.0, 12.0, 16.0, 16.0))
    )
    assert doc.dirty
    assert project.dirty


def test_project_auto_clear_empty_chunks_persistence_and_backward_compat(
    tmp_path: Path,
) -> None:
    import json

    from scripts.core import limits

    global_cfg = tmp_path / "settings.json"
    proj_a = tmp_path / "proj_a"
    proj_b = tmp_path / "proj_b"
    proj_legacy = tmp_path / "proj_legacy"
    proj_a.mkdir()
    proj_b.mkdir()
    proj_legacy.mkdir()

    # Project A enables auto_clear_empty_chunks
    svc_a = ProjectService(global_config_path=global_cfg)
    svc_a.open_project(proj_a)
    assert svc_a.project.auto_clear_empty_chunks is False
    svc_a.project.auto_clear_empty_chunks = True
    assert svc_a.save_project_config() is True

    # Project B keeps auto_clear_empty_chunks disabled
    svc_b = ProjectService(global_config_path=global_cfg)
    svc_b.open_project(proj_b)
    assert svc_b.project.auto_clear_empty_chunks is False
    assert svc_b.save_project_config() is True

    # Re-open both projects independently and confirm persisted values
    reopen_a = ProjectService(global_config_path=global_cfg)
    reopen_a.open_project(proj_a)
    assert reopen_a.project.auto_clear_empty_chunks is True

    reopen_b = ProjectService(global_config_path=global_cfg)
    reopen_b.open_project(proj_b)
    assert reopen_b.project.auto_clear_empty_chunks is False

    # Backward compatibility: legacy project.json missing the new key
    legacy_dir = proj_legacy / limits.PROJECT_DIR_NAME
    legacy_dir.mkdir()
    (legacy_dir / limits.PROJECT_CONFIG_NAME).write_text(
        json.dumps({"version": limits.PROJECT_CONFIG_VERSION, "name": "Legacy"}),
        encoding="utf-8",
    )
    reopen_legacy = ProjectService(global_config_path=global_cfg)
    reopen_legacy.open_project(proj_legacy)
    assert reopen_legacy.project.name == "Legacy"
    assert reopen_legacy.project.auto_clear_empty_chunks is False


def test_project_config_resolve_assets_dir_and_settings_apply(
    tmp_path: Path,
) -> None:
    import plyunit
    from scripts.core.models.project import ProjectConfig, normalize_assets_root
    from tests.conftest import make_editor_screen

    proj = tmp_path / "game"
    proj.mkdir()

    cfg = ProjectConfig(name="game")
    assert cfg.assets_root == "/data"
    assert cfg.resolve_assets_dir(proj) == (proj / "data").resolve()

    cfg.assets_root = "assets\\sprites/"
    assert cfg.resolve_assets_dir(proj) == (proj / "assets" / "sprites").resolve()

    cfg.assets_root = "/"
    assert cfg.resolve_assets_dir(proj) == proj.resolve()

    assert normalize_assets_root("", proj) == "/data"
    assert normalize_assets_root("assets\\sprites/", proj) == "/assets/sprites"
    assert normalize_assets_root("/", proj) == "/"
    assert normalize_assets_root("../outside", proj) is None

    project = ProjectService(global_config_path=tmp_path / "settings.json")
    project.open_project(proj, initial_assets_root="/assets")
    assert project.project.assets_root == "/assets"

    screen = make_editor_screen(project, plyunit.EventBus())
    screen.settings_panel.apply_assets_root("assets/sprites")
    assert project.project.assets_root == "/assets/sprites"

    screen.settings_panel.apply_assets_root("")
    assert project.project.assets_root == "/data"

    screen.settings_panel.apply_assets_root("/")
    assert project.project.assets_root == "/"

    screen.settings_panel.apply_assets_root("../outside")
    assert project.project.assets_root == "/"
    assert screen.settings_panel._assets_root_buf == "/"

