"""Core animation management service backed by vfs:// and typed AssetRegistry."""

from __future__ import annotations

from collections import defaultdict
from types import MappingProxyType
from typing import Any

from plyunit.core.units.service_unit import ServiceUnit
from plyunit.utils.asset_registry import AssetRegistry
from plyunit.utils.io import read_json, resolve_asset_uri
from plyunit.utils.vfs_uri import default_asset_id_from_path, validate_asset_id

from ._models import AnimationClip, AnimationFrame


def _dispose_clip(clip: AnimationClip) -> None:
    clip._valid = False


class Animations(ServiceUnit):
    """Service that provides and manages animation clips with strict ID rules."""

    def __init__(self) -> None:
        """Initialize the animation manager with empty storage."""
        super().__init__("Animations", tags={"service", "animations"})
        self._registry: AssetRegistry[AnimationClip, AnimationClip] = AssetRegistry(
            "animation"
        )
        self.groups: dict[str, set[str]] = defaultdict(set)
        self._clip_to_group: dict[str, str] = {}

    @property
    def clips(self) -> MappingProxyType[str, AnimationClip]:
        """Read-only view of all registered root and sub-asset animation clips."""
        merged: dict[str, AnimationClip] = dict(self._registry.aliases)
        for (root_id, sub_id), clip in self._registry.sub_assets.items():
            merged[f"{root_id}#{sub_id}"] = clip
        return MappingProxyType(merged)

    def _update_group(self, clip_id: str, group: str | None) -> None:
        old_group = self._clip_to_group.pop(clip_id, None)
        if old_group is not None:
            members = self.groups.get(old_group)
            if members is not None:
                members.discard(clip_id)
                if not members:
                    self.groups.pop(old_group, None)
        if group:
            self.groups[group].add(clip_id)
            self._clip_to_group[clip_id] = group

    def add_clip(
        self,
        clip: AnimationClip,
        *,
        group: str | None = None,
        replace: bool = False,
    ) -> AnimationClip:
        """Register an animation clip, failing fast on duplicates unless ``replace``."""
        root_id, sub_id = validate_asset_id(clip.asset_id, allow_fragment=True)
        clip._valid = True
        if sub_id is not None:
            if not self._registry.has(root_id):
                self._registry.register(
                    root_id,
                    dedup_key=None,
                    uid=clip.uid,
                    factory=lambda: clip,
                    make_handle=lambda _aid, _uid, gen, c: c,
                    dispose=lambda _c: None,
                    replace=False,
                )
            gen = self._registry.get_generation(root_id) or 0
            clip.generation = gen
            self._registry.register_sub_asset(root_id, sub_id, clip, replace=replace)
            self._update_group(f"{root_id}#{sub_id}", group)
            return clip

        def _make_handle(
            aid: str, uid: str | None, gen: int, c: AnimationClip
        ) -> AnimationClip:
            c.asset_id = aid
            c.uid = uid
            c.generation = gen
            c._valid = True
            return c

        registered = self._registry.register(
            root_id,
            dedup_key=None,
            uid=clip.uid,
            factory=lambda: clip,
            make_handle=_make_handle,
            dispose=_dispose_clip,
            replace=replace,
        )
        self._update_group(root_id, group)
        return registered

    def get_clip(self, asset_id: str) -> AnimationClip:
        """Get an animation clip by ``asset_id`` (supports ``doc#clip`` and ``uid://``)."""
        if asset_id.startswith("uid://"):
            rel_path, sub, _ = resolve_asset_uri(asset_id)
            doc_id = default_asset_id_from_path(rel_path)
            asset_id = f"{doc_id}#{sub}" if sub else doc_id
        return self._registry.get(asset_id)

    def get_clips_by_group(self, group: str) -> dict[str, AnimationClip]:
        """Get all animation clips in a group."""
        clip_ids = self.groups.get(group, set())
        return {cid: self.get_clip(cid) for cid in clip_ids}

    def is_clip_in_group(self, asset_id: str, group: str) -> bool:
        """Check whether an animation clip belongs to a given group."""
        return asset_id in self.groups.get(group, set())

    def load_animation(
        self,
        animation_data: dict[str, Any],
        *,
        doc_id: str | None = None,
        uid: str | None = None,
        replace: bool = False,
    ) -> tuple[AnimationClip, ...]:
        """Load animations from a configuration dict, failing fast on duplicates."""
        group_id = animation_data.get("group")
        loaded: list[AnimationClip] = []
        for clip_name, clip_data in animation_data.get("animations", {}).items():
            frames: list[AnimationFrame] = []
            default_cfg = clip_data.get("default", {})
            default_duration = default_cfg.get("duration")
            default_source_rect = default_cfg.get("source_rect", None)

            for frame_data in clip_data.get("frames", []):
                dur = frame_data.get("duration", default_duration)
                if dur is None:
                    raise ValueError(
                        f"animation clip {clip_name!r} frame missing 'duration'"
                    )
                frame_asset_id = frame_data.get("asset_id")
                if frame_asset_id is not None:
                    validate_asset_id(frame_asset_id, allow_fragment=True)
                frame = AnimationFrame(
                    asset_id=frame_asset_id,
                    source_rect=frame_data.get("source_rect", default_source_rect),
                    duration=dur,
                )
                frames.append(frame)

            if not frames:
                raise ValueError(f"animation clip {clip_name!r} has no frames")

            explicit_id = clip_data.get("id")
            if explicit_id:
                clip_id = str(explicit_id)
            elif doc_id is not None:
                clip_id = f"{doc_id}#{clip_name}"
            else:
                clip_id = clip_name

            clip = AnimationClip(
                name=clip_name,
                frames=frames,
                loop=clip_data.get("loop", True),
                speed=clip_data.get("speed", 1.0),
                paused=clip_data.get("paused", False),
                asset_id=clip_id,
                uid=uid,
            )
            loaded.append(self.add_clip(clip, group=group_id, replace=replace))
        return tuple(loaded)

    def load(self, uri: str, *, replace: bool = False) -> tuple[AnimationClip, ...]:
        """Load animations from a ``vfs://`` or ``uid://`` JSON URI."""
        rel_path, _, uid = resolve_asset_uri(uri)
        doc_id = default_asset_id_from_path(rel_path)
        return self.load_animation(
            read_json(uri), doc_id=doc_id, uid=uid, replace=replace
        )

    def clear(self) -> None:
        """Remove all animation clips and groups from the runtime."""
        self._registry.clear(dispose=_dispose_clip)
        self.groups.clear()
        self._clip_to_group.clear()
