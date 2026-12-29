"""Pure file-tree data models shared between FileTreeService and UI."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

__all__ = ("DirEntry", "FileEntry", "FileKind")


class FileKind(Enum):
    """The role of a file inside the editor."""

    IMAGE = "image"
    MAP = "map"
    ANIMATION = "animation"
    SIDECAR = "sidecar"
    OTHER = "other"
    FONT = "font"
    AUDIO = "audio"

    @property
    def is_openable(self) -> bool:
        """True when clicking this file opens a document tab."""
        return self not in (
            FileKind.OTHER,
            FileKind.AUDIO,
            FileKind.FONT,
        )

    @property
    def is_relevant(self) -> bool:
        """True when the file shows in 'editor files only' mode."""
        return self is not FileKind.OTHER


@dataclass(slots=True)
class FileEntry:
    """One file entry in the explorer tree."""

    name: str
    path: Path
    relative: str
    suffix: str
    kind: FileKind = FileKind.OTHER
    asset_id: str | None = None

    @property
    def is_openable(self) -> bool:
        if self.kind is FileKind.SIDECAR:
            return self.asset_id is not None
        return self.kind.is_openable


@dataclass(slots=True)
class DirEntry:
    """One directory node in the explorer tree."""

    name: str
    relative: str
    children: dict[str, DirEntry] = field(default_factory=dict)
    files: list[FileEntry] = field(default_factory=list)
    is_open: bool = field(default=False, init=False)

    def iter_files(self) -> Iterator[FileEntry]:
        yield from self.files
        for child in self.children.values():
            yield from child.iter_files()

    def total_files(self, *, relevant_only: bool = False) -> int:
        if not relevant_only:
            return sum(1 for _ in self.iter_files())
        return sum(1 for f in self.iter_files() if f.kind.is_relevant)

    def has_relevant(self) -> bool:
        return any(f.kind.is_relevant for f in self.iter_files())
