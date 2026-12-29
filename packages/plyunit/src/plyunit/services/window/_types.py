"""Display, scaling, texture-filter, and viewport types for the window service."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

__all__ = (
    "DisplayMode",
    "ScaleMode",
    "StretchMode",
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


class StretchMode(StrEnum):
    """How virtual coordinates map onto the physical window framebuffer.

    - ``VIEWPORT``: renders to an offscreen ``RenderTexture`` sized to
      ``virtual_size``, then blits that texture to ``viewport`` (best for
      pixel-art games).
    - ``CANVAS_ITEMS``: renders directly to the physical backbuffer at native
      window resolution using a viewport transform and scissor clip (like
      Godot's ``canvas_items`` mode — keeps shapes, lines, meshes, and fonts
      razor-sharp at any window size or fullscreen).
    """

    VIEWPORT = "viewport"
    CANVAS_ITEMS = "canvas_items"


@dataclass(frozen=True, slots=True)
class Viewport:
    """Computed destination rectangle and scale factors inside the window."""

    x: float
    y: float
    width: float
    height: float
    scale_x: float
    scale_y: float
