"""Flow-oriented tests for animation_commands with undo/redo and coalescing."""

from __future__ import annotations

from scripts.core.commands.animation_commands import (
    AddClipCommand,
    AddFramesCommand,
    DeleteClipCommand,
    DeleteFrameCommand,
    DuplicateClipCommand,
    DuplicateFrameCommand,
    MoveFrameCommand,
    RenameClipCommand,
    SetAnimationGroupCommand,
    SetClipPropertyCommand,
    SetFramePropertyCommand,
)
from scripts.core.models.animation_document import AnimationDocument


def test_set_animation_group_command_execute_undo_and_merge() -> None:
    doc = AnimationDocument.new_empty(group="old")
    other = AnimationDocument.new_empty(group="other")

    cmd1 = SetAnimationGroupCommand(doc=doc, old_group="old", new_group="mid")
    cmd2 = SetAnimationGroupCommand(doc=doc, old_group="mid", new_group="new")
    cmd_other_doc = SetAnimationGroupCommand(
        doc=other, old_group="other", new_group="x"
    )

    cmd1.execute()
    assert doc.group == "mid"
    assert doc.dirty is True

    assert cmd1.merge(cmd_other_doc) is False
    assert cmd1.merge(AddClipCommand(doc=doc, name="jump")) is False
    assert cmd1.merge(cmd2) is True
    assert cmd1.new_group == "new"

    cmd1.execute()
    assert doc.group == "new"
    cmd1.undo()
    assert doc.group == "old"


def test_clip_commands_lifecycle_and_noops() -> None:
    doc = AnimationDocument.new_empty()
    doc.add_frames(["a", "b"])
    assert doc.active_clip_name == "idle"

    # AddClipCommand
    add = AddClipCommand(doc=doc, name="walk")
    add.execute()
    assert "walk" in doc.clips
    assert doc.active_clip_name == "walk"
    assert doc.selected_frame_index == -1
    add.undo()
    assert "walk" not in doc.clips
    assert doc.active_clip_name == "idle"
    assert doc.selected_frame_index == 1
    # Redo reuses created name
    add.execute()
    assert "walk" in doc.clips

    # RenameClipCommand preserves order and skips invalid/colliding names
    ren_noop = RenameClipCommand(doc=doc, old_name="missing", new_name="x")
    ren_noop.execute()
    ren_collide = RenameClipCommand(doc=doc, old_name="walk", new_name="idle")
    ren_collide.execute()
    assert "walk" in doc.clips

    ren = RenameClipCommand(doc=doc, old_name="walk", new_name="run")
    ren.execute()
    assert list(doc.clips.keys()) == ["idle", "run"]
    assert doc.active_clip_name == "run"
    assert doc.clips["run"].name == "run"
    ren.undo()
    assert list(doc.clips.keys()) == ["idle", "walk"]
    assert doc.active_clip_name == "walk"

    # DuplicateClipCommand
    dup_missing = DuplicateClipCommand(doc=doc, source_name="missing")
    dup_missing.execute()
    assert list(doc.clips.keys()) == ["idle", "walk"]

    dup = DuplicateClipCommand(doc=doc, source_name="idle")
    dup.execute()
    assert "idle_copy" in doc.clips
    assert doc.active_clip_name == "idle_copy"
    assert doc.selected_frame_index == 0
    dup.undo()
    assert "idle_copy" not in doc.clips
    assert doc.active_clip_name == "walk"

    # DeleteClipCommand preserves original insertion order on undo
    del_missing = DeleteClipCommand(doc=doc, clip_name="missing")
    del_missing.execute()
    del_missing.undo()

    delete = DeleteClipCommand(doc=doc, clip_name="idle")
    delete.execute()
    assert "idle" not in doc.clips
    assert doc.active_clip_name == "walk"
    # Adding another clip before undoing preserves both on undo
    doc.clips["extra"] = doc.clips["walk"].clone()
    delete.undo()
    assert list(doc.clips.keys()) == ["idle", "walk", "extra"]
    assert doc.active_clip_name == "walk"


def test_set_clip_property_command_and_merge() -> None:
    doc = AnimationDocument.new_empty()
    c1 = SetClipPropertyCommand(
        doc=doc, clip_name="idle", field="speed", old=1.0, new=1.5
    )
    c2 = SetClipPropertyCommand(
        doc=doc, clip_name="idle", field="speed", old=1.5, new=2.0
    )
    c_diff_field = SetClipPropertyCommand(
        doc=doc, clip_name="idle", field="loop", old=True, new=False
    )
    c_missing = SetClipPropertyCommand(
        doc=doc, clip_name="missing", field="speed", old=1.0, new=3.0
    )

    c_missing.execute()
    c_missing.undo()

    c1.execute()
    assert doc.clips["idle"].speed == 1.5
    assert c1.merge(c_diff_field) is False
    assert c1.merge(AddClipCommand(doc=doc)) is False
    assert c1.merge(c2) is True
    c1.execute()
    assert doc.clips["idle"].speed == 2.0
    c1.undo()
    assert doc.clips["idle"].speed == 1.0


def test_frame_commands_lifecycle_and_noops() -> None:
    doc = AnimationDocument.new_empty()

    # AddFramesCommand with missing clip / empty list
    AddFramesCommand(doc=doc, clip_name="missing", asset_ids=["a"]).execute()
    AddFramesCommand(doc=doc, clip_name="missing", asset_ids=["a"]).undo()
    AddFramesCommand(doc=doc, clip_name="idle", asset_ids=[]).execute()
    AddFramesCommand(doc=doc, clip_name="idle", asset_ids=[]).undo()

    add = AddFramesCommand(doc=doc, clip_name="idle", asset_ids=["a", "b"])
    add.execute()
    clip = doc.clips["idle"]
    assert [f.asset_id for f in clip.frames] == ["a", "b"]
    assert doc.selected_frame_index == 1

    # Insert after index 0
    ins = AddFramesCommand(
        doc=doc, clip_name="idle", asset_ids=["x"], insert_after=0
    )
    ins.execute()
    assert [f.asset_id for f in clip.frames] == ["a", "x", "b"]
    ins.undo()
    assert [f.asset_id for f in clip.frames] == ["a", "b"]
    add.undo()
    assert clip.frames == []

    # Re-add for remaining tests
    add.execute()

    # DuplicateFrameCommand
    dup_oob = DuplicateFrameCommand(doc=doc, clip_name="missing", index=0)
    dup_oob.execute()
    dup_oob.undo()
    dup = DuplicateFrameCommand(doc=doc, clip_name="idle", index=0)
    dup.execute()
    assert [f.asset_id for f in clip.frames] == ["a", "a", "b"]
    assert doc.selected_frame_index == 1
    dup.undo()
    assert [f.asset_id for f in clip.frames] == ["a", "b"]

    # DeleteFrameCommand (non-empty and last remaining frame)
    DeleteFrameCommand(doc=doc, clip_name="idle", index=99).execute()
    DeleteFrameCommand(doc=doc, clip_name="idle", index=99).undo()
    del_first = DeleteFrameCommand(doc=doc, clip_name="idle", index=0)
    del_first.execute()
    assert [f.asset_id for f in clip.frames] == ["b"]
    del_last = DeleteFrameCommand(doc=doc, clip_name="idle", index=0)
    del_last.execute()
    assert clip.frames == []
    assert doc.selected_frame_index == -1
    assert doc.is_playing is False
    del_last.undo()
    assert [f.asset_id for f in clip.frames] == ["b"]
    del_first.undo()
    assert [f.asset_id for f in clip.frames] == ["a", "b"]

    # MoveFrameCommand
    MoveFrameCommand(doc=doc, clip_name="idle", index=0, delta=0).execute()
    MoveFrameCommand(doc=doc, clip_name="idle", index=0, delta=0).undo()
    mv = MoveFrameCommand(doc=doc, clip_name="idle", index=0, delta=1)
    mv.execute()
    assert [f.asset_id for f in clip.frames] == ["b", "a"]
    mv.undo()
    assert [f.asset_id for f in clip.frames] == ["a", "b"]


def test_duplicate_frame_undo_noop_with_negative_index() -> None:
    """undo() after a no-op execute() with index=-1 leaves frames untouched."""
    doc = AnimationDocument.new_empty()
    doc.add_frames(["a", "b"])
    clip = doc.clips["idle"]
    cmd = DuplicateFrameCommand(doc=doc, clip_name="idle", index=-1)
    cmd.execute()  # no-op because index < 0
    assert [f.asset_id for f in clip.frames] == ["a", "b"]
    cmd.undo()
    assert [f.asset_id for f in clip.frames] == ["a", "b"]
    assert doc.selected_frame_index == 1


def test_set_frame_property_command_and_merge() -> None:
    doc = AnimationDocument.new_empty()
    doc.add_frames(["a", "b"])

    oob = SetFramePropertyCommand(
        doc=doc, clip_name="idle", frame_index=9, field="duration", old=0.1, new=0.5
    )
    oob.execute()
    oob.undo()

    c1 = SetFramePropertyCommand(
        doc=doc, clip_name="idle", frame_index=0, field="duration", old=None, new=0.2
    )
    c2 = SetFramePropertyCommand(
        doc=doc, clip_name="idle", frame_index=0, field="duration", old=0.2, new=0.4
    )
    c_other_idx = SetFramePropertyCommand(
        doc=doc, clip_name="idle", frame_index=1, field="duration", old=None, new=0.4
    )

    c1.execute()
    assert doc.clips["idle"].frames[0].duration == 0.2
    assert c1.merge(c_other_idx) is False
    assert c1.merge(AddClipCommand(doc=doc)) is False
    assert c1.merge(c2) is True
    c1.execute()
    assert doc.clips["idle"].frames[0].duration == 0.4
    c1.undo()
    assert doc.clips["idle"].frames[0].duration is None
