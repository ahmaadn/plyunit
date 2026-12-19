"""Hierarchy panel skeleton matching REFACTOR.md (not rendered in active UI)."""

from __future__ import annotations

from typing import ClassVar

from imgui_bundle import imgui

from scripts.ui.panels.base import DockPanel

__all__ = ("HierarchyPanel",)


class HierarchyPanel(DockPanel):
    """Future scene-tree hierarchy panel."""

    title: ClassVar[str] = "Hierarchy"

    def draw_content(self) -> None:
        imgui.text_disabled("Hierarchy panel is not enabled yet.")
