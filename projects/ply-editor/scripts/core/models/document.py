"""Editor document contract and per-tab camera state."""

from __future__ import annotations

import contextlib
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Protocol, Self
from uuid import uuid4

__all__ = ("CameraState", "Document", "DocumentKind", "TextureHandlePort")


class TextureHandlePort(Protocol):
    """Minimal texture-handle surface required by pure document models."""

    texture_id: str
    source_rect: tuple[float, float, float, float]

    def derive(
        self,
        *,
        texture_id: str,
        parent_id: str,
        source_rect: tuple[float, float, float, float],
    ) -> Any: ...


class DocumentKind(Enum):
    """Document types that can be opened as tabs.

    Values are persisted in ``.ply-editor/editor.json``, so do not change
    them without migration.
    """

    MAP = "map"
    IMAGE = "image"
    ANIMATION = "animation"


@dataclass(slots=True)
class CameraState:
    """Per-tab camera position so switching tabs preserves the viewport."""

    x: float = 0.0
    y: float = 0.0
    zoom: float = 2.0

    def to_dict(self) -> dict[str, Any]:
        return {"x": self.x, "y": self.y, "zoom": self.zoom}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        out = cls()
        with contextlib.suppress(TypeError, ValueError):
            out.x = float(data.get("x", out.x))
            out.y = float(data.get("y", out.y))
            out.zoom = float(data.get("zoom", out.zoom))
        if not (0.01 <= out.zoom <= 64.0):
            out.zoom = 2.0
        return out


@dataclass(slots=True, kw_only=True)
class Document(ABC):
    """Minimum capabilities required for tab content."""

    kind: DocumentKind
    camera: CameraState = field(default_factory=CameraState)
    pending_close: bool = field(default=False)
    is_dirty: bool = field(default=False, init=False)
    session_id: str = field(default_factory=lambda: uuid4().hex, init=False)

    def mark_dirty(self) -> None:
        """Mark that there are unsaved changes."""
        self.is_dirty = True

    def clear_dirty(self) -> None:
        """Clear the unsaved-changes flag."""
        self.is_dirty = False

    @property
    def dirty(self) -> bool:
        return self.is_dirty

    @property
    @abstractmethod
    def path(self) -> Path | None:
        """File location on disk, or ``None`` when never saved."""

    @property
    @abstractmethod
    def title(self) -> str:
        """Short name for the tab label."""

    @abstractmethod
    def save(self, path: Path | None = None) -> Path:
        """Write the document to disk."""

    @property
    def tooltip(self) -> str:
        return str(self.path) if self.path else "Never saved"

    def label(self, *, unique_suffix: str = "") -> str:
        mark = " *" if self.dirty else ""
        name = self.title
        if unique_suffix:
            name = f"{name} ({unique_suffix})"
        return f"{name}{mark}"
