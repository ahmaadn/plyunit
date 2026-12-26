"""Core animation management service."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from plyunit.core.units.service_unit import ServiceUnit
from plyunit.utils.io import read_json

from ._models import AnimationClip, AnimationFrame


class Animations(ServiceUnit):
    """Service that provides and manages animations in the plyunit game engine."""

    def __init__(self, asset_base_path: Path = Path("")) -> None:
        """Initialize the animation manager with empty storage."""
        super().__init__("Animations", tags={"service", "animations"})
        self.clips: dict[str, AnimationClip] = {}
        self.groups: dict[str, set[str]] = defaultdict(set)
        self._clip_to_group: dict[str, str] = {}

        self.base_path = asset_base_path

    def add_clip(self, clip: AnimationClip, *, group: str | None = None) -> None:
        """Add a new animation clip to the storage."""
        self.clips[clip.name] = clip
        if group:
            self.groups[group].add(clip.name)
            self._clip_to_group[clip.name] = group

    def get_clip(self, name: str) -> AnimationClip:
        """Get an animation clip by name."""
        return self.clips[name]

    def get_clips_by_group(self, group: str) -> dict[str, AnimationClip]:
        """Get all animation clips in a group."""
        clip_names = self.groups.get(group, set())
        return {name: self.clips[name] for name in clip_names}

    def is_clip_in_group(self, clip_name: str, group: str) -> bool:
        """Check whether an animation clip belongs to a given group."""
        return clip_name in self.groups.get(group, set())

    def load_animation(self, animation_data: dict) -> None:
        """Load a set of animations from a configuration dictionary."""
        for clip_name, clip_data in animation_data.get("animations", {}).items():
            frames = []

            default_cfg = clip_data.get("default", {})
            default_duration = default_cfg.get("duration")
            default_source_rect = default_cfg.get("source_rect", None)

            for frame_data in clip_data.get("frames", []):
                dur = frame_data.get("duration", default_duration)
                if dur is None:
                    raise ValueError(
                        f"animation clip {clip_name!r} frame missing 'duration'"
                    )
                frame = AnimationFrame(
                    asset_id=frame_data.get("asset_id"),
                    source_rect=frame_data.get("source_rect", default_source_rect),
                    duration=dur,
                )
                frames.append(frame)

            if frames:
                clip = AnimationClip(
                    name=clip_name,
                    frames=frames,
                    loop=clip_data.get("loop", True),
                    speed=clip_data.get("speed", 1.0),
                    paused=clip_data.get("paused", False),
                )

                group_id = animation_data.get("group")
                self.add_clip(clip, group=group_id)

    def load(self, file_path: str) -> None:
        """Load animations from a JSON file on disk (or mounted VFS)."""
        self.load_animation(
            read_json(self.base_path / file_path, base_dir=self.base_path)
        )

    def set_base_path(self, base_path: Path) -> None:
        """Set the base path for resolving frame asset_id values."""
        self.base_path = base_path

    def clear(self) -> None:
        """Remove all animation clips and groups from the runtime."""
        self.clips.clear()
        self.groups.clear()
        self._clip_to_group.clear()
