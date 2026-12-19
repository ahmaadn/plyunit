"""View menu items matching the existing active editor UI."""

from __future__ import annotations

from typing import TYPE_CHECKING

from imgui_bundle import imgui

from scripts.core import events
from scripts.ui import widgets
from scripts.ui.framework import icons

if TYPE_CHECKING:
    import plyunit
    from scripts.services.project_service import ProjectService
    from scripts.ui.framework.layout import DockLayout

__all__ = ("draw_view_menu",)


def draw_view_menu(
    project: ProjectService,
    bus: plyunit.EventBus,
    layout: DockLayout,
) -> None:
    with widgets.menu("View") as view_open:
        if not view_open:
            return
        for label, shortcut, attr in (
            ("Left Sidebar", "Ctrl+B", "show_left"),
            ("Right Sidebar", "Ctrl+J", "show_right"),
            ("Show Tabs", "", "show_tabs"),
        ):
            clicked, value = widgets.menu_toggle(
                label, getattr(layout, attr), shortcut=shortcut
            )
            if clicked:
                setattr(layout, attr, value)

        imgui.separator()
        is_dark = project.global_.is_dark_theme
        theme_icon = icons.MOON if is_dark else icons.SUN
        if widgets.menu_toggle("Dark Theme", is_dark, icon=theme_icon)[0]:
            bus.publish(events.APP_TOGGLE_THEME)
        if widgets.menu_item("Reset Sidebar Widths", icon=icons.REFRESH):
            layout.reset_widths()
