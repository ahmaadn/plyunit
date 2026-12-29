"""Interactive spritesheet region drag/resize overlay service."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .service import (
        CURSOR_BY_EDGE as CURSOR_BY_EDGE,
        CURSOR_DEFAULT as CURSOR_DEFAULT,
        RegionOverlay as RegionOverlay,
    )

__all__ = (
    "CURSOR_BY_EDGE",
    "CURSOR_DEFAULT",
    "RegionOverlay",
)

_LAZY_EXPORTS: dict[str, str] = {
    "CURSOR_BY_EDGE": f"{__name__}.service",
    "CURSOR_DEFAULT": f"{__name__}.service",
    "RegionOverlay": f"{__name__}.service",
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
