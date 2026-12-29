from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

EDITOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.core.commands.animation_commands import (  # noqa: E402
    AddClipCommand,
    AddFramesCommand,
    DeleteClipCommand,
    DeleteFrameCommand,
    MoveFrameCommand,
    RenameClipCommand,
    SetClipPropertyCommand,
    SetFramePropertyCommand,
)
from scripts.core.commands.asset_commands import (  # noqa: E402
    SetAssetDisplayNameCommand,
    SetAssetIdCommand,
    SetAssetTypeCommand,
    SetGridCommand,
)
from scripts.core.commands.region_commands import (  # noqa: E402
    MoveRegionCommand,
    RemoveRegionCommand,
    RenameRegionCommand,
    ResizeRegionCommand,
)
from scripts.core.history import History  # noqa: E402
from scripts.core.models.animation_document import (  # noqa: E402
    AnimationClipEntry,
    AnimationDocument,
    AnimationFrameEntry,
)
from scripts.core.models.asset_document import GridParams, ImageDocument  # noqa: E402
from scripts.core.models.document import DocumentKind  # noqa: E402
from scripts.core.models.texture_params import TextureParams  # noqa: E402


@dataclass
class _FakeRegion:
    texture_id: str
    source_rect: tuple[float, float, float, float]


def test_region_commands_coalesce_and_mark_dirty(tmp_path: Path) -> None:
    doc = ImageDocument(
        kind=DocumentKind.IMAGE,
        asset_id="sheet",
        image_path=tmp_path / "sheet.png",
        asset_type="spritesheet",
        texture_property=TextureParams(),
        _regions=[_FakeRegion("r0", (0.0, 0.0, 16.0, 16.0))],
    )
    history = History()

    history.begin_gesture()
    history.execute(
        MoveRegionCommand(doc, 0, (0.0, 0.0, 16.0, 16.0), (4.0, 4.0, 16.0, 16.0))
    )
    history.execute(
        MoveRegionCommand(doc, 0, (4.0, 4.0, 16.0, 16.0), (12.0, 8.0, 16.0, 16.0))
    )
    history.end_gesture()
    assert doc.dirty
    assert doc.regions[0].source_rect == (12.0, 8.0, 16.0, 16.0)
    assert history.undo_count == 1

    history.undo()
    assert doc.regions[0].source_rect == (0.0, 0.0, 16.0, 16.0)

    history.begin_gesture()
    history.execute(
        ResizeRegionCommand(doc, 0, (0.0, 0.0, 16.0, 16.0), (0.0, 0.0, 20.0, 20.0))
    )
    history.execute(
        ResizeRegionCommand(doc, 0, (0.0, 0.0, 20.0, 20.0), (0.0, 0.0, 32.0, 24.0))
    )
    history.end_gesture()
    assert doc.regions[0].source_rect == (0.0, 0.0, 32.0, 24.0)
    history.undo()
    assert doc.regions[0].source_rect == (0.0, 0.0, 16.0, 16.0)

    history.execute(RenameRegionCommand(doc, 0, "r0", "hero_idle"))
    assert doc.regions[0].texture_id == "hero_idle"
    history.undo()
    assert doc.regions[0].texture_id == "r0"

    doc.selected_region = 0
    history.execute(RemoveRegionCommand(doc, 0))
    assert doc.regions == []
    assert doc.selected_region == -1
    history.undo()
    assert len(doc.regions) == 1
    assert doc.selected_region == 0


def test_asset_commands_undo_redo(tmp_path: Path) -> None:
    doc = ImageDocument(
        kind=DocumentKind.IMAGE,
        asset_id="old",
        image_path=tmp_path / "img.png",
        asset_type="image",
        asset_name="Old",
        texture_property=TextureParams(),
    )
    history = History()
    renames: list[tuple[str, str]] = []

    history.execute(SetAssetDisplayNameCommand(doc, "Old", "New"))
    assert doc.asset_name == "New"
    history.undo()
    assert doc.asset_name == "Old"

    history.execute(SetAssetTypeCommand(doc, "image", "spritesheet"))
    assert doc.is_spritesheet
    history.undo()
    assert not doc.is_spritesheet

    old_grid = doc.grid
    new_grid = old_grid.with_updates(cell_width=32, cell_height=32, snap=False)
    history.execute(SetGridCommand(doc, old_grid, new_grid))
    assert doc.grid.cell_width == 32
    assert doc.grid.snap is False
    history.undo()
    assert doc.grid == GridParams()

    history.execute(
        SetAssetIdCommand(doc, "old", "new", lambda a, b: renames.append((a, b)))
    )
    assert doc.asset_id == "new"
    history.undo()
    assert doc.asset_id == "old"
    assert renames == [("old", "new"), ("new", "old")]


def test_animation_commands_coalesce_speed_and_frame_rect() -> None:
    doc = AnimationDocument(
        kind=DocumentKind.ANIMATION,
        clips={
            "idle": AnimationClipEntry(
                name="idle",
                speed=1.0,
                frames=[
                    AnimationFrameEntry("a", source_rect=(0, 0, 16, 16)),
                    AnimationFrameEntry("b"),
                ],
            )
        },
        active_clip_name="idle",
        selected_frame_index=0,
    )
    history = History()

    history.begin_gesture()
    history.execute(SetClipPropertyCommand(doc, "idle", "speed", 1.0, 1.5))
    history.execute(SetClipPropertyCommand(doc, "idle", "speed", 1.5, 2.5))
    history.end_gesture()
    assert doc.clips["idle"].speed == 2.5
    assert history.undo_count == 1
    history.undo()
    assert doc.clips["idle"].speed == 1.0

    history.begin_gesture()
    history.execute(
        SetFramePropertyCommand(
            doc, "idle", 0, "source_rect", (0, 0, 16, 16), (2, 0, 16, 16)
        )
    )
    history.execute(
        SetFramePropertyCommand(
            doc, "idle", 0, "source_rect", (2, 0, 16, 16), (8, 4, 24, 24)
        )
    )
    history.end_gesture()
    assert doc.clips["idle"].frames[0].source_rect == (8, 4, 24, 24)
    history.undo()
    assert doc.clips["idle"].frames[0].source_rect == (0, 0, 16, 16)

    history.execute(AddClipCommand(doc, "walk"))
    assert "walk" in doc.clips
    history.execute(RenameClipCommand(doc, "walk", "run"))
    assert "run" in doc.clips
    history.execute(AddFramesCommand(doc, "run", ["r0", "r1"]))
    assert len(doc.clips["run"].frames) == 2
    history.execute(MoveFrameCommand(doc, "run", 0, 1))
    assert [f.asset_id for f in doc.clips["run"].frames] == ["r1", "r0"]
    history.execute(DeleteFrameCommand(doc, "run", 0))
    assert [f.asset_id for f in doc.clips["run"].frames] == ["r0"]
    history.undo()
    assert [f.asset_id for f in doc.clips["run"].frames] == ["r1", "r0"]
    history.execute(DeleteClipCommand(doc, "run"))
    assert "run" not in doc.clips
    history.undo()
    assert "run" in doc.clips
