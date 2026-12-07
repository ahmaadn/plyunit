"""Display, scaling, texture-filter, and viewport types for the window service."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

__all__ = (
    "DisplayMode",
    "ScaleMode",
    "Viewport",
)


class DisplayMode(StrEnum):
    """Supported native window presentation modes."""

    WINDOWED = "windowed"
    BORDERLESS = "borderless"
    FULLSCREEN = "fullscreen"


class ScaleMode(StrEnum):
    """Virtual-canvas scaling policies inside the physical window."""

    LETTERBOX = "letterbox"
    INTEGER = "integer"
    STRETCH = "stretch"
    EXPAND = "expand"


@dataclass(frozen=True, slots=True)
class Viewport:
    """Computed destination rectangle and scale factors inside the window."""

    x: float
    y: float
    width: float
    height: float
    scale_x: float
    scale_y: float
