"""Asset browser panel skeleton matching REFACTOR.md (not rendered in active UI)."""

from __future__ import annotations

from typing import ClassVar

from imgui_bundle import imgui

from scripts.ui.panels.base import DockPanel

__all__ = ("AssetBrowserPanel",)


class AssetBrowserPanel(DockPanel):
    """Future project asset browser panel."""

    title: ClassVar[str] = "Asset Browser"

    def draw_content(self) -> None:
        imgui.text_disabled("Asset browser panel is not enabled yet.")
