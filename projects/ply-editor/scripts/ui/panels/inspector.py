"""Inspector panel skeleton matching REFACTOR.md (not rendered in active UI)."""

from __future__ import annotations

from typing import ClassVar

from imgui_bundle import imgui

from scripts.ui.panels.base import DockPanel

__all__ = ("InspectorPanel",)


class InspectorPanel(DockPanel):
    """Future schema-driven component inspector panel."""

    title: ClassVar[str] = "Inspector"

    def draw_content(self) -> None:
        imgui.text_disabled("Inspector panel is not enabled yet.")
