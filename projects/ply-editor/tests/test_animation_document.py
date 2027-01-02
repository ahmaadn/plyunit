from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

EDITOR_ROOT = Path(__file__).resolve().parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

import plyunit  # noqa: E402
from scripts.core.commands.animation_commands import AddFrameEntriesCommand  # noqa: E402
from scripts.core.models.animation_document import (  # noqa: E402
    AnimationClipEntry,
    AnimationDocument,
    AnimationFrameEntry,
    effective_frame_duration,
    effective_source_rect,
)
from scripts.core.models.document import DocumentKind  # noqa: E402
from scripts.core.models.scan_types import JSON_KIND_ANIMATION  # noqa: E402
from scripts.services.history import HistoryService  # noqa: E402
from scripts.services.project import ProjectService  # noqa: E402
from scripts.services.scan import classify_json  # noqa: E402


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
    from scripts.services.history import HistoryService
    from scripts.services.project import ProjectService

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
    from scripts.services.history import HistoryService
    from scripts.services.project import ProjectService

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


def test_animation_document_selection_playhead_and_frame_ops(tmp_path: Path) -> None:
    from unittest.mock import patch

    from scripts.core.models.animation_document import (
        clip_total_duration,
        frame_at_time,
        frame_start_times,
        proportional_block_width,
    )

    doc = AnimationDocument.new_empty()
    assert doc.title == "Untitled Animation"
    assert doc.path is None
    assert doc.selected_frame is None
    assert doc.select_clip("missing") is False
    assert doc.select_frame(0) is False
    assert doc.duplicate_clip("missing") is None
    assert doc.delete_clip("missing") is False
    assert doc.duplicate_frame(0) is False
    assert doc.delete_frame(0) is False
    assert doc.move_frame(0, 1) is False
    assert doc.rename_clip("idle", "   ") is False
    assert doc.rename_clip("idle", "idle") is True
    assert doc.add_frames([]) == 0

    # Empty clip playhead math
    clip = doc.active_clip
    assert clip is not None
    assert frame_at_time(clip, 0.5) == (-1, 0.0)
    assert frame_start_times(clip) == []
    assert clip_total_duration(clip) == 0.0
    assert proportional_block_width(0.1, px_per_sec=100, zoom=2.0, min_width=12) == 20.0
    assert proportional_block_width(-1.0, px_per_sec=100, zoom=2.0, min_width=12) == 12.0
    doc.set_playhead_time(1.0)
    assert doc.playhead_time == 0.0
    assert doc.selected_frame_index == -1

    # Add frames, insert_after, duplicate, move, delete
    assert doc.add_frames(["a", "b"]) == 2
    assert doc.add_frames(["x"], insert_after=0) == 1
    assert [f.asset_id for f in clip.frames] == ["a", "x", "b"]
    assert doc.selected_frame is not None
    assert doc.selected_frame.asset_id == "x"

    assert doc.select_frame(2, sync_playhead=False) is True
    assert doc.selected_frame_index == 2
    assert doc.select_frame(0, sync_playhead=True) is True
    assert doc.playhead_time == 0.0

    doc.set_playhead_time(0.25)
    assert doc.selected_frame_index == 2
    assert doc.playhead_time == pytest.approx(0.25)

    assert doc.duplicate_frame(1) is True
    assert [f.asset_id for f in clip.frames] == ["a", "x", "x", "b"]

    assert doc.move_frame(0, 0) is False
    assert doc.move_frame(0, -1) is False
    assert doc.move_frame(0, 2) is True
    assert [f.asset_id for f in clip.frames] == ["x", "x", "a", "b"]

    assert doc.delete_frame(0) is True
    assert doc.delete_frame(0) is True
    assert doc.delete_frame(0) is True
    assert doc.delete_frame(0) is True
    assert doc.selected_frame_index == -1
    assert doc.is_playing is False

    # Clip management: unique names, rename collision, select, delete last clip
    c1 = doc.add_clip("run")
    c2 = doc.add_clip("run")
    assert c1.name == "run"
    assert c2.name == "run_2"
    assert doc.rename_clip("run", "run_2") is False
    assert doc.rename_clip("run_2", "sprint") is True
    assert doc.active_clip_name == "sprint"
    assert doc.select_clip("idle") is True
    assert doc.delete_clip("idle") is True
    assert doc.delete_clip("run") is True
    assert doc.delete_clip("sprint") is True
    assert doc.active_clip is None
    assert doc.selected_frame is None
    assert doc.playhead_time == 0.0
    doc.sync_playhead_to_selected_frame()
    assert doc.playhead_time == 0.0

    # from_dict ignores malformed clips/frames/rects/durations
    parsed = AnimationDocument.from_dict(
        {
            "animations": {
                "not_dict": "skip",
                "good": {
                    "default": "bad",
                    "frames": [
                        "not_dict",
                        {"asset_id": "f0", "duration": "oops", "source_rect": ["a", "b", "c", "d"]},
                    ],
                },
            }
        }
    )
    assert list(parsed.clips.keys()) == ["good"]
    assert parsed.clips["good"].frames[0].duration == 0.1
    assert parsed.clips["good"].frames[0].source_rect is None

    # load_from_file missing raises ValueError; save write failure raises OSError
    with pytest.raises(ValueError, match="Failed to read animation JSON"):
        AnimationDocument.load_from_file(tmp_path / "does_not_exist.json")

    parsed.file_path = tmp_path / "out.json"
    with patch(
        "scripts.core.models.animation_document.write_json_atomic", return_value=False
    ):
        with pytest.raises(OSError, match="Failed to write animation file"):
            parsed.save()


def test_add_frame_entries_command_preserves_rects_and_clones(tmp_path: Path) -> None:
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    hist = HistoryService(project=proj)
    clip = AnimationClipEntry(
        name="flash",
        default_duration=0.1,
        frames=[AnimationFrameEntry(asset_id="base", source_rect=(0, 0, 16, 16))],
    )
    doc = AnimationDocument(
        kind=DocumentKind.ANIMATION,
        clips={"flash": clip},
        active_clip_name="flash",
        selected_frame_index=0,
    )
    assert "session_id" not in doc.to_dict()

    source_entry = AnimationFrameEntry(
        asset_id="front_arm_flash_burst",
        duration=0.05,
        source_rect=(16, 0, 16, 16),
    )
    second_entry = AnimationFrameEntry(
        asset_id="front_arm_flash_burst",
        source_rect=(32, 0, 16, 16),
    )
    cmd = AddFrameEntriesCommand(doc, "flash", [source_entry, second_entry])
    hist.execute(cmd)

    # Mutating original input object must not affect stored frame entries
    source_entry.source_rect = (99, 99, 1, 1)
    assert len(clip.frames) == 3
    assert clip.frames[1].source_rect == (16, 0, 16, 16)
    assert clip.frames[1].duration == 0.05
    assert clip.frames[2].source_rect == (32, 0, 16, 16)
    assert clip.frames[2].duration is None
    assert doc.selected_frame_index == 2

    hist.undo()
    assert len(clip.frames) == 1
    assert doc.selected_frame_index == 0

    hist.redo()
    assert len(clip.frames) == 3
    assert clip.frames[1].source_rect == (16, 0, 16, 16)
