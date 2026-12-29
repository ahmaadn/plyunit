"""Exceptions for :mod:`plyunit.services.user_storage`."""

from __future__ import annotations

__all__ = ("PathTraversalError", "UserStorageError")


class UserStorageError(Exception):
    """Base exception raised by :class:`UserStorage`."""


class PathTraversalError(UserStorageError, ValueError):
    """Raised when a relative path escapes the configured storage root."""
