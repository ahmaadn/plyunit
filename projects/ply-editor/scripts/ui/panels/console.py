"""Console panel skeleton matching REFACTOR.md (not rendered in active UI)."""

from __future__ import annotations

from typing import ClassVar

from imgui_bundle import imgui

from scripts.ui.panels.base import DockPanel

__all__ = ("ConsolePanel",)


class ConsolePanel(DockPanel):
    """Future editor log console panel."""

    title: ClassVar[str] = "Console"

    def draw_content(self) -> None:
        imgui.text_disabled("Console panel is not enabled yet.")
