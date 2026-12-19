"""Domain-specific exception hierarchy for ply-editor."""

from __future__ import annotations

from scripts.core.node_ref import NodeRef

__all__ = (
    "AssetError",
    "EditorError",
    "NodeNotFoundError",
    "ProjectError",
    "UnsupportedFileVersionError",
)


class EditorError(Exception):
    """Base exception for all editor domain errors."""


class ProjectError(EditorError):
    """Failure while opening, preparing, or saving a project."""


class AssetError(EditorError):
    """Failure while loading, renaming, or reloading an asset."""


class NodeNotFoundError(EditorError):
    """Raised when a command references a node or component that does not exist."""

    def __init__(self, ref: NodeRef, *, detail: str = "") -> None:
        msg = f"Node uid={ref.uid} not found"
        if detail:
            msg = f"{msg}: {detail}"
        super().__init__(msg)
        self.ref = ref


class UnsupportedFileVersionError(EditorError):
    """Raised when loading a serialized file newer than the editor supports."""

    def __init__(self, version: int, current: int) -> None:
        super().__init__(
            f"Unsupported file version {version} (editor supports up to {current})."
        )
        self.version = version
        self.current = current
