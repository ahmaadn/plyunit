"""Queue for non-sprite render items (text, custom).

Sprites are written directly to
:class:`~plyunit.rendering.frame_buffer.FrameBuffer`.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .enum import RenderKind

if TYPE_CHECKING:
    from .canvas import Canvas2D


@dataclass(slots=True)
class TextItem:
    """Text payload; ``payload`` holds kwargs for ``canvas.draw_text``."""

    payload: dict[str, Any]


@dataclass(slots=True)
class CustomItem:
    """Custom draw call payload; ``draw_func`` is invoked at flush time."""

    draw_func: Callable[[Canvas2D], None]


@dataclass(slots=True)
class RenderItem:
    """A single non-sprite entry in the renderer queue."""

    kind: RenderKind
    payload: TextItem | CustomItem
    pass_name: str
    layer: int
    sort_key: float
    submit_index: int
    state_id: int
    screen_space: bool

    @property
    def batch_key(self) -> tuple[str, int, int, RenderKind]:
        """Grouping key used to batch compatible render items together."""
        return (self.pass_name, self.layer, self.state_id, self.kind)


_Y_SORT_LAYERS: set[int] = set()

__all__ = [
    "_Y_SORT_LAYERS",
    "CustomItem",
    "RenderItem",
    "TextItem",
]
