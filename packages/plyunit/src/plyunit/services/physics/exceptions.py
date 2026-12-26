"""Domain-specific exceptions for the physics service."""

from __future__ import annotations


class PhysicsError(Exception):
    """Base exception for physics service errors."""


class PhysicsValidationError(PhysicsError, ValueError):
    """Raised when physics configuration, shape, filter, or step inputs are invalid."""
