"""Lazy-loading facade for editor screens."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from scripts.ui.screens.editor_screen import EditorScreen as EditorScreen
    from scripts.ui.screens.start_screen import StartScreen as StartScreen

__all__ = ("EditorScreen", "StartScreen")

_LAZY_EXPORTS: dict[str, str] = {
    "EditorScreen": f"{__name__}.editor_screen",
    "StartScreen": f"{__name__}.start_screen",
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
