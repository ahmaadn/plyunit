"""File menu items matching the existing active editor UI."""

from __future__ import annotations

from typing import TYPE_CHECKING

from imgui_bundle import imgui

from scripts.core import events
from scripts.ui import widgets
from scripts.ui.framework import icons

if TYPE_CHECKING:
    import plyunit

__all__ = ("draw_file_menu",)


def draw_file_menu(bus: plyunit.EventBus) -> None:
    with widgets.menu("File") as file_open:
        if not file_open:
            return
        if widgets.menu_item("Open Folder...", icon=icons.FOLDER_OPEN):
            bus.publish(events.APP_OPEN_FOLDER_PROJECT)
        imgui.separator()
        if widgets.menu_item("New Map", shortcut="Ctrl+N"):
            bus.publish(events.APP_NEW_MAP)
        if widgets.menu_item("New Animation...", icon=icons.FILM):
            bus.publish(events.APP_NEW_ANIMATION)
        if widgets.menu_item("Save", icon=icons.SAVE, shortcut="Ctrl+S"):
            bus.publish(events.APP_SAVE)
        imgui.separator()
        if widgets.menu_item("Close Project", icon=icons.CLOSE):
            bus.publish(events.APP_CLOSE_PROJECT)
