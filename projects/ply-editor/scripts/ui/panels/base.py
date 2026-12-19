"""Base classes for editor UI panels."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any, ClassVar

from imgui_bundle import imgui

if TYPE_CHECKING:
    import plyunit
    from scripts.core.engine_port import ServiceLocator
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
    """Base class matching REFACTOR.md for future registry-driven dock panels."""

    title: ClassVar[str]

    def __init__(self, services: ServiceLocator) -> None:
        self.services = services
        self.visible = True

    def setup(self) -> None:  # noqa: B027
        """Resolve services once during initialization."""

    def teardown(self) -> None:  # noqa: B027
        """Release any panel-owned resources."""

    @abstractmethod
    def draw_content(self) -> None:
        """Draw inner contents inside the managed ImGui window."""

    def draw(self) -> None:
        if not self.visible:
            return
        expanded, next_visible = imgui.begin(self.title, self.visible)
        if next_visible is not None:
            self.visible = next_visible
        try:
            if expanded:
                self.draw_content()
        finally:
            imgui.end()
