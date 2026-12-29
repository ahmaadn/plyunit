"""Domain-specific exceptions for the animations service."""

from __future__ import annotations


class AnimationError(Exception):
    """Base exception for animation service errors."""


class AnimationValidationError(AnimationError, ValueError):
    """Raised when an animation frame or clip configuration is invalid."""
