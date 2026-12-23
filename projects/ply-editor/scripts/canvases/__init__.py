"""Interactive editor canvas service packages (lazy facade)."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .animation_canvas import AnimationCanvas as AnimationCanvas
    from .image_canvas import ImageCanvas as ImageCanvas
    from .map_canvas import (
        EditorGrid as EditorGrid,
        MapCanvas as MapCanvas,
    )

__all__ = (
    "AnimationCanvas",
    "EditorGrid",
    "ImageCanvas",
    "MapCanvas",
)

_LAZY_EXPORTS: dict[str, str] = {
    "AnimationCanvas": f"{__name__}.animation_canvas",
    "EditorGrid": f"{__name__}.map_canvas",
    "ImageCanvas": f"{__name__}.image_canvas",
    "MapCanvas": f"{__name__}.map_canvas",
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
