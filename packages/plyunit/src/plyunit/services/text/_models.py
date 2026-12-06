"""Shaped text and template components."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np
    import numpy.typing as npt

    from plyunit.handler import Texture2D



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


