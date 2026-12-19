"""Menu registry matching REFACTOR.md."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

__all__ = ("MenuDrawFn", "menu_drawers", "register_menu")

MenuDrawFn = Callable[[Any], None]

_MENUS: dict[str, MenuDrawFn] = {}


def register_menu(menu_id: str) -> Callable[[MenuDrawFn], MenuDrawFn]:
    def decorator(fn: MenuDrawFn) -> MenuDrawFn:
        _MENUS[menu_id] = fn
        return fn

    return decorator


def menu_drawers() -> dict[str, MenuDrawFn]:
    return dict(_MENUS)
