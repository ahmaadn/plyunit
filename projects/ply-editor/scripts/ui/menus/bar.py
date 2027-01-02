"""The main menu bar rendering menus, project title, and Play button."""

from __future__ import annotations

from typing import TYPE_CHECKING

from imgui_bundle import imgui

from scripts.core import events
from scripts.core.models.map_document import MapDocument
from scripts.ui import widgets
from scripts.ui.framework import icons, theme
from scripts.ui.menus.edit_menu import draw_edit_menu
from scripts.ui.menus.file_menu import draw_file_menu
from scripts.ui.menus.view_menu import draw_view_menu
from scripts.ui.panels.base import Panel

if TYPE_CHECKING:
    import plyunit
    from scripts.services.history import HistoryService
    from scripts.services.metadata import MetadataService
    from scripts.services.play import PlayService
    from scripts.services.project import ProjectService
    from scripts.ui.framework.layout import DockLayout
    from scripts.utils.clipboard import ClipboardService

__all__ = ("MainMenuBar",)


class MainMenuBar(Panel):
    """Draws the editor's main menu bar."""

    def __init__(
        self,
        ctx: ProjectService,
        bus: plyunit.EventBus,
        layout: DockLayout,
        *,
        metadata: MetadataService,
        history: HistoryService,
        clipboard: ClipboardService,
        play_service: PlayService,
    ) -> None:
        super().__init__(ctx, bus)
        self._layout = layout
        self._metadata: MetadataService = metadata
        self._history: HistoryService = history
        self._clipboard: ClipboardService = clipboard
        self._play_service: PlayService = play_service
        self.show_console: bool = False

    def draw(self) -> None:
        with widgets.main_menu_bar() as opened:
            if not opened:
                return

            doc = self.ctx.workspace.active
            active_map = doc if isinstance(doc, MapDocument) else None
            is_loading = self.ctx.workspace.is_loading or self.ctx.workspace.scanning
            draw_file_menu(
                self.bus, has_active_doc=doc is not None, is_loading=is_loading
            )
            draw_edit_menu(
                self._history,
                bus=self.bus,
                clipboard=self._clipboard,
                active_map=active_map,
                is_loading=is_loading,
            )
            draw_view_menu(
                self.ctx,
                self.bus,
                self._layout,
                metadata=self._metadata,
                show_console=self.show_console,
            )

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
            is_playing = self._play_service.is_running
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
                with theme.disabled(is_loading):
                    if (
                        widgets.icon_button(
                            play_icon,
                            text=play_label,
                            id_suffix="menubar_play",
                            tooltip="Run active project (main.py)",
                            transparent=True,
                        )
                        and not is_loading
                    ):
                        self.bus.publish(events.APP_PLAY_TOGGLE)

            imgui.same_line()
            if widgets.theme_toggle(is_dark=is_dark, id_suffix="menubar_theme"):
                self.bus.publish(events.APP_TOGGLE_THEME)
