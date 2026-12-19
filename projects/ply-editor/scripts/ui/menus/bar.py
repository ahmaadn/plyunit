"""The main menu bar rendering registered menus, project title, and Play button."""

from __future__ import annotations

from typing import TYPE_CHECKING

from imgui_bundle import imgui

from scripts.core import events
from scripts.ui import widgets
from scripts.ui.framework import icons, theme
from scripts.ui.menus import (
    assets_menu as _assets_menu,  # noqa: F401
    edit_menu as _edit_menu,  # noqa: F401
    file_menu as _file_menu,  # noqa: F401
    view_menu as _view_menu,  # noqa: F401
)
from scripts.ui.menus.registry import MenuContext, menu_drawers
from scripts.ui.panels.base import Panel

if TYPE_CHECKING:
    import plyunit
    from scripts.services.clipboard_service import ClipboardService
    from scripts.services.history_service import HistoryService
    from scripts.services.play_service import PlayService
    from scripts.services.project_service import ProjectService
    from scripts.services.selection_service import SelectionService
    from scripts.ui.framework.layout import DockLayout

__all__ = ("MainMenuBar",)


class MainMenuBar(Panel):
    """Draws the editor's main menu bar from ``menus.registry``."""

    def __init__(
        self,
        ctx: ProjectService,
        bus: plyunit.EventBus,
        layout: DockLayout,
        *,
        history: HistoryService | None = None,
        clipboard: ClipboardService | None = None,
        selection: SelectionService | None = None,
        play_service: PlayService | None = None,
    ) -> None:
        super().__init__(ctx, bus)
        self._layout = layout
        self._history = history
        self._clipboard = clipboard
        self._selection = selection
        self._play_service = play_service
        self.show_console: bool = False

    def draw(self) -> None:
        with widgets.main_menu_bar() as opened:
            if not opened:
                return

            menu_ctx = MenuContext(
                project=self.ctx,
                bus=self.bus,
                layout=self._layout,
                history=self._history,
                clipboard=self._clipboard,
                selection=self._selection,
                play_service=self._play_service,
                show_console=self.show_console,
            )
            for drawer in menu_drawers().values():
                drawer(menu_ctx)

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
            is_playing = (
                self._play_service is not None and self._play_service.is_running
            )
            play_label = "Stop" if is_playing else "Play"
            play_icon = icons.STOP if is_playing else icons.PLAY
            play_w = widgets.icon_button_width(play_icon, play_label)
            theme_w = widgets.theme_toggle_width(is_dark=is_dark)
            spacing = imgui.get_style().item_spacing.x
            widgets.align_right(play_w + spacing + theme_w, same_line=True)

            if is_playing:
                col = self.ctx.global_.ui.color_float(
                    self.ctx.global_.theme, "status_playing"
                )
                with theme.style_color(text=imgui.ImVec4(*col)):
                    if widgets.icon_button(
                        play_icon,
                        text=play_label,
                        id_suffix="menubar_play",
                        tooltip="Stop running project",
                        transparent=True,
                    ):
                        self.bus.publish(events.APP_PLAY_TOGGLE)
            else:
                if widgets.icon_button(
                    play_icon,
                    text=play_label,
                    id_suffix="menubar_play",
                    tooltip="Run active project (main.py)",
                    transparent=True,
                ):
                    self.bus.publish(events.APP_PLAY_TOGGLE)

            imgui.same_line()
            if widgets.theme_toggle(is_dark=is_dark, id_suffix="menubar_theme"):
                self.bus.publish(events.APP_TOGGLE_THEME)
