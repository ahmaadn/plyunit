"""Viewport panel skeleton matching REFACTOR.md (not rendered in active UI)."""

from __future__ import annotations

from typing import ClassVar

from imgui_bundle import imgui

from scripts.ui.panels.base import DockPanel

__all__ = ("ViewportPanel",)


class ViewportPanel(DockPanel):
    """Future docked scene viewport panel."""

    title: ClassVar[str] = "Viewport"

    def draw_content(self) -> None:
        imgui.text_disabled("Viewport panel is not enabled yet.")
