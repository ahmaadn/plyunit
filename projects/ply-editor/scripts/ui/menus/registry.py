"""Menu registry supporting ordered registration and explicit ``MenuContext``."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import plyunit
    from scripts.services.clipboard_service import ClipboardService
    from scripts.services.history_service import HistoryService
    from scripts.services.play_service import PlayService
    from scripts.services.project_service import ProjectService
    from scripts.services.selection_service import SelectionService
    from scripts.ui.framework.layout import DockLayout

__all__ = ("MenuContext", "MenuDrawFn", "clear_menus", "menu_drawers", "register_menu")


@dataclass(slots=True)
class MenuContext:
    """Explicit dependencies passed to every registered main-menu drawer."""

    project: ProjectService
    bus: plyunit.EventBus
    layout: DockLayout
    history: HistoryService | None = None
    clipboard: ClipboardService | None = None
    selection: SelectionService | None = None
    play_service: PlayService | None = None
    show_console: bool = False


MenuDrawFn = Callable[[MenuContext], None]

_MENUS: dict[str, tuple[int, MenuDrawFn]] = {}


def register_menu(
    menu_id: str, *, order: int = 100
) -> Callable[[MenuDrawFn], MenuDrawFn]:
    """Register a top-level menu drawer under ``menu_id`` with display ``order``."""

    def decorator(fn: MenuDrawFn) -> MenuDrawFn:
        _MENUS[menu_id] = (order, fn)
        return fn

    return decorator


def menu_drawers() -> dict[str, MenuDrawFn]:
    """Return registered menu drawers sorted by display order."""
    ordered = sorted(_MENUS.items(), key=lambda item: (item[1][0], item[0]))
    return {menu_id: fn for menu_id, (_order, fn) in ordered}


def clear_menus() -> None:
    """Clear registered menus (primarily for unit tests)."""
    _MENUS.clear()
