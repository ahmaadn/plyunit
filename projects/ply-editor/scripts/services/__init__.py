"""Editor service packages (lazy facade)."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .assets import AssetService as AssetService
    from .documents import DocumentService as DocumentService
    from .editor_camera import CameraCanvas2D as CameraCanvas2D
    from .history import HistoryService as HistoryService
    from .jobs import JobService as JobService
    from .logs import LogService as LogService
    from .metadata import MetadataService as MetadataService
    from .play import PlayService as PlayService
    from .project import ProjectService as ProjectService
    from .region_overlay import RegionOverlay as RegionOverlay
    from .scan import ScanWorker as ScanWorker

__all__ = (
    "AssetService",
    "CameraCanvas2D",
    "DocumentService",
    "HistoryService",
    "JobService",
    "LogService",
    "MetadataService",
    "PlayService",
    "ProjectService",
    "RegionOverlay",
    "ScanWorker",
)

_LAZY_EXPORTS: dict[str, str] = {
    "AssetService": f"{__name__}.assets",
    "CameraCanvas2D": f"{__name__}.editor_camera",
    "DocumentService": f"{__name__}.documents",
    "HistoryService": f"{__name__}.history",
    "JobService": f"{__name__}.jobs",
    "LogService": f"{__name__}.logs",
    "MetadataService": f"{__name__}.metadata",
    "PlayService": f"{__name__}.play",
    "ProjectService": f"{__name__}.project",
    "RegionOverlay": f"{__name__}.region_overlay",
    "ScanWorker": f"{__name__}.scan",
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
