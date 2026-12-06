"""Raylib window and frame-clock service."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from .service import Window

__all__ = ("Window",)

__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "Window": "plyunit.services.window.service",
    },
    global_dict=globals(),
    all_exports=__all__,
)
