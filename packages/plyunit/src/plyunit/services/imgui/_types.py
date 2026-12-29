"""Internal and shared type definitions for the ImGui service."""

from __future__ import annotations

from collections.abc import Callable

type DrawCallback = Callable[[], None]
"""Type of argument-less callables that draw one ImGui panel."""
