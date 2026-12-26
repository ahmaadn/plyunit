"""Domain-specific exceptions for the timers service."""

from __future__ import annotations


class TimerError(Exception):
    """Base exception for timer scheduling and coroutine errors."""
