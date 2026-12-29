"""In-memory ring-buffer logging service."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .service import (
        DEFAULT_MAX_LOG_ENTRIES as DEFAULT_MAX_LOG_ENTRIES,
        LogEntry as LogEntry,
        LogService as LogService,
    )

__all__ = (
    "DEFAULT_MAX_LOG_ENTRIES",
    "LogEntry",
    "LogService",
)

_LAZY_EXPORTS: dict[str, str] = {
    "DEFAULT_MAX_LOG_ENTRIES": f"{__name__}.service",
    "LogEntry": f"{__name__}.service",
    "LogService": f"{__name__}.service",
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
