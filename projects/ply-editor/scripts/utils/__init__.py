"""Shared non-service editor utilities (lazy facade)."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .clipboard import (
        ClipboardService as ClipboardService,
        ObjectsClipboard as ObjectsClipboard,
        TileRectClipboard as TileRectClipboard,
    )
    from .dialog import (
        ask_open_json as ask_open_json,
        ask_project_folder as ask_project_folder,
        ask_save_json as ask_save_json,
    )
    from .file_tree import (
        DirEntry as DirEntry,
        FileEntry as FileEntry,
        FileKind as FileKind,
        FileTree as FileTree,
    )
    from .map_io import (
        bake_and_write_map as bake_and_write_map,
        build_raw_map_dict as build_raw_map_dict,
        load_map_document as load_map_document,
        source_size as source_size,
        tile_dest_rect as tile_dest_rect,
        tile_is_oversized as tile_is_oversized,
        tile_overhang as tile_overhang,
    )
    from .viewport import (
        ViewportProvider as ViewportProvider,
        ViewportRect as ViewportRect,
    )

__all__ = (
    "ClipboardService",
    "DirEntry",
    "FileEntry",
    "FileKind",
    "FileTree",
    "ObjectsClipboard",
    "TileRectClipboard",
    "ViewportProvider",
    "ViewportRect",
    "ask_open_json",
    "ask_project_folder",
    "ask_save_json",
    "bake_and_write_map",
    "build_raw_map_dict",
    "load_map_document",
    "source_size",
    "tile_dest_rect",
    "tile_is_oversized",
    "tile_overhang",
)

_LAZY_EXPORTS: dict[str, str] = {
    "ClipboardService": f"{__name__}.clipboard",
    "DirEntry": f"{__name__}.file_tree",
    "FileEntry": f"{__name__}.file_tree",
    "FileKind": f"{__name__}.file_tree",
    "FileTree": f"{__name__}.file_tree",
    "ObjectsClipboard": f"{__name__}.clipboard",
    "TileRectClipboard": f"{__name__}.clipboard",
    "ViewportProvider": f"{__name__}.viewport",
    "ViewportRect": f"{__name__}.viewport",
    "ask_open_json": f"{__name__}.dialog",
    "ask_project_folder": f"{__name__}.dialog",
    "ask_save_json": f"{__name__}.dialog",
    "bake_and_write_map": f"{__name__}.map_io",
    "build_raw_map_dict": f"{__name__}.map_io",
    "load_map_document": f"{__name__}.map_io",
    "source_size": f"{__name__}.map_io",
    "tile_dest_rect": f"{__name__}.map_io",
    "tile_is_oversized": f"{__name__}.map_io",
    "tile_overhang": f"{__name__}.map_io",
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
