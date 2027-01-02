"""Editor asset and GPU texture cache service."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .service import (
        AssetEntry as AssetEntry,
        AssetService as AssetService,
        StagedLoadProgress as StagedLoadProgress,
        texture_params_from_property as texture_params_from_property,
        texture_property_from_params as texture_property_from_params,
    )

__all__ = (
    "AssetEntry",
    "AssetService",
    "StagedLoadProgress",
    "texture_params_from_property",
    "texture_property_from_params",
)

_LAZY_EXPORTS: dict[str, str] = {
    "AssetEntry": f"{__name__}.service",
    "AssetService": f"{__name__}.service",
    "StagedLoadProgress": f"{__name__}.service",
    "texture_params_from_property": f"{__name__}.service",
    "texture_property_from_params": f"{__name__}.service",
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
