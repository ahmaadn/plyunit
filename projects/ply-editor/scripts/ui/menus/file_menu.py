"""File menu items registered into the main menu bar."""

from __future__ import annotations

from typing import TYPE_CHECKING

from imgui_bundle import imgui

from scripts.core import events
from scripts.ui import widgets
from scripts.ui.framework import icons
from scripts.ui.menus.registry import MenuContext, register_menu

if TYPE_CHECKING:
    import plyunit

__all__ = ("draw_file_menu", "render_file_menu")


def draw_file_menu(bus: plyunit.EventBus, *, has_active_doc: bool = True) -> None:
    with widgets.menu("File") as file_open:
        if not file_open:
            return
        if widgets.menu_item("Open Folder...", icon=icons.FOLDER_OPEN):
            bus.publish(events.APP_OPEN_FOLDER_PROJECT)
        imgui.separator()
        if widgets.menu_item("New Map", icon=icons.MAP, shortcut="Ctrl+N"):
            bus.publish(events.APP_NEW_MAP)
        if widgets.menu_item("Open Map...", icon=icons.FOLDER_OPEN):
            bus.publish(events.APP_OPEN_MAP)
        if widgets.menu_item("New Animation...", icon=icons.FILM):
            bus.publish(events.APP_NEW_ANIMATION)
        imgui.separator()
        if widgets.menu_item("Save", icon=icons.SAVE, shortcut="Ctrl+S"):
            bus.publish(events.APP_SAVE)
        if widgets.menu_item(
            "Save As...",
            icon=icons.SAVE,
            shortcut="Ctrl+Shift+S",
            enabled=has_active_doc,
        ):
            bus.publish(events.APP_SAVE_AS)
        imgui.separator()
        if widgets.menu_item("Close Project", icon=icons.CLOSE):
            bus.publish(events.APP_CLOSE_PROJECT)


@register_menu("file", order=10)
def render_file_menu(ctx: MenuContext) -> None:
    has_active = ctx.project.workspace.active is not None
    draw_file_menu(ctx.bus, has_active_doc=has_active)
