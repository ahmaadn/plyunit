"""Interactive tilemap viewport service package."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ._grid import EditorGrid as EditorGrid
    from .service import MapCanvas as MapCanvas

__all__ = (
    "EditorGrid",
    "MapCanvas",
)

_LAZY_EXPORTS: dict[str, str] = {
    "EditorGrid": f"{__name__}._grid",
    "MapCanvas": f"{__name__}.service",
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
