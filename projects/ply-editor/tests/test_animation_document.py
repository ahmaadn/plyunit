from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

EDITOR_ROOT = Path(__file__).resolve().parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

import plyunit  # noqa: E402
from scripts.core.models.animation_document import (  # noqa: E402
    AnimationClipEntry,
    AnimationDocument,
    AnimationFrameEntry,
    effective_frame_duration,
    effective_source_rect,
)
from scripts.core.models.scan_types import JSON_KIND_ANIMATION  # noqa: E402
from scripts.services.scan_service import classify_json  # noqa: E402


def test_animation_document_json_roundtrip_and_inheritance(tmp_path: Path) -> None:
    doc = AnimationDocument(
        kind=AnimationDocument.new_empty().kind,
        file_path=tmp_path / "animations.json",
        group="hero",
        clips={
            "run": AnimationClipEntry(
                name="run",
                loop=True,
                speed=1.5,
                paused=True,
                default_duration=0.12,
                default_source_rect=(0, 0, 32, 32),
                frames=[
                    AnimationFrameEntry(asset_id="hero_0"),
                    AnimationFrameEntry(
                        asset_id="hero_1",
                        duration=0.25,
                        source_rect=(32, 0, 32, 32),
                    ),
                ],
            )
        },
    )

    saved = doc.save()
    assert not doc.dirty
    raw = json.loads(saved.read_text(encoding="utf-8"))

    assert list(raw.keys()) == ["group", "animations"]
    assert classify_json(saved) == JSON_KIND_ANIMATION

    frames = raw["animations"]["run"]["frames"]
    assert "duration" not in frames[0]
    assert "source_rect" not in frames[0]
    assert frames[1]["duration"] == 0.25
    assert frames[1]["source_rect"] == [32, 0, 32, 32]

    reloaded = AnimationDocument.load_from_file(saved)
    assert reloaded.group == "hero"
    clip = reloaded.clips["run"]
    assert clip.loop is True
    assert clip.speed == 1.5
    assert clip.paused is True
    assert clip.default_duration == 0.12
    assert clip.default_source_rect == (0, 0, 32, 32)
    assert clip.frames[0].duration is None
    assert clip.frames[0].source_rect is None
    assert effective_frame_duration(clip, clip.frames[0]) == 0.12
    assert effective_source_rect(clip, clip.frames[0]) == (0, 0, 32, 32)
    assert effective_frame_duration(clip, clip.frames[1]) == 0.25
    assert effective_source_rect(clip, clip.frames[1]) == (32, 0, 32, 32)

    runtime = plyunit.Animations()
    runtime.load_animation(raw)
    rt_clip = runtime.get_clip("run")
    assert rt_clip.paused is True
    assert rt_clip.loop is True
    assert rt_clip.speed == 1.5
    assert runtime.is_clip_in_group("run", "hero")
    assert rt_clip.frames[0].duration == 0.12
    assert rt_clip.frames[0].source_rect == [0, 0, 32, 32]
    assert rt_clip.frames[1].duration == 0.25
    assert rt_clip.frames[1].source_rect == [32, 0, 32, 32]


def test_animation_document_undo_redo_frames_and_clips(tmp_path: Path) -> None:
    from scripts.core.commands.animation_commands import (
        AddClipCommand,
        AddFramesCommand,
        DeleteFrameCommand,
        MoveFrameCommand,
        RenameClipCommand,
    )
    from scripts.services.history_service import HistoryService
    from scripts.services.project_service import ProjectService

    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    hist = HistoryService(project=proj)
    doc = AnimationDocument.new_empty()
    proj.workspace.add(doc)
    assert not hist.can_undo
    assert not hist.can_redo

    hist.execute(AddFramesCommand(doc, doc.active_clip_name or "idle", ["a", "b", "c"]))
    assert doc.active_clip is not None
    assert [f.asset_id for f in doc.active_clip.frames] == ["a", "b", "c"]
    assert hist.can_undo

    hist.execute(MoveFrameCommand(doc, doc.active_clip_name or "idle", 2, -1))
    assert [f.asset_id for f in doc.active_clip.frames] == ["a", "c", "b"]

    hist.execute(DeleteFrameCommand(doc, doc.active_clip_name or "idle", 0))
    assert [f.asset_id for f in doc.active_clip.frames] == ["c", "b"]

    assert hist.undo() is not None
    assert doc.active_clip is not None
    assert [f.asset_id for f in doc.active_clip.frames] == ["a", "c", "b"]
    assert hist.can_redo

    assert hist.undo() is not None
    assert [f.asset_id for f in doc.active_clip.frames] == ["a", "b", "c"]

    assert hist.redo() is not None
    assert [f.asset_id for f in doc.active_clip.frames] == ["a", "c", "b"]

    hist.execute(AddClipCommand(doc, "jump"))
    assert not hist.can_redo
    assert doc.active_clip_name == "jump"
    hist.execute(RenameClipCommand(doc, "jump", "dash"))
    assert "dash" in doc.clips
    assert hist.undo() is not None
    assert "jump" in doc.clips
    assert "dash" not in doc.clips


def test_animation_document_edge_cases_and_clip_crud(tmp_path: Path) -> None:
    from scripts.core.commands.animation_commands import DeleteClipCommand
    from scripts.services.history_service import HistoryService
    from scripts.services.project_service import ProjectService

    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    hist = HistoryService(project=proj)
    unsaved = AnimationDocument.new_empty()
    with pytest.raises(ValueError, match="no save path"):
        unsaved.save()

    unsaved.add_frames(["f0", "f1"])
    dup = unsaved.duplicate_clip("idle")
    assert dup is not None
    assert dup.name == "idle_copy"
    assert [f.asset_id for f in dup.frames] == ["f0", "f1"]

    hist.execute(DeleteClipCommand(unsaved, "idle"))
    assert "idle" not in unsaved.clips
    assert hist.undo() is not None
    assert "idle" in unsaved.clips

    malformed = AnimationDocument.from_dict(
        {
            "group": "   ",
            "animations": {
                "bad": {
                    "loop": False,
                    "speed": -2.0,
                    "paused": True,
                    "default": {"duration": 0, "source_rect": [1, 2]},
                    "frames": [
                        {"asset_id": "ok", "duration": -1.0, "source_rect": None},
                        {"not_asset_id": "skip"},
                    ],
                }
            },
        },
        path=tmp_path / "animations.json",
    )
    assert malformed.group is None
    bad_clip = malformed.clips["bad"]
    assert bad_clip.speed == 1.0
    assert bad_clip.paused is True
    assert bad_clip.default_duration == 0.1
    assert bad_clip.default_source_rect is None
    assert len(bad_clip.frames) == 1
    assert bad_clip.frames[0].asset_id == "ok"
    assert bad_clip.frames[0].duration == 0.1
    assert bad_clip.frames[0].source_rect is None
