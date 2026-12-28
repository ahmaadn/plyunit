"""Enumerations for the rendering pipeline: kinds, blend modes, and layers."""

from __future__ import annotations

from enum import Enum, IntEnum, auto

__all__ = ("BlendMode", "RenderKind")


class RenderKind(Enum):
    """Kind of payload stored in a ``RenderItem``.

    Attributes:
        SPRITE: A single sprite.
        SPRITE_BATCH: Many sprites batched together.
        TEXT: Text rendered through a font.
        CUSTOM: Custom draw call (Callable).
    """

    SPRITE = auto()
    SPRITE_BATCH = auto()
    TEXT = auto()
    MESH = auto()
    CUSTOM = auto()


class BlendMode(IntEnum):
    """Supported blend modes (values align with raylib constants).

    Attributes:
        ALPHA: Standard alpha blending.
        ADDITIVE: Addition (light/glow effects).
        MULTIPLIED: Multiplication (shadow/darken effects).
        ADD_COLORS: Pure color addition.
        SUBTRACT_COLORS: Color subtraction.
        ALPHA_PREMULTIPLY: Premultiplied alpha.
        CUSTOM: Custom blend mode (configured via raylib).
        CUSTOM_SEPARATE: Custom blend mode with separate RGB/alpha parameters.
    """

    ALPHA = 0
    ADDITIVE = 1
    MULTIPLIED = 2
    ADD_COLORS = 3
    SUBTRACT_COLORS = 4
    ALPHA_PREMULTIPLY = 5
    CUSTOM = 6
    CUSTOM_SEPARATE = 7
