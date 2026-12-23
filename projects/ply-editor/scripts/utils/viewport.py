"""Protocol decoupling editor nodes from the concrete ImGui layout class."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

__all__ = ("ViewportProvider", "ViewportRect")


@dataclass(slots=True)
class ViewportRect:
    """Screen-space rectangle describing the active canvas viewport."""

    x: float
    y: float
    width: float
    height: float

    def contains(self, px: float, py: float) -> bool:
        return (
            self.x <= px <= self.x + self.width and self.y <= py <= self.y + self.height
        )


class ViewportProvider(Protocol):
    """Supplies the current viewport rectangle without importing ``scripts.ui``."""

    @property
    def viewport(self) -> ViewportRect: ...

    @property
    def show_bottom(self) -> bool: ...
