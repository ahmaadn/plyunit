"""File menu items for the main menu bar."""

from __future__ import annotations

from typing import TYPE_CHECKING

from imgui_bundle import imgui

from scripts.core import events
from scripts.ui import widgets
from scripts.ui.framework import icons

if TYPE_CHECKING:
    import plyunit

__all__ = ("draw_file_menu",)


def draw_file_menu(
    bus: plyunit.EventBus,
    *,
    has_active_doc: bool = True,
    is_loading: bool = False,
) -> None:
    with widgets.menu("File") as file_open:
        if not file_open:
            return
        if widgets.menu_item("Open Folder...", icon=icons.FOLDER_OPEN):
            bus.publish(events.APP_OPEN_FOLDER_PROJECT)
        if widgets.menu_item(
            "Rescan Folder",
            icon=icons.REFRESH,
            shortcut="F5",
            enabled=not is_loading,
        ):
            bus.publish(events.APP_REFRESH_ASSETS)
        imgui.separator()
        if widgets.menu_item(
            "New Map",
            icon=icons.MAP,
            shortcut="Ctrl+N",
            enabled=not is_loading,
        ):
            bus.publish(events.APP_NEW_MAP)
        if widgets.menu_item(
            "Open Map...",
            icon=icons.FOLDER_OPEN,
            enabled=not is_loading,
        ):
            bus.publish(events.APP_OPEN_MAP)
        if widgets.menu_item(
            "New Animation...",
            icon=icons.FILM,
            enabled=not is_loading,
        ):
            bus.publish(events.APP_NEW_ANIMATION)
        imgui.separator()
        if widgets.menu_item(
            "Save",
            icon=icons.SAVE,
            shortcut="Ctrl+S",
            enabled=not is_loading,
        ):
            bus.publish(events.APP_SAVE)
        if widgets.menu_item(
            "Save As...",
            icon=icons.SAVE,
            shortcut="Ctrl+Shift+S",
            enabled=has_active_doc and not is_loading,
        ):
            bus.publish(events.APP_SAVE_AS)
        imgui.separator()
        if widgets.menu_item("Close Project", icon=icons.CLOSE):
            bus.publish(events.APP_CLOSE_PROJECT)
