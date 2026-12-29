"""Shaped text and template components."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from plyunit.handler import Texture2D
    from plyunit.native import NativeBuffer


@dataclass(frozen=True)
class ShapedText:
    """Reusable glyph quads relative to the pen origin.

    Attributes:
        offsets_xy: Read-only f32 ``NativeBuffer`` with shape ``(n, 2)``.
        sizes_wh: Read-only f32 ``NativeBuffer`` with shape ``(n, 2)``.
        uv_rects: Read-only normalized atlas UVs with shape ``(n, 4)``.
        texture: Borrowed font-atlas handle. The font must remain loaded while
            these quads are queued or drawn.
        total_width: Maximum line advance, excluding trailing letter spacing.
        total_height: Line count multiplied by the requested font size.
    """

    offsets_xy: NativeBuffer
    sizes_wh: NativeBuffer
    uv_rects: NativeBuffer
    texture: Texture2D
    total_width: float
    total_height: float


@dataclass(frozen=True)
class TemplateText:
    """Font and layout settings for a named text style."""

    font_name: str
    spacing: float | None
    font_size: int
