"""Domain-specific exceptions for the tilemap service."""

from __future__ import annotations


class TileMapError(Exception):
    """Base exception for tilemap-related errors."""


class TileEncodingError(TileMapError, KeyError):
    """Raised when an unknown tile array encoding or decoding format is requested."""


class TileMapShapeError(TileMapError, ValueError):
    """Raised when a baked tilemap physics shape has an unsupported kind."""
