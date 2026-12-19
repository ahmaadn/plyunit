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
from scripts.services.history_service import HistoryService  # noqa: E402
from scripts.services.project_service import ProjectService  # noqa: E402
from scripts.services.scene_gateway import SceneGateway  # noqa: E402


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
    history = HistoryService(SceneGateway(), project=project)

    assert not doc.dirty
    assert not project.dirty

    history.execute(
        MoveRegionCommand(doc, 0, (0.0, 0.0, 16.0, 16.0), (10.0, 12.0, 16.0, 16.0))
    )
    assert doc.dirty
    assert project.dirty
