"""The main menu bar: File, View, and Assets menus plus the project title."""

from __future__ import annotations

from typing import TYPE_CHECKING

from imgui_bundle import imgui

from scripts.core import events
from scripts.ui import widgets
from scripts.ui.menus.assets_menu import draw_assets_menu
from scripts.ui.menus.file_menu import draw_file_menu
from scripts.ui.menus.view_menu import draw_view_menu
from scripts.ui.panels.base import Panel

if TYPE_CHECKING:
    import plyunit
    from scripts.services.project_service import ProjectService
    from scripts.ui.framework.layout import DockLayout

__all__ = ("MainMenuBar",)


class MainMenuBar(Panel):
    """Draws the editor's main menu bar (identical visible layout)."""

    def __init__(
        self, ctx: ProjectService, bus: plyunit.EventBus, layout: DockLayout
    ) -> None:
        super().__init__(ctx, bus)
        self._layout = layout

    def draw(self) -> None:
        with widgets.main_menu_bar() as opened:
            if not opened:
                return

            draw_file_menu(self.bus)
            draw_view_menu(self.ctx, self.bus, self._layout)
            draw_assets_menu(self.bus)

            name = (
                self.ctx.project.name
                if self.ctx.project and self.ctx.project_active
                else ""
            )
            title = f"Project: {name or '(No Project)'}"
            title_size = imgui.calc_text_size(title)
            imgui.same_line((imgui.get_window_width() - title_size.x) * 0.5)
            imgui.text_disabled(title)

            is_dark = self.ctx.global_.is_dark_theme
            widgets.align_right(
                widgets.theme_toggle_width(is_dark=is_dark), same_line=True
            )
            if widgets.theme_toggle(is_dark=is_dark, id_suffix="menubar_theme"):
                self.bus.publish(events.APP_TOGGLE_THEME)
