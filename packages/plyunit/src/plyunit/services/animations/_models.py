"""Animation frame and clip schemas."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from .exceptions import AnimationValidationError

if TYPE_CHECKING:
    from plyunit.handler import Texture2D


@dataclass(slots=True)
class AnimationFrame:
    """Representation of a single frame in an animation clip."""

    duration: float
    asset_id: str | None = None
    texture: Texture2D | None = None
    source_rect: tuple[float, float, float, float] | None = None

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
    """An animation clip holding frames and uniform asset-handle metadata."""

    name: str
    frames: list[AnimationFrame]
    loop: bool = True
    speed: float = 1.0
    paused: bool = False
    asset_id: str = ""
    uid: str | None = None
    generation: int = 0
    _valid: bool = field(default=True, repr=False)

    @property
    def is_valid(self) -> bool:
        """Return True while this clip remains live in ``Animations``."""
        return self._valid

    def __post_init__(self) -> None:
        """Validate clip consistency and default ``asset_id`` from ``name``."""
        if not self.frames:
            raise AnimationValidationError("animation clip requires at least 1 frame")
        if self.speed <= 0:
            raise AnimationValidationError("animation clip speed must be > 0")
        if not self.asset_id:
            self.asset_id = self.name
