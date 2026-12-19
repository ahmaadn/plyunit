"""Bottom status bar panel."""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from imgui_bundle import imgui

from scripts.core.models.ui import StatusType
from scripts.ui import widgets
from scripts.ui.framework import icons
from scripts.ui.panels.base import Panel

if TYPE_CHECKING:
    import plyunit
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
        self, ctx: ProjectService, bus: plyunit.EventBus, layout: DockLayout
    ) -> None:
        super().__init__(ctx, bus)
        self._layout = layout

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
