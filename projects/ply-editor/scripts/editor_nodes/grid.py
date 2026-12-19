"""Editor-only world grid overlay node (skeleton matching REFACTOR.md)."""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ("EditorGrid",)


@dataclass(slots=True)
class EditorGrid:
    """Configuration state for a future world-space tile/chunk grid overlay."""

    cell_size: int = 16
    chunk_size: int = 16
    visible: bool = True
