"""Edit menu wired to HistoryService, ClipboardService, and Edit events."""

from __future__ import annotations

from typing import TYPE_CHECKING

from imgui_bundle import imgui

from scripts.core import events
from scripts.core.models.map_document import MapDocument
from scripts.ui import widgets
from scripts.ui.framework import icons

if TYPE_CHECKING:
    import plyunit
    from scripts.services.history import HistoryService
    from scripts.utils.clipboard import ClipboardService

__all__ = ("draw_edit_menu",)


def draw_edit_menu(
    history: HistoryService,
    *,
    bus: plyunit.EventBus,
    clipboard: ClipboardService,
    active_map: MapDocument | None = None,
    is_loading: bool = False,
) -> None:
    with widgets.menu("Edit") as edit_open:
        if not edit_open:
            return
        can_undo = not is_loading and history is not None and history.can_undo
        can_redo = not is_loading and history is not None and history.can_redo
        undo_suffix = (
            f" {history.peek_undo_label()}"
            if (history is not None and history.peek_undo_label())
            else ""
        )
        redo_suffix = (
            f" {history.peek_redo_label()}"
            if (history is not None and history.peek_redo_label())
            else ""
        )
        if widgets.menu_item(
            f"Undo{undo_suffix}",
            icon=icons.UNDO,
            shortcut="Ctrl+Z",
            enabled=can_undo,
        ):
            assert history is not None
            history.undo()
        if widgets.menu_item(
            f"Redo{redo_suffix}",
            icon=icons.REDO,
            shortcut="Ctrl+Y",
            enabled=can_redo,
        ):
            assert history is not None
            history.redo()

        imgui.separator()
        has_selection = (
            not is_loading
            and active_map is not None
            and (
                active_map.selected_tiles_rect is not None
                or bool(active_map.selected_object_indices)
            )
        )
        can_paste = (
            not is_loading
            and active_map is not None
            and clipboard is not None
            and clipboard.has_content
        )
        if (
            widgets.menu_item(
                "Copy", icon=icons.COPY, shortcut="Ctrl+C", enabled=has_selection
            )
            and bus is not None
        ):
            bus.publish(events.EDIT_COPY)
        if (
            widgets.menu_item(
                "Cut", icon=icons.EDIT, shortcut="Ctrl+X", enabled=has_selection
            )
            and bus is not None
        ):
            bus.publish(events.EDIT_CUT)
        if (
            widgets.menu_item(
                "Paste", icon=icons.PASTE, shortcut="Ctrl+V", enabled=can_paste
            )
            and bus is not None
        ):
            bus.publish(events.EDIT_PASTE)
        if (
            widgets.menu_item(
                "Duplicate",
                icon=icons.DUPLICATE,
                shortcut="Ctrl+D",
                enabled=has_selection,
            )
            and bus is not None
        ):
            bus.publish(events.EDIT_DUPLICATE)
        imgui.separator()
        if (
            widgets.menu_item(
                "Delete", icon=icons.DELETE, shortcut="Del", enabled=has_selection
            )
            and bus is not None
        ):
            bus.publish(events.EDIT_DELETE)
