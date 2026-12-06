"""Animation frame and clip schemas."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from .exceptions import AnimationValidationError

if TYPE_CHECKING:
    from plyunit.handler import Texture2D


@dataclass(slots=True)
class AnimationFrame:
    """Representation of a single frame in an animation clip."""

    asset_id: str | None = None
    texture: Texture2D | None = None
    source_rect: tuple[float, float, float, float] | None = None
    duration: float = 0.1

    def __post_init__(self) -> None:
        """Validate frame consistency after initialization."""
        if self.asset_id is None and self.texture is None:
            raise AnimationValidationError(
                "animation frame requires either asset_id or texture"
            )

        if self.duration <= 0:
            raise AnimationValidationError("animation frame duration must be > 0")


@dataclass(slots=True)
class AnimationClip:
    """An animation clip holding a set of frames and their metadata."""

    name: str
    frames: list[AnimationFrame]
    loop: bool = True
    speed: float = 1.0
    paused: bool = False

    def __post_init__(self) -> None:
        """Validate clip consistency after initialization."""
        if not self.frames:
            raise AnimationValidationError("animation clip requires at least 1 frame")
        if self.speed <= 0:
            raise AnimationValidationError("animation clip speed must be > 0")
