"""View menu items for the main menu bar."""

from __future__ import annotations

from typing import TYPE_CHECKING

from imgui_bundle import imgui

from scripts.core import events
from scripts.core.models.map_document import MapDocument
from scripts.ui import widgets
from scripts.ui.framework import icons

if TYPE_CHECKING:
    import plyunit
    from scripts.services.metadata import MetadataService
    from scripts.services.project import ProjectService
    from scripts.ui.framework.layout import DockLayout

__all__ = ("draw_view_menu",)


def draw_view_menu(
    project: ProjectService,
    bus: plyunit.EventBus,
    layout: DockLayout,
    *,
    metadata: MetadataService,
    show_console: bool = False,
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

        clicked, _value = widgets.menu_toggle("Console", show_console)
        if clicked:
            bus.publish(events.APP_CONSOLE_TOGGLE)

        doc = project.workspace.active
        if isinstance(doc, MapDocument):
            imgui.separator()
            clicked, _val = widgets.menu_toggle(
                "Map Assets Panel", doc.map_assets_visible
            )
            if clicked:
                bus.publish(events.MAP_ASSETS_PANEL_TOGGLE)
            imgui.separator()
            grid = doc.grid
            for label, attr in (
                ("Tile Grid", "tile"),
                ("Chunk Grid", "chunk"),
                ("Origin Axes", "origin"),
                ("Collision Overlay", "collision"),
                ("Objects Overlay", "objects"),
            ):
                clicked, val = widgets.menu_toggle(label, bool(getattr(grid, attr)))
                if clicked:
                    setattr(grid, attr, val)
                    metadata.update_map_state(
                        doc.file_path,
                        session_id=doc.session_id,
                        grid=grid,
                    )
                    bus.publish(events.MAP_GRID_TOGGLED, attr, val)
            if widgets.menu_item("Fit Map", shortcut="F", icon=icons.CROSSHAIR):
                bus.publish(events.MAP_FIT_REQUESTED)
            if widgets.menu_item("Zoom 100%", shortcut="1", icon=icons.SEARCH):
                bus.publish(events.MAP_ZOOM_ACTUAL_REQUESTED)

        imgui.separator()
        is_dark = project.global_.is_dark_theme
        theme_icon = icons.MOON if is_dark else icons.SUN
        if widgets.menu_toggle("Dark Theme", is_dark, icon=theme_icon)[0]:
            bus.publish(events.APP_TOGGLE_THEME)
        if widgets.menu_item("Reset Sidebar Widths", icon=icons.REFRESH):
            layout.reset_widths()
