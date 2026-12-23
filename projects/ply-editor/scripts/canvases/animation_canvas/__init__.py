"""Interactive animation preview viewport service."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .service import (
        CROSSHAIR_SCREEN_HALF_LEN as CROSSHAIR_SCREEN_HALF_LEN,
        CROSSHAIR_SCREEN_THICKNESS as CROSSHAIR_SCREEN_THICKNESS,
        MIN_OVERLAY_ZOOM as MIN_OVERLAY_ZOOM,
        AnimationCanvas as AnimationCanvas,
        origin_overlay_metrics as origin_overlay_metrics,
    )

__all__ = (
    "CROSSHAIR_SCREEN_HALF_LEN",
    "CROSSHAIR_SCREEN_THICKNESS",
    "MIN_OVERLAY_ZOOM",
    "AnimationCanvas",
    "origin_overlay_metrics",
)

_LAZY_EXPORTS: dict[str, str] = {
    "AnimationCanvas": f"{__name__}.service",
    "CROSSHAIR_SCREEN_HALF_LEN": f"{__name__}.service",
    "CROSSHAIR_SCREEN_THICKNESS": f"{__name__}.service",
    "MIN_OVERLAY_ZOOM": f"{__name__}.service",
    "origin_overlay_metrics": f"{__name__}.service",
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
