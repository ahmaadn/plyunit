"""Edit menu wired to HistoryService, ClipboardService, and Edit events."""

from __future__ import annotations

from typing import TYPE_CHECKING

from imgui_bundle import imgui

from scripts.core import events
from scripts.core.models.document import DocumentKind
from scripts.ui import widgets
from scripts.ui.framework import icons
from scripts.ui.menus.registry import MenuContext, register_menu

if TYPE_CHECKING:
    import plyunit
    from scripts.services.clipboard_service import ClipboardService
    from scripts.services.history_service import HistoryService
    from scripts.services.selection_service import SelectionService

__all__ = ("draw_edit_menu", "render_edit_menu")


def draw_edit_menu(
    history: HistoryService | None,
    *,
    bus: plyunit.EventBus | None = None,
    clipboard: ClipboardService | None = None,
    selection: SelectionService | None = None,
    is_map_active: bool = False,
) -> None:
    with widgets.menu("Edit") as edit_open:
        if not edit_open:
            return
        can_undo = history is not None and history.can_undo
        can_redo = history is not None and history.can_redo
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
            is_map_active and selection is not None and bool(selection.refs())
        )
        can_paste = is_map_active and clipboard is not None and clipboard.has_content
        if (
            widgets.menu_item(
                "Copy", icon=icons.COPY, shortcut="Ctrl+C", enabled=has_selection
            )
            and bus is not None
        ):
            bus.publish(events.EDIT_COPY)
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


@register_menu("edit", order=20)
def render_edit_menu(ctx: MenuContext) -> None:
    doc = ctx.project.workspace.active
    is_map = doc is not None and doc.kind is DocumentKind.MAP
    draw_edit_menu(
        ctx.history,
        bus=ctx.bus,
        clipboard=ctx.clipboard,
        selection=ctx.selection,
        is_map_active=is_map,
    )
