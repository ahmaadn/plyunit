"""Raylib window, display scaling, VSync, graphics, and frame-clock service."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from ._layout import (
        compute_viewport,
        compute_virtual_size,
        virtual_to_window,
        window_to_virtual,
    )
    from ._types import (
        DisplayMode,
        ScaleMode,
        StretchMode,
        Viewport,
    )
    from .service import Window

__all__ = (
    "DisplayMode",
    "ScaleMode",
    "StretchMode",
    "Viewport",
    "Window",
    "compute_viewport",
    "compute_virtual_size",
    "virtual_to_window",
    "window_to_virtual",
)

__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "DisplayMode": "plyunit.services.window._types",
        "ScaleMode": "plyunit.services.window._types",
        "StretchMode": "plyunit.services.window._types",
        "Viewport": "plyunit.services.window._types",
        "compute_viewport": "plyunit.services.window._layout",
        "compute_virtual_size": "plyunit.services.window._layout",
        "virtual_to_window": "plyunit.services.window._layout",
        "window_to_virtual": "plyunit.services.window._layout",
        "Window": "plyunit.services.window.service",
    },
    global_dict=globals(),
    all_exports=__all__,
)
