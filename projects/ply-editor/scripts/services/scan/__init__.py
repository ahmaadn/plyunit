"""Background project folder scanner service."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .service import (
        JSON_KIND_ANIMATION as JSON_KIND_ANIMATION,
        JSON_KIND_IMAGE_CONFIG as JSON_KIND_IMAGE_CONFIG,
        JSON_KIND_MAP as JSON_KIND_MAP,
        JSON_KIND_OTHER as JSON_KIND_OTHER,
        JSONKind as JSONKind,
        ScanEntry as ScanEntry,
        ScanJob as ScanJob,
        ScanProgress as ScanProgress,
        ScanResult as ScanResult,
        ScanState as ScanState,
        ScanWorker as ScanWorker,
        classify_json as classify_json,
        iter_files as iter_files,
        scan_project as scan_project,
    )

__all__ = (
    "JSON_KIND_ANIMATION",
    "JSON_KIND_IMAGE_CONFIG",
    "JSON_KIND_MAP",
    "JSON_KIND_OTHER",
    "JSONKind",
    "ScanEntry",
    "ScanJob",
    "ScanProgress",
    "ScanResult",
    "ScanState",
    "ScanWorker",
    "classify_json",
    "iter_files",
    "scan_project",
)

_LAZY_EXPORTS: dict[str, str] = {
    "JSONKind": f"{__name__}.service",
    "JSON_KIND_ANIMATION": f"{__name__}.service",
    "JSON_KIND_IMAGE_CONFIG": f"{__name__}.service",
    "JSON_KIND_MAP": f"{__name__}.service",
    "JSON_KIND_OTHER": f"{__name__}.service",
    "ScanEntry": f"{__name__}.service",
    "ScanJob": f"{__name__}.service",
    "ScanProgress": f"{__name__}.service",
    "ScanResult": f"{__name__}.service",
    "ScanState": f"{__name__}.service",
    "ScanWorker": f"{__name__}.service",
    "classify_json": f"{__name__}.service",
    "iter_files": f"{__name__}.service",
    "scan_project": f"{__name__}.service",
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
