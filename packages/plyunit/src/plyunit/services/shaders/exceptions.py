"""Domain-specific exceptions for the shaders service."""

from __future__ import annotations


class ShaderError(Exception):
    """Base exception for shader loading and uniform errors."""
