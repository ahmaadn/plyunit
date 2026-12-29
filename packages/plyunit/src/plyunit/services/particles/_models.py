"""Spritesheet animation schemas for the particles service."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from plyunit.native import NativeBuffer


@dataclass(frozen=True, slots=True)
class SpriteSheetAnimation:
    """Cached frame table for animated particle spritesheets.

    Attributes:
        frames: Ordered ``Texture2D`` handles for each animation frame.
        rects: Read-only contiguous ``(num_frames, 4)`` f32 ``NativeBuffer``.
        multi_texture: ``True`` when frames do not share one GPU texture handle.
        asset_id: Registered spritesheet or root asset ID in ``Assets``, if any.
        region_ids: Ordered region/asset IDs in ``Assets``, if resolved by ID.
        grid_spec: ``(frame_count, sheet_cols, frame_size, frame_origin)`` for
            grid-sliced spritesheets resolved by asset ID.
    """

    frames: tuple[Any, ...]
    rects: NativeBuffer
    multi_texture: bool
    asset_id: str | None = None
    region_ids: tuple[str, ...] | None = None
    grid_spec: tuple[int, int, tuple[float, float], tuple[float, float]] | None = None

    @property
    def frame_count(self) -> int:
        """Number of frames in this spritesheet animation."""
        return len(self.frames)
