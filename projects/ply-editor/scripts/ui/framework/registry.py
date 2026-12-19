"""Decorator registries for panels and menus."""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

__all__ = (
    "clear_registries",
    "panel_types",
    "register_panel",
)

P = TypeVar("P", bound=type)

_PANELS: dict[str, type] = {}


def register_panel(panel_id: str) -> Callable[[P], P]:
    """Register a panel class under ``panel_id``."""

    def decorator(cls: P) -> P:
        _PANELS[panel_id] = cls
        return cls

    return decorator


def panel_types() -> dict[str, type]:
    """Return a snapshot of all registered panel classes."""
    return dict(_PANELS)


def clear_registries() -> None:
    """Clear registered panels (primarily for unit tests)."""
    _PANELS.clear()
