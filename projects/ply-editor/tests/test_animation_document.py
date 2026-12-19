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


def test_animation_document_undo_redo_frames_and_clips() -> None:
    doc = AnimationDocument.new_empty()
    assert not doc.can_undo
    assert not doc.can_redo

    added = doc.add_frames(["a", "b", "c"])
    assert added == 3
    assert doc.active_clip is not None
    assert [f.asset_id for f in doc.active_clip.frames] == ["a", "b", "c"]
    assert doc.can_undo

    assert doc.move_frame(2, -1)
    assert [f.asset_id for f in doc.active_clip.frames] == ["a", "c", "b"]

    assert doc.delete_frame(0)
    assert [f.asset_id for f in doc.active_clip.frames] == ["c", "b"]

    assert doc.undo()
    assert doc.active_clip is not None
    assert [f.asset_id for f in doc.active_clip.frames] == ["a", "c", "b"]
    assert doc.can_redo

    assert doc.undo()
    assert [f.asset_id for f in doc.active_clip.frames] == ["a", "b", "c"]

    assert doc.redo()
    assert [f.asset_id for f in doc.active_clip.frames] == ["a", "c", "b"]

    doc.add_clip("jump")
    assert not doc.can_redo
    assert doc.active_clip_name == "jump"
    assert doc.rename_clip("jump", "dash")
    assert "dash" in doc.clips
    assert doc.undo()
    assert "jump" in doc.clips
    assert "dash" not in doc.clips


def test_animation_document_edge_cases_and_clip_crud(tmp_path: Path) -> None:
    unsaved = AnimationDocument.new_empty()
    with pytest.raises(ValueError, match="no save path"):
        unsaved.save()

    unsaved.add_frames(["f0", "f1"])
    dup = unsaved.duplicate_clip("idle")
    assert dup is not None
    assert dup.name == "idle_copy"
    assert [f.asset_id for f in dup.frames] == ["f0", "f1"]

    assert unsaved.delete_clip("idle")
    assert "idle" not in unsaved.clips
    assert unsaved.undo()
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
