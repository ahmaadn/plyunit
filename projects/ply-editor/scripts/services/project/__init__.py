"""Global and per-project configuration service."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .service import (
        DEFAULT_GLOBAL_CONFIG_PATH as DEFAULT_GLOBAL_CONFIG_PATH,
        ProjectError as ProjectError,
        ProjectService as ProjectService,
    )

__all__ = (
    "DEFAULT_GLOBAL_CONFIG_PATH",
    "ProjectError",
    "ProjectService",
)

_LAZY_EXPORTS: dict[str, str] = {
    "DEFAULT_GLOBAL_CONFIG_PATH": f"{__name__}.service",
    "ProjectError": f"{__name__}.service",
    "ProjectService": f"{__name__}.service",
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
