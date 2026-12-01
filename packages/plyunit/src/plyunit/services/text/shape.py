"""Text templates, shaped glyph data, and shaping-cache helpers."""

from __future__ import annotations

import math
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    import numpy as np
    import numpy.typing as npt

    from plyunit.handler import Texture2D

RESERVED_FONT_NAME: Final = "default"
"""Name of the borrowed built-in font; cannot be overridden."""


@dataclass(frozen=True)
class ShapedText:
    """Reusable glyph quads relative to the pen origin.

    Attributes:
        offsets_xy: Read-only float32 glyph positions with shape ``(n, 2)``.
        sizes_wh: Read-only float32 glyph sizes with shape ``(n, 2)``.
        uv_rects: Read-only normalized atlas UVs with shape ``(n, 4)``.
        texture: Borrowed font-atlas handle. The font must remain loaded while
            these quads are queued or drawn.
        total_width: Maximum line advance, excluding trailing letter spacing.
        total_height: Line count multiplied by the requested font size.
    """

    offsets_xy: npt.NDArray[np.float32]
    sizes_wh: npt.NDArray[np.float32]
    uv_rects: npt.NDArray[np.float32]
    texture: Texture2D
    total_width: float
    total_height: float


@dataclass(frozen=True)
class TemplateText:
    """Font and layout settings for a named text style.

    Attributes:
        font_name: Registered font name.
        spacing: Extra pixels between characters, or ``None`` for size-derived
            spacing.
        font_size: Positive target font size in pixels.
    """

    font_name: str
    spacing: float | None
    font_size: int


type TemplateConfig = Mapping[str, Mapping[str, str | int | float | None]]
"""JSON-compatible template settings, keyed by template name."""

BASE_TEMPLATE_NAME = "base"
DEFAULT_TEMPLATE_SIZE = 16
SPACING_DIVISOR = 10.0

_DEFAULT_TEMPLATE_SIZES: Mapping[str, int] = {
    "base": 16,
    "small": 12,
    "medium": 16,
    "large": 24,
    "huge": 32,
}

type ShapeKey = tuple[str, str, int, float]
"""Effective font name, string, font size, and letter spacing."""


def build_default_templates() -> dict[str, TemplateText]:
    """Build independent built-in templates for one text service."""
    return {
        name: TemplateText(font_name=RESERVED_FONT_NAME, spacing=None, font_size=size)
        for name, size in _DEFAULT_TEMPLATE_SIZES.items()
    }


def validate_font_size(font_size: int) -> int:
    """Return a positive font size.

    Args:
        font_size: Requested size in pixels.

    Returns:
        The validated size.

    Raises:
        ValueError: If the size is not a positive integer.
    """
    if not isinstance(font_size, int) or font_size <= 0:
        raise ValueError("font_size must be a positive integer")
    return font_size


def resolve_spacing(
    spacing: float | None, template_spacing: float | None, font_size: int
) -> float:
    """Resolve explicit, template, or size-derived letter spacing.

    Args:
        spacing: Per-call override; zero is an explicit override.
        template_spacing: Template setting used when the override is absent.
        font_size: Positive target size in pixels.

    Returns:
        Finite extra pixels between characters.

    Raises:
        ValueError: If the resulting spacing is not finite.
    """
    gap = spacing if spacing is not None else template_spacing
    if gap is None:
        gap = font_size / SPACING_DIVISOR
    gap = float(gap)
    if not math.isfinite(gap):
        raise ValueError("spacing must be finite")
    return gap


class ShapeCache:
    """Bounded least-recently-used cache of shaped text."""

    def __init__(self, maxsize: int = 256) -> None:
        """Initialize the cache.

        Args:
            maxsize: Maximum entries; zero disables caching.

        Raises:
            ValueError: If the capacity is negative.
        """
        if maxsize < 0:
            raise ValueError("shape cache capacity must not be negative")
        self._maxsize = maxsize
        self._store: OrderedDict[ShapeKey, ShapedText] = OrderedDict()

    def get(self, key: ShapeKey) -> ShapedText | None:
        """Return a cached shape, refreshing its recency, or ``None`` on a miss."""
        value = self._store.get(key)
        if value is not None:
            self._store.move_to_end(key)
        return value

    def set(self, key: ShapeKey, value: ShapedText) -> None:
        """Store a shape, evicting the least recently used entry if necessary."""
        if self._maxsize == 0:
            return
        self._store[key] = value
        self._store.move_to_end(key)
        if len(self._store) > self._maxsize:
            self._store.popitem(last=False)

    def clear(self) -> None:
        """Discard all cached shapes."""
        self._store.clear()


__all__ = (
    "BASE_TEMPLATE_NAME",
    "DEFAULT_TEMPLATE_SIZE",
    "RESERVED_FONT_NAME",
    "ShapeCache",
    "ShapeKey",
    "ShapedText",
    "TemplateConfig",
    "TemplateText",
    "build_default_templates",
    "resolve_spacing",
    "validate_font_size",
)
