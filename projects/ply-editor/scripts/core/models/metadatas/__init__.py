"""Lazy facade for pure editor metadata models under ``.ply-editor/metadata/``."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .animation import AnimationMetadata as AnimationMetadata
    from .asset import AssetMetadata as AssetMetadata
    from .base import (
        METADATA_KIND_DIRS as METADATA_KIND_DIRS,
        MetadataEnvelope as MetadataEnvelope,
        MetadataKind as MetadataKind,
        grid_params_from_metadata_dict as grid_params_from_metadata_dict,
        grid_params_to_metadata_dict as grid_params_to_metadata_dict,
        metadata_file_path as metadata_file_path,
        resolve_target_key as resolve_target_key,
    )
    from .map import (
        MAP_ASSETS_THUMB_DEFAULT as MAP_ASSETS_THUMB_DEFAULT,
        MAP_ASSETS_THUMB_MAX as MAP_ASSETS_THUMB_MAX,
        MAP_ASSETS_THUMB_MIN as MAP_ASSETS_THUMB_MIN,
        GridToggles as GridToggles,
        MapMetadata as MapMetadata,
        clamp_thumb_size as clamp_thumb_size,
    )

__all__ = (
    "MAP_ASSETS_THUMB_DEFAULT",
    "MAP_ASSETS_THUMB_MAX",
    "MAP_ASSETS_THUMB_MIN",
    "METADATA_KIND_DIRS",
    "AnimationMetadata",
    "AssetMetadata",
    "GridToggles",
    "MapMetadata",
    "MetadataEnvelope",
    "MetadataKind",
    "clamp_thumb_size",
    "grid_params_from_metadata_dict",
    "grid_params_to_metadata_dict",
    "metadata_file_path",
    "resolve_target_key",
)

_LAZY_EXPORTS: dict[str, str] = {
    "METADATA_KIND_DIRS": f"{__name__}.base",
    "MetadataEnvelope": f"{__name__}.base",
    "MetadataKind": f"{__name__}.base",
    "grid_params_from_metadata_dict": f"{__name__}.base",
    "grid_params_to_metadata_dict": f"{__name__}.base",
    "metadata_file_path": f"{__name__}.base",
    "resolve_target_key": f"{__name__}.base",
    "AnimationMetadata": f"{__name__}.animation",
    "AssetMetadata": f"{__name__}.asset",
    "GridToggles": f"{__name__}.map",
    "MapMetadata": f"{__name__}.map",
    "MAP_ASSETS_THUMB_DEFAULT": f"{__name__}.map",
    "MAP_ASSETS_THUMB_MAX": f"{__name__}.map",
    "MAP_ASSETS_THUMB_MIN": f"{__name__}.map",
    "clamp_thumb_size": f"{__name__}.map",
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
