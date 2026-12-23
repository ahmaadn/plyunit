"""Base classes for editor UI panels."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any, ClassVar

from scripts.ui.framework import imgui_ctx

if TYPE_CHECKING:
    import plyunit
    from scripts.services.project_service import ProjectService

__all__ = ("DockPanel", "Panel")


class Panel(ABC):
    """Base class for active editor views accepting explicit dependencies."""

    def __init__(self, ctx: ProjectService, bus: plyunit.EventBus) -> None:
        self.ctx = ctx
        self.bus = bus

    @abstractmethod
    def draw(self) -> Any:
        """Draw the panel content."""


class DockPanel(ABC):
    """Base class for dockable editor panels with explicit dependency binding."""

    title: ClassVar[str]

    def __init__(self) -> None:
        self.visible = True

    @abstractmethod
    def draw_content(self) -> None:
        """Draw inner contents inside the managed ImGui window."""

    def draw(self) -> None:
        if not self.visible:
            return
        with imgui_ctx.window(self.title, self.visible) as (expanded, next_visible):
            if next_visible is not None:
                self.visible = next_visible
            if expanded:
                self.draw_content()
