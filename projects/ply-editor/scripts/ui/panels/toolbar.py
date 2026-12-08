from __future__ import annotations

from typing import TYPE_CHECKING

from scripts.app import events
from scripts.ui import widgets
from scripts.ui.panel import Panel

if TYPE_CHECKING:
    from scripts.ui.layout import DockLayout


__all__ = ("Toolbar",)


class Toolbar(Panel):
    """Draws the toolbar strip below the menu bar.

    Args:
        layout: The dock layout that computes the toolbar rect.
    """

    def __init__(self, layout: DockLayout) -> None:
        self._layout = layout

    def draw(self) -> None:
        """Draw the toolbar strip."""
        rect = self._layout.toolbar_rect()
        with self._layout.fixed_window("##toolbar", rect) as opened:
            if not opened:
                return
            is_dark = self.ctx.global_.is_dark_theme
            widgets.align_right(widgets.theme_toggle_width(is_dark=is_dark))
            if widgets.theme_toggle(is_dark=is_dark, id_suffix="toolbar_theme"):
                self.bus.publish(events.APP_TOGGLE_THEME)
