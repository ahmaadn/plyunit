"""Bottom status bar panel with console toggle and play-status indicator."""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from imgui_bundle import imgui

from scripts.core import events
from scripts.core.models.ui import StatusType
from scripts.ui import widgets
from scripts.ui.framework import icons, theme
from scripts.ui.framework.text_utils import set_tooltip
from scripts.ui.panels.base import Panel

if TYPE_CHECKING:
    import plyunit
    from scripts.services.play_service import PlayService
    from scripts.services.project_service import ProjectService
    from scripts.ui.framework.layout import DockLayout

__all__ = ("StatusBar",)

_STATUS_ICONS: Final[dict[StatusType, str | None]] = {
    StatusType.ERROR: icons.ERROR,
    StatusType.INFO: icons.INFO,
    StatusType.WARNING: icons.WARNING,
    StatusType.NONE: None,
}


class StatusBar(Panel):
    """Draws the status message strip at the bottom of the window."""

    def __init__(
        self,
        ctx: ProjectService,
        bus: plyunit.EventBus,
        layout: DockLayout,
        *,
        play_service: PlayService | None = None,
    ) -> None:
        super().__init__(ctx, bus)
        self._layout = layout
        self._play_service = play_service

    def draw(self) -> None:
        rect = self._layout.status_bar_rect()
        with self._layout.fixed_window("##status", rect, padding=False) as opened:
            if not opened:
                return
            status = self.ctx.ui
            icon = _STATUS_ICONS.get(status.status_type)
            text = (
                icons.with_icon(icon, status.status_msg) if icon else status.status_msg
            )
            pad_x = imgui.get_style().window_padding.x
            pad_y = max(0.0, (rect.height - imgui.get_text_line_height()) * 0.5)
            imgui.set_cursor_pos(imgui.ImVec2(pad_x, pad_y))
            if status.status_type == StatusType.ERROR:
                widgets.error_text(text)
            else:
                imgui.text(text)

            is_playing = (
                self._play_service is not None and self._play_service.is_running
            )
            right_label = (
                icons.with_icon(icons.PLAY, "Playing | Console")
                if is_playing
                else "Console"
            )
            btn_w = widgets.button_width(right_label) + 12.0
            imgui.set_cursor_pos(
                imgui.ImVec2(max(pad_x, rect.width - btn_w - pad_x), pad_y - 1.0)
            )
            if is_playing:
                col = self.ctx.global_.ui.color_float(
                    self.ctx.global_.theme, "status_playing"
                )
                with theme.style_color(text=imgui.ImVec4(*col)):
                    if widgets.button(right_label, small=True, transparent=True):
                        self.bus.publish(events.APP_CONSOLE_TOGGLE)
            else:
                if widgets.button(right_label, small=True, transparent=True):
                    self.bus.publish(events.APP_CONSOLE_TOGGLE)
            set_tooltip("Toggle Console panel")
