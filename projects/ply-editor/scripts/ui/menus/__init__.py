"""Lazy-loading facade for editor main menu bar."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from scripts.ui.menus.bar import MainMenuBar as MainMenuBar

__all__ = ("MainMenuBar",)

_LAZY_EXPORTS: dict[str, str] = {
    "MainMenuBar": f"{__name__}.bar",
}


def __getattr__(name: str) -> Any:
    module_name = _LAZY_EXPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(importlib.import_module(module_name), name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted((*globals(), *__all__))
