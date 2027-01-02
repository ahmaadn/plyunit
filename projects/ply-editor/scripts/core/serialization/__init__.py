"""Lazy-loading facade for editor JSON serialization helpers."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from scripts.core.serialization.json_io import (
        delete_file_safe as delete_file_safe,
        read_json_safe as read_json_safe,
        write_json_atomic as write_json_atomic,
    )

__all__ = (
    "delete_file_safe",
    "read_json_safe",
    "write_json_atomic",
)

_LAZY_EXPORTS: dict[str, str] = {
    "delete_file_safe": f"{__name__}.json_io",
    "read_json_safe": f"{__name__}.json_io",
    "write_json_atomic": f"{__name__}.json_io",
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
