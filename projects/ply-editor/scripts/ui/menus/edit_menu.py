"""Edit menu skeleton wired to HistoryService (NOT rendered in active UI)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from scripts.ui import widgets
from scripts.ui.framework import icons

if TYPE_CHECKING:
    from scripts.services.history_service import HistoryService

__all__ = ("draw_edit_menu",)


def draw_edit_menu(history: HistoryService) -> None:
    """Future Edit menu for Undo/Redo. Kept unregistered to keep active UI identical."""
    with widgets.menu("Edit") as edit_open:
        if not edit_open:
            return
        if widgets.menu_item(
            "Undo", icon=icons.UNDO, shortcut="Ctrl+Z", enabled=history.can_undo
        ):
            history.undo()
        if widgets.menu_item(
            "Redo", icon=icons.REDO, shortcut="Ctrl+Y", enabled=history.can_redo
        ):
            history.redo()
