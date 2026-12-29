"""Domain-specific exception hierarchy for ply-editor."""

from __future__ import annotations

__all__ = (
    "AssetError",
    "EditorError",
    "MapSchemaError",
    "ProjectError",
)


class EditorError(Exception):
    """Base exception for all editor domain errors."""


class ProjectError(EditorError):
    """Failure while opening, preparing, or saving a project."""


class AssetError(EditorError):
    """Failure while loading, renaming, or reloading an asset."""


class MapSchemaError(EditorError):
    """Raised when a tilemap JSON payload is invalid or corrupt."""
