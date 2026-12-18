"""Animation document model, JSON serialization, undo/redo, and timeline math."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from scripts.services.json_io import read_json_safe, write_json_atomic
from scripts.state.document import Document, DocumentKind

__all__ = (
    "DEFAULT_FRAME_DURATION",
    "MAX_UNDO_HISTORY",
    "AnimationClipEntry",
    "AnimationDocument",
    "AnimationFrameEntry",
    "Rect4i",
    "clip_total_duration",
    "effective_frame_duration",
    "effective_source_rect",
    "frame_at_time",
    "frame_start_times",
    "proportional_block_width",
)

logger = logging.getLogger(__name__)

Rect4i = tuple[int, int, int, int]

DEFAULT_FRAME_DURATION: Final[float] = 0.1
MIN_FRAME_DURATION: Final[float] = 0.001
MAX_UNDO_HISTORY: Final[int] = 100


def _parse_rect4i(raw: object) -> Rect4i | None:
    """Parse a 4-element ``[x, y, w, h]`` sequence into an integer tuple."""
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        return None
    try:
        x, y, w, h = (int(raw[0]), int(raw[1]), int(raw[2]), int(raw[3]))
    except (TypeError, ValueError):
        return None
    return (x, y, w, h)


def _positive_float(raw: object, default: float) -> float:
    """Parse a strictly positive float, falling back to ``default``."""
    if not isinstance(raw, (int, float, str)):
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if value > 0.0 else default


@dataclass(slots=True)
class AnimationFrameEntry:
    """A single frame inside an :class:`AnimationClipEntry`.

    ``duration`` and ``source_rect`` are ``None`` when inherited from the
    owning clip's ``default`` block.
    """

    asset_id: str
    duration: float | None = None
    source_rect: Rect4i | None = None

    def clone(self) -> AnimationFrameEntry:
        """Return an independent copy of this frame."""
        return AnimationFrameEntry(
            asset_id=self.asset_id,
            duration=self.duration,
            source_rect=self.source_rect,
        )


@dataclass(slots=True)
class AnimationClipEntry:
    """A named animation clip inside an :class:`AnimationDocument`."""

    name: str
    loop: bool = True
    speed: float = 1.0
    paused: bool = False
    default_duration: float = DEFAULT_FRAME_DURATION
    default_source_rect: Rect4i | None = None
    frames: list[AnimationFrameEntry] = field(default_factory=list)

    def clone(self) -> AnimationClipEntry:
        """Return a deep copy of this clip and all its frames."""
        return AnimationClipEntry(
            name=self.name,
            loop=self.loop,
            speed=self.speed,
            paused=self.paused,
            default_duration=self.default_duration,
            default_source_rect=self.default_source_rect,
            frames=[f.clone() for f in self.frames],
        )


def effective_frame_duration(
    clip: AnimationClipEntry, frame: AnimationFrameEntry
) -> float:
    """Return the resolved duration in seconds for ``frame``."""
    raw = frame.duration if frame.duration is not None else clip.default_duration
    return max(MIN_FRAME_DURATION, float(raw))


def effective_source_rect(
    clip: AnimationClipEntry, frame: AnimationFrameEntry
) -> Rect4i | None:
    """Return the resolved source rect override for ``frame``, or ``None``."""
    if frame.source_rect is not None:
        return frame.source_rect
    return clip.default_source_rect


def clip_total_duration(clip: AnimationClipEntry) -> float:
    """Return the total duration of ``clip`` in seconds."""
    return sum(effective_frame_duration(clip, frame) for frame in clip.frames)


def frame_start_times(clip: AnimationClipEntry) -> list[float]:
    """Return the cumulative start time in seconds for each frame in ``clip``."""
    starts: list[float] = []
    acc = 0.0
    for frame in clip.frames:
        starts.append(acc)
        acc += effective_frame_duration(clip, frame)
    return starts


def frame_at_time(clip: AnimationClipEntry, t: float) -> tuple[int, float]:
    """Return ``(frame_index, frame_start_time)`` at time ``t`` seconds.

    Returns ``(-1, 0.0)`` when ``clip`` has no frames.
    """
    if not clip.frames:
        return (-1, 0.0)

    total = clip_total_duration(clip)
    clamped_t = max(0.0, min(t, total))
    acc = 0.0
    for idx, frame in enumerate(clip.frames):
        dur = effective_frame_duration(clip, frame)
        if clamped_t < acc + dur or idx == len(clip.frames) - 1:
            return (idx, acc)
        acc += dur
    last_idx = len(clip.frames) - 1
    return (last_idx, max(0.0, acc - effective_frame_duration(clip, clip.frames[-1])))


def proportional_block_width(
    duration: float,
    *,
    px_per_sec: float,
    zoom: float,
    min_width: float,
) -> float:
    """Compute timeline block width proportional to ``duration`` with a floor."""
    return max(min_width, max(0.0, duration) * px_per_sec * zoom)


@dataclass(frozen=True, slots=True)
class _AnimationSnapshot:
    """Immutable state snapshot for undo/redo."""

    group: str | None
    clips: tuple[AnimationClipEntry, ...]
    active_clip_name: str | None
    selected_frame_index: int


@dataclass(slots=True, kw_only=True)
class AnimationDocument(Document):
    """Editable representation of a ``plyunit`` ``animations.json`` file."""

    file_path: Path | None = None
    group: str | None = None
    clips: dict[str, AnimationClipEntry] = field(default_factory=dict)

    active_clip_name: str | None = None
    selected_frame_index: int = -1
    playhead_time: float = 0.0
    is_playing: bool = False

    onion_skin: bool = False
    onion_prev_count: int = 1
    onion_next_count: int = 1
    show_checkerboard: bool = True
    show_origin: bool = True
    timeline_zoom: float = 1.0

    _undo_stack: list[_AnimationSnapshot] = field(default_factory=list, init=False)
    _redo_stack: list[_AnimationSnapshot] = field(default_factory=list, init=False)

    def __post_init__(self) -> None:
        self._ensure_valid_selection()

    @property
    def path(self) -> Path | None:
        """File location on disk, or ``None`` when never saved."""
        return self.file_path

    @property
    def title(self) -> str:
        """Short name for the tab label."""
        if self.file_path is not None:
            return self.file_path.name
        return "Untitled Animation"

    @property
    def active_clip(self) -> AnimationClipEntry | None:
        """Currently selected clip, or ``None`` if no clips exist."""
        if self.active_clip_name is None:
            return None
        return self.clips.get(self.active_clip_name)

    @property
    def selected_frame(self) -> AnimationFrameEntry | None:
        """Currently selected frame in :attr:`active_clip`, or ``None``."""
        clip = self.active_clip
        if clip is None:
            return None
        if 0 <= self.selected_frame_index < len(clip.frames):
            return clip.frames[self.selected_frame_index]
        return None

    @property
    def can_undo(self) -> bool:
        """True when at least one undo snapshot is available."""
        return bool(self._undo_stack)

    @property
    def can_redo(self) -> bool:
        """True when at least one redo snapshot is available."""
        return bool(self._redo_stack)

    def _capture_snapshot(self) -> _AnimationSnapshot:
        return _AnimationSnapshot(
            group=self.group,
            clips=tuple(clip.clone() for clip in self.clips.values()),
            active_clip_name=self.active_clip_name,
            selected_frame_index=self.selected_frame_index,
        )

    def _restore_snapshot(self, snapshot: _AnimationSnapshot) -> None:
        self.group = snapshot.group
        self.clips = {clip.name: clip.clone() for clip in snapshot.clips}
        self.active_clip_name = snapshot.active_clip_name
        self.selected_frame_index = snapshot.selected_frame_index
        self.is_playing = False
        self._ensure_valid_selection()
        self.sync_playhead_to_selected_frame()
        self.mark_dirty()

    def push_undo(self) -> None:
        """Record the current state onto the undo stack and clear redo."""
        self._undo_stack.append(self._capture_snapshot())
        if len(self._undo_stack) > MAX_UNDO_HISTORY:
            self._undo_stack.pop(0)
        self._redo_stack.clear()

    def undo(self) -> bool:
        """Revert to the most recent undo snapshot."""
        if not self._undo_stack:
            return False
        self._redo_stack.append(self._capture_snapshot())
        snapshot = self._undo_stack.pop()
        self._restore_snapshot(snapshot)
        return True

    def redo(self) -> bool:
        """Re-apply the most recently undone snapshot."""
        if not self._redo_stack:
            return False
        self._undo_stack.append(self._capture_snapshot())
        snapshot = self._redo_stack.pop()
        self._restore_snapshot(snapshot)
        return True

    def _ensure_valid_selection(self) -> None:
        if not self.clips:
            self.active_clip_name = None
            self.selected_frame_index = -1
            self.playhead_time = 0.0
            self.is_playing = False
            return

        if self.active_clip_name not in self.clips:
            self.active_clip_name = next(iter(self.clips))

        clip = self.clips[self.active_clip_name]
        if not clip.frames:
            self.selected_frame_index = -1
            self.playhead_time = 0.0
        elif not (0 <= self.selected_frame_index < len(clip.frames)):
            self.selected_frame_index = 0

    def sync_playhead_to_selected_frame(self) -> None:
        """Move :attr:`playhead_time` to the start of :attr:`selected_frame_index`."""
        clip = self.active_clip
        if clip is None or not (0 <= self.selected_frame_index < len(clip.frames)):
            self.playhead_time = 0.0
            return
        starts = frame_start_times(clip)
        self.playhead_time = starts[self.selected_frame_index]

    def select_clip(self, name: str) -> bool:
        """Switch the active clip and reset playback state."""
        if name not in self.clips:
            return False
        self.active_clip_name = name
        self.is_playing = False
        clip = self.clips[name]
        self.selected_frame_index = 0 if clip.frames else -1
        self.playhead_time = 0.0
        return True

    def select_frame(self, index: int, *, sync_playhead: bool = True) -> bool:
        """Select frame ``index`` in the active clip."""
        clip = self.active_clip
        if clip is None or not (0 <= index < len(clip.frames)):
            return False
        self.selected_frame_index = index
        if sync_playhead:
            self.sync_playhead_to_selected_frame()
        return True

    def set_playhead_time(self, t: float) -> None:
        """Set :attr:`playhead_time` and update :attr:`selected_frame_index`."""
        clip = self.active_clip
        if clip is None or not clip.frames:
            self.playhead_time = 0.0
            self.selected_frame_index = -1
            return
        total = clip_total_duration(clip)
        self.playhead_time = max(0.0, min(float(t), total))
        idx, _ = frame_at_time(clip, self.playhead_time)
        if idx >= 0:
            self.selected_frame_index = idx

    def unique_clip_name(self, base: str = "clip") -> str:
        """Return a clip name not yet present in :attr:`clips`."""
        candidate = base.strip() or "clip"
        if candidate not in self.clips:
            return candidate
        suffix = 2
        while f"{candidate}_{suffix}" in self.clips:
            suffix += 1
        return f"{candidate}_{suffix}"

    def add_clip(self, name: str | None = None) -> AnimationClipEntry:
        """Create and select a new animation clip."""
        resolved = self.unique_clip_name(name or "clip")
        self.push_undo()
        clip = AnimationClipEntry(name=resolved)
        self.clips[resolved] = clip
        self.active_clip_name = resolved
        self.selected_frame_index = -1
        self.playhead_time = 0.0
        self.is_playing = False
        self.mark_dirty()
        return clip

    def rename_clip(self, old_name: str, new_name: str) -> bool:
        """Rename ``old_name`` to ``new_name``, preserving clip order."""
        cleaned = new_name.strip()
        if not cleaned or old_name not in self.clips:
            return False
        if cleaned == old_name:
            return True
        if cleaned in self.clips:
            return False
        self.push_undo()
        rebuilt: dict[str, AnimationClipEntry] = {}
        for key, clip in self.clips.items():
            if key == old_name:
                clip.name = cleaned
                rebuilt[cleaned] = clip
            else:
                rebuilt[key] = clip
        self.clips = rebuilt
        if self.active_clip_name == old_name:
            self.active_clip_name = cleaned
        self.mark_dirty()
        return True

    def duplicate_clip(self, name: str) -> AnimationClipEntry | None:
        """Duplicate ``name`` under a unique name and select it."""
        source = self.clips.get(name)
        if source is None:
            return None
        new_name = self.unique_clip_name(f"{name}_copy")
        self.push_undo()
        copy_clip = source.clone()
        copy_clip.name = new_name
        self.clips[new_name] = copy_clip
        self.active_clip_name = new_name
        self.selected_frame_index = 0 if copy_clip.frames else -1
        self.playhead_time = 0.0
        self.is_playing = False
        self.mark_dirty()
        return copy_clip

    def delete_clip(self, name: str) -> bool:
        """Delete ``name`` from :attr:`clips`."""
        if name not in self.clips:
            return False
        self.push_undo()
        del self.clips[name]
        self.is_playing = False
        self._ensure_valid_selection()
        self.sync_playhead_to_selected_frame()
        self.mark_dirty()
        return True

    def add_frames(
        self, asset_ids: list[str], *, insert_after: int | None = None
    ) -> int:
        """Insert one or more frames into the active clip."""
        clip = self.active_clip
        if clip is None or not asset_ids:
            return 0
        self.push_undo()
        if insert_after is None:
            pos = (
                self.selected_frame_index + 1
                if 0 <= self.selected_frame_index < len(clip.frames)
                else len(clip.frames)
            )
        else:
            pos = max(0, min(insert_after + 1, len(clip.frames)))

        new_entries = [AnimationFrameEntry(asset_id=aid) for aid in asset_ids]
        clip.frames[pos:pos] = new_entries
        self.selected_frame_index = pos + len(new_entries) - 1
        self.sync_playhead_to_selected_frame()
        self.mark_dirty()
        return len(new_entries)

    def duplicate_frame(self, index: int) -> bool:
        """Duplicate frame ``index`` in the active clip."""
        clip = self.active_clip
        if clip is None or not (0 <= index < len(clip.frames)):
            return False
        self.push_undo()
        clip.frames.insert(index + 1, clip.frames[index].clone())
        self.selected_frame_index = index + 1
        self.sync_playhead_to_selected_frame()
        self.mark_dirty()
        return True

    def delete_frame(self, index: int) -> bool:
        """Remove frame ``index`` from the active clip."""
        clip = self.active_clip
        if clip is None or not (0 <= index < len(clip.frames)):
            return False
        self.push_undo()
        clip.frames.pop(index)
        if not clip.frames:
            self.selected_frame_index = -1
            self.is_playing = False
        else:
            self.selected_frame_index = min(index, len(clip.frames) - 1)
        self.sync_playhead_to_selected_frame()
        self.mark_dirty()
        return True

    def move_frame(self, index: int, delta: int) -> bool:
        """Move frame ``index`` by ``delta`` (-1 left, +1 right)."""
        clip = self.active_clip
        target = index + delta
        if (
            clip is None
            or not (0 <= index < len(clip.frames))
            or not (0 <= target < len(clip.frames))
            or delta == 0
        ):
            return False
        self.push_undo()
        frame = clip.frames.pop(index)
        clip.frames.insert(target, frame)
        self.selected_frame_index = target
        self.sync_playhead_to_selected_frame()
        self.mark_dirty()
        return True

    def to_dict(self) -> dict[str, Any]:
        """Serialize to ``plyunit``-compatible ``animations.json`` format.

        ``"group"`` (when set) and ``"animations"`` are always emitted first
        so shallow probe scanners (``classify_json``) recognize the file.
        Frame ``duration`` and ``source_rect`` are omitted when inherited.
        """
        root: dict[str, Any] = {}
        if self.group is not None and self.group.strip():
            root["group"] = self.group.strip()

        animations_out: dict[str, Any] = {}
        for clip_name, clip in self.clips.items():
            default_cfg: dict[str, Any] = {
                "duration": round(
                    max(MIN_FRAME_DURATION, float(clip.default_duration)), 6
                )
            }
            if clip.default_source_rect is not None:
                default_cfg["source_rect"] = list(clip.default_source_rect)

            frames_out: list[dict[str, Any]] = []
            for frame in clip.frames:
                frame_cfg: dict[str, Any] = {"asset_id": frame.asset_id}
                if frame.duration is not None:
                    frame_cfg["duration"] = round(
                        max(MIN_FRAME_DURATION, float(frame.duration)), 6
                    )
                if frame.source_rect is not None:
                    frame_cfg["source_rect"] = list(frame.source_rect)
                frames_out.append(frame_cfg)

            animations_out[clip_name] = {
                "loop": clip.loop,
                "speed": round(max(MIN_FRAME_DURATION, float(clip.speed)), 6),
                "paused": clip.paused,
                "default": default_cfg,
                "frames": frames_out,
            }

        root["animations"] = animations_out
        return root

    @classmethod
    def from_dict(
        cls, data: dict[str, Any], *, path: Path | None = None
    ) -> AnimationDocument:
        """Build an :class:`AnimationDocument` from parsed JSON data."""
        raw_group = data.get("group")
        group = (
            raw_group.strip()
            if isinstance(raw_group, str) and raw_group.strip()
            else None
        )

        clips: dict[str, AnimationClipEntry] = {}
        raw_animations = data.get("animations")
        if isinstance(raw_animations, dict):
            for clip_name, clip_data in raw_animations.items():
                if not isinstance(clip_name, str) or not isinstance(clip_data, dict):
                    continue
                default_cfg = clip_data.get("default")
                if not isinstance(default_cfg, dict):
                    default_cfg = {}

                default_duration = _positive_float(
                    default_cfg.get("duration"), DEFAULT_FRAME_DURATION
                )
                default_source_rect = _parse_rect4i(default_cfg.get("source_rect"))

                frames: list[AnimationFrameEntry] = []
                raw_frames = clip_data.get("frames")
                if isinstance(raw_frames, list):
                    for frame_data in raw_frames:
                        if not isinstance(frame_data, dict):
                            continue
                        asset_id = frame_data.get("asset_id")
                        if not isinstance(asset_id, str):
                            continue
                        raw_dur = frame_data.get("duration")
                        frame_dur = (
                            _positive_float(raw_dur, default_duration)
                            if raw_dur is not None
                            else None
                        )
                        frame_rect = _parse_rect4i(frame_data.get("source_rect"))
                        frames.append(
                            AnimationFrameEntry(
                                asset_id=asset_id,
                                duration=frame_dur,
                                source_rect=frame_rect,
                            )
                        )

                clips[clip_name] = AnimationClipEntry(
                    name=clip_name,
                    loop=bool(clip_data.get("loop", True)),
                    speed=_positive_float(clip_data.get("speed"), 1.0),
                    paused=bool(clip_data.get("paused", False)),
                    default_duration=default_duration,
                    default_source_rect=default_source_rect,
                    frames=frames,
                )

        first_clip = next(iter(clips), None)
        first_frame = 0 if (first_clip is not None and clips[first_clip].frames) else -1
        return cls(
            kind=DocumentKind.ANIMATION,
            file_path=path,
            group=group,
            clips=clips,
            active_clip_name=first_clip,
            selected_frame_index=first_frame,
        )

    @classmethod
    def new_empty(
        cls, path: Path | None = None, *, group: str | None = None
    ) -> AnimationDocument:
        """Create a new animation document with a starter ``idle`` clip."""
        return cls(
            kind=DocumentKind.ANIMATION,
            file_path=path,
            group=group,
            clips={"idle": AnimationClipEntry(name="idle")},
            active_clip_name="idle",
            selected_frame_index=-1,
        )

    @classmethod
    def load_from_file(cls, path: Path) -> AnimationDocument:
        """Load an animation document from disk."""
        resolved = path.resolve()
        raw = read_json_safe(resolved)
        if raw is None:
            raise ValueError(f"Failed to read animation JSON: {resolved}")
        return cls.from_dict(raw, path=resolved)

    def save(self, path: Path | None = None) -> Path:
        """Write the animation document to disk atomically."""
        target = path or self.file_path
        if target is None:
            raise ValueError("Animation document has no save path")
        resolved = target.resolve()
        if not write_json_atomic(resolved, self.to_dict()):
            raise OSError(f"Failed to write animation file: {resolved}")
        self.file_path = resolved
        self.is_dirty = False
        return resolved
