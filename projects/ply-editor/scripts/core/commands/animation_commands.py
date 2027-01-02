"""Commands for animation document mutations with gesture coalescing."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from scripts.core.command import Command
from scripts.core.models.animation_document import (
    AnimationClipEntry,
    AnimationDocument,
    AnimationFrameEntry,
)

__all__ = (
    "AddClipCommand",
    "AddFrameEntriesCommand",
    "AddFramesCommand",
    "DeleteClipCommand",
    "DeleteFrameCommand",
    "DuplicateClipCommand",
    "DuplicateFrameCommand",
    "MoveFrameCommand",
    "RenameClipCommand",
    "SetAnimationGroupCommand",
    "SetClipPropertyCommand",
    "SetFramePropertyCommand",
)


@dataclass
class SetAnimationGroupCommand(Command):
    """Update an animation document's group label."""

    doc: AnimationDocument
    old_group: str | None
    new_group: str | None
    label: str = "Set Animation Group"

    def execute(self) -> None:
        self.doc.group = self.new_group
        self.doc.mark_dirty()

    def undo(self) -> None:
        self.doc.group = self.old_group
        self.doc.mark_dirty()

    def merge(self, newer: Command) -> bool:
        if not isinstance(newer, SetAnimationGroupCommand) or newer.doc is not self.doc:
            return False
        self.new_group = newer.new_group
        return True


@dataclass
class AddClipCommand(Command):
    """Create and select a new animation clip."""

    doc: AnimationDocument
    name: str | None = None
    label: str = "Add Clip"
    _created_name: str | None = field(default=None, init=False)
    _prev_active: str | None = field(default=None, init=False)
    _prev_frame: int = field(default=-1, init=False)

    def execute(self) -> None:
        self._prev_active = self.doc.active_clip_name
        self._prev_frame = self.doc.selected_frame_index
        resolved = self._created_name or self.doc.unique_clip_name(self.name or "clip")
        self._created_name = resolved
        self.doc.clips[resolved] = AnimationClipEntry(name=resolved)
        self.doc.active_clip_name = resolved
        self.doc.selected_frame_index = -1
        self.doc.playhead_time = 0.0
        self.doc.is_playing = False
        self.doc.mark_dirty()

    def undo(self) -> None:
        if self._created_name is not None:
            self.doc.clips.pop(self._created_name, None)
        self.doc.active_clip_name = self._prev_active
        self.doc.selected_frame_index = self._prev_frame
        self.doc.is_playing = False
        self.doc.sync_playhead_to_selected_frame()
        self.doc.mark_dirty()


@dataclass
class RenameClipCommand(Command):
    """Rename an animation clip preserving dict insertion order."""

    doc: AnimationDocument
    old_name: str
    new_name: str
    label: str = "Rename Clip"

    def _swap(self, src: str, dst: str) -> None:
        cleaned = dst.strip()
        if not cleaned or src not in self.doc.clips or cleaned == src:
            return
        if cleaned in self.doc.clips:
            return
        rebuilt: dict[str, AnimationClipEntry] = {}
        for key, clip in self.doc.clips.items():
            if key == src:
                clip.name = cleaned
                rebuilt[cleaned] = clip
            else:
                rebuilt[key] = clip
        self.doc.clips = rebuilt
        if self.doc.active_clip_name == src:
            self.doc.active_clip_name = cleaned
        self.doc.mark_dirty()

    def execute(self) -> None:
        self._swap(self.old_name, self.new_name)

    def undo(self) -> None:
        self._swap(self.new_name, self.old_name)


@dataclass
class DuplicateClipCommand(Command):
    """Duplicate an existing clip under a unique name."""

    doc: AnimationDocument
    source_name: str
    label: str = "Duplicate Clip"
    _created_name: str | None = field(default=None, init=False)
    _prev_active: str | None = field(default=None, init=False)
    _prev_frame: int = field(default=-1, init=False)

    def execute(self) -> None:
        source = self.doc.clips.get(self.source_name)
        if source is None:
            return
        self._prev_active = self.doc.active_clip_name
        self._prev_frame = self.doc.selected_frame_index
        new_name = self._created_name or self.doc.unique_clip_name(
            f"{self.source_name}_copy"
        )
        self._created_name = new_name
        cloned = source.clone()
        cloned.name = new_name
        self.doc.clips[new_name] = cloned
        self.doc.active_clip_name = new_name
        self.doc.selected_frame_index = 0 if cloned.frames else -1
        self.doc.playhead_time = 0.0
        self.doc.is_playing = False
        self.doc.mark_dirty()

    def undo(self) -> None:
        if self._created_name is not None:
            self.doc.clips.pop(self._created_name, None)
        self.doc.active_clip_name = self._prev_active
        self.doc.selected_frame_index = self._prev_frame
        self.doc.is_playing = False
        self.doc.sync_playhead_to_selected_frame()
        self.doc.mark_dirty()


@dataclass
class DeleteClipCommand(Command):
    """Delete an animation clip and restore it on undo."""

    doc: AnimationDocument
    clip_name: str
    label: str = "Delete Clip"
    _snapshot: AnimationClipEntry | None = field(default=None, init=False)
    _prev_order: list[str] = field(default_factory=list, init=False)
    _prev_active: str | None = field(default=None, init=False)
    _prev_frame: int = field(default=-1, init=False)

    def execute(self) -> None:
        clip = self.doc.clips.get(self.clip_name)
        if clip is None:
            return
        self._snapshot = clip.clone()
        self._prev_order = list(self.doc.clips.keys())
        self._prev_active = self.doc.active_clip_name
        self._prev_frame = self.doc.selected_frame_index
        del self.doc.clips[self.clip_name]
        self.doc.is_playing = False
        self.doc._ensure_valid_selection()
        self.doc.sync_playhead_to_selected_frame()
        self.doc.mark_dirty()

    def undo(self) -> None:
        if self._snapshot is None:
            return
        rebuilt: dict[str, AnimationClipEntry] = {}
        for key in self._prev_order:
            if key == self.clip_name:
                rebuilt[key] = self._snapshot.clone()
            elif key in self.doc.clips:
                rebuilt[key] = self.doc.clips[key]
        for key, val in self.doc.clips.items():
            if key not in rebuilt:
                rebuilt[key] = val
        self.doc.clips = rebuilt
        self.doc.active_clip_name = self._prev_active
        self.doc.selected_frame_index = self._prev_frame
        self.doc.is_playing = False
        self.doc.sync_playhead_to_selected_frame()
        self.doc.mark_dirty()


@dataclass
class SetClipPropertyCommand(Command):
    """Set one field on a clip, coalescing compatible updates during a drag."""

    doc: AnimationDocument
    clip_name: str
    field: str
    old: Any
    new: Any
    label: str = "Set Clip Property"

    def execute(self) -> None:
        clip = self.doc.clips.get(self.clip_name)
        if clip is None:
            return
        setattr(clip, self.field, self.new)
        self.doc.mark_dirty()

    def undo(self) -> None:
        clip = self.doc.clips.get(self.clip_name)
        if clip is None:
            return
        setattr(clip, self.field, self.old)
        self.doc.mark_dirty()

    def merge(self, newer: Command) -> bool:
        if not isinstance(newer, SetClipPropertyCommand):
            return False
        same_target = (
            newer.doc is self.doc
            and newer.clip_name == self.clip_name
            and newer.field == self.field
        )
        if not same_target:
            return False
        self.new = newer.new
        return True


@dataclass
class AddFramesCommand(Command):
    """Append or insert frames into an animation clip."""

    doc: AnimationDocument
    clip_name: str
    asset_ids: list[str]
    insert_after: int | None = None
    label: str = "Add Frames"
    _insert_pos: int = field(default=0, init=False)
    _prev_selected: int = field(default=-1, init=False)
    _did_execute: bool = field(default=False, init=False)

    def execute(self) -> None:
        clip = self.doc.clips.get(self.clip_name)
        if clip is None or not self.asset_ids:
            self._did_execute = False
            return
        self._did_execute = True
        self._prev_selected = self.doc.selected_frame_index
        if self.insert_after is None:
            pos = (
                self.doc.selected_frame_index + 1
                if 0 <= self.doc.selected_frame_index < len(clip.frames)
                else len(clip.frames)
            )
        else:
            pos = max(0, min(self.insert_after + 1, len(clip.frames)))
        self._insert_pos = pos
        entries = [AnimationFrameEntry(asset_id=aid) for aid in self.asset_ids]
        clip.frames[pos:pos] = entries
        self.doc.selected_frame_index = pos + len(entries) - 1
        self.doc.sync_playhead_to_selected_frame()
        self.doc.mark_dirty()

    def undo(self) -> None:
        if not self._did_execute:
            return
        clip = self.doc.clips.get(self.clip_name)
        if clip is None or not self.asset_ids:
            return
        del clip.frames[self._insert_pos : self._insert_pos + len(self.asset_ids)]
        self.doc.selected_frame_index = self._prev_selected
        self.doc.sync_playhead_to_selected_frame()
        self.doc.mark_dirty()


@dataclass
class AddFrameEntriesCommand(Command):
    """Append or insert explicit frame entries (preserving source_rect/duration)."""

    doc: AnimationDocument
    clip_name: str
    entries: list[AnimationFrameEntry]
    insert_after: int | None = None
    label: str = "Add Frames"
    _insert_pos: int = field(default=0, init=False)
    _prev_selected: int = field(default=-1, init=False)
    _did_execute: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        self.entries = [entry.clone() for entry in self.entries]

    def execute(self) -> None:
        clip = self.doc.clips.get(self.clip_name)
        if clip is None or not self.entries:
            self._did_execute = False
            return
        self._did_execute = True
        self._prev_selected = self.doc.selected_frame_index
        if self.insert_after is None:
            pos = (
                self.doc.selected_frame_index + 1
                if 0 <= self.doc.selected_frame_index < len(clip.frames)
                else len(clip.frames)
            )
        else:
            pos = max(0, min(self.insert_after + 1, len(clip.frames)))
        self._insert_pos = pos
        clones = [entry.clone() for entry in self.entries]
        clip.frames[pos:pos] = clones
        self.doc.selected_frame_index = pos + len(clones) - 1
        self.doc.sync_playhead_to_selected_frame()
        self.doc.mark_dirty()

    def undo(self) -> None:
        if not self._did_execute:
            return
        clip = self.doc.clips.get(self.clip_name)
        if clip is None or not self.entries:
            return
        del clip.frames[self._insert_pos : self._insert_pos + len(self.entries)]
        self.doc.selected_frame_index = self._prev_selected
        self.doc.sync_playhead_to_selected_frame()
        self.doc.mark_dirty()


@dataclass
class DuplicateFrameCommand(Command):
    """Duplicate a frame in an animation clip."""

    doc: AnimationDocument
    clip_name: str
    index: int
    label: str = "Duplicate Frame"
    _prev_selected: int = field(default=-1, init=False)
    _did_execute: bool = field(default=False, init=False)

    def execute(self) -> None:
        clip = self.doc.clips.get(self.clip_name)
        if clip is None or not (0 <= self.index < len(clip.frames)):
            self._did_execute = False
            return
        self._did_execute = True
        self._prev_selected = self.doc.selected_frame_index
        clip.frames.insert(self.index + 1, clip.frames[self.index].clone())
        self.doc.selected_frame_index = self.index + 1
        self.doc.sync_playhead_to_selected_frame()
        self.doc.mark_dirty()

    def undo(self) -> None:
        if not self._did_execute:
            return
        clip = self.doc.clips.get(self.clip_name)
        if clip is None or not (0 <= self.index + 1 < len(clip.frames)):
            return
        clip.frames.pop(self.index + 1)
        self.doc.selected_frame_index = self._prev_selected
        self.doc.sync_playhead_to_selected_frame()
        self.doc.mark_dirty()


@dataclass
class DeleteFrameCommand(Command):
    """Delete a frame from an animation clip."""

    doc: AnimationDocument
    clip_name: str
    index: int
    label: str = "Delete Frame"
    _removed: AnimationFrameEntry | None = field(default=None, init=False)
    _prev_selected: int = field(default=-1, init=False)
    _did_execute: bool = field(default=False, init=False)

    def execute(self) -> None:
        clip = self.doc.clips.get(self.clip_name)
        if clip is None or not (0 <= self.index < len(clip.frames)):
            self._did_execute = False
            return
        self._did_execute = True
        self._prev_selected = self.doc.selected_frame_index
        self._removed = clip.frames.pop(self.index)
        if not clip.frames:
            self.doc.selected_frame_index = -1
            self.doc.is_playing = False
        else:
            self.doc.selected_frame_index = min(self.index, len(clip.frames) - 1)
        self.doc.sync_playhead_to_selected_frame()
        self.doc.mark_dirty()

    def undo(self) -> None:
        clip = self.doc.clips.get(self.clip_name)
        if clip is None or self._removed is None:
            return
        clamped = max(0, min(self.index, len(clip.frames)))
        clip.frames.insert(clamped, self._removed.clone())
        self.doc.selected_frame_index = self._prev_selected
        self.doc.sync_playhead_to_selected_frame()
        self.doc.mark_dirty()


@dataclass
class MoveFrameCommand(Command):
    """Reorder a frame by ``delta`` positions within an animation clip."""

    doc: AnimationDocument
    clip_name: str
    index: int
    delta: int
    label: str = "Move Frame"
    _prev_selected: int = field(default=-1, init=False)
    _did_execute: bool = field(default=False, init=False)

    def execute(self) -> None:
        clip = self.doc.clips.get(self.clip_name)
        target = self.index + self.delta
        if (
            clip is None
            or not (0 <= self.index < len(clip.frames))
            or not (0 <= target < len(clip.frames))
            or self.delta == 0
        ):
            self._did_execute = False
            return
        self._did_execute = True
        self._prev_selected = self.doc.selected_frame_index
        frame = clip.frames.pop(self.index)
        clip.frames.insert(target, frame)
        self.doc.selected_frame_index = target
        self.doc.sync_playhead_to_selected_frame()
        self.doc.mark_dirty()

    def undo(self) -> None:
        if not self._did_execute:
            return
        clip = self.doc.clips.get(self.clip_name)
        target = self.index + self.delta
        if (
            clip is None
            or not (0 <= self.index < len(clip.frames))
            or not (0 <= target < len(clip.frames))
            or self.delta == 0
        ):
            return
        frame = clip.frames.pop(target)
        clip.frames.insert(self.index, frame)
        self.doc.selected_frame_index = self._prev_selected
        self.doc.sync_playhead_to_selected_frame()
        self.doc.mark_dirty()


@dataclass
class SetFramePropertyCommand(Command):
    """Set one field on a frame, coalescing compatible updates during a drag."""

    doc: AnimationDocument
    clip_name: str
    frame_index: int
    field: str
    old: Any
    new: Any
    label: str = "Set Frame Property"

    def execute(self) -> None:
        clip = self.doc.clips.get(self.clip_name)
        if clip is None or not (0 <= self.frame_index < len(clip.frames)):
            return
        setattr(clip.frames[self.frame_index], self.field, self.new)
        self.doc.mark_dirty()

    def undo(self) -> None:
        clip = self.doc.clips.get(self.clip_name)
        if clip is None or not (0 <= self.frame_index < len(clip.frames)):
            return
        setattr(clip.frames[self.frame_index], self.field, self.old)
        self.doc.mark_dirty()

    def merge(self, newer: Command) -> bool:
        if not isinstance(newer, SetFramePropertyCommand):
            return False
        same_target = (
            newer.doc is self.doc
            and newer.clip_name == self.clip_name
            and newer.frame_index == self.frame_index
            and newer.field == self.field
        )
        if not same_target:
            return False
        self.new = newer.new
        return True
