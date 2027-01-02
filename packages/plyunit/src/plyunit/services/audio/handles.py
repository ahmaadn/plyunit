"""Thin uniform resource handles for audio assets owned by Audio."""

from __future__ import annotations

from dataclasses import dataclass, field

__all__ = ("Music", "Sound")


@dataclass(slots=True, eq=False)
class Sound:
    """Thin handle pointing to a sound asset owned by ``Audio``."""

    asset_id: str
    uid: str | None = None
    generation: int = 0
    default_volume: float = 1.0
    group: str | None = None
    _valid: bool = field(default=True, repr=False)

    @property
    def is_valid(self) -> bool:
        """Return True while this handle references a live sound asset."""
        return self._valid


@dataclass(slots=True, eq=False)
class Music:
    """Thin handle pointing to a music stream asset owned by ``Audio``."""

    asset_id: str
    uid: str | None = None
    generation: int = 0
    default_volume: float = 1.0
    default_loop: bool = True
    group: str | None = None
    _valid: bool = field(default=True, repr=False)

    @property
    def is_valid(self) -> bool:
        """Return True while this handle references a live music asset."""
        return self._valid
