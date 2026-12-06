"""Camera2D — center-follow 2D camera service."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from .service import Camera2D

__all__ = ("Camera2D",)

__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "Camera2D": "plyunit.services.camera2d.service",
    },
    global_dict=globals(),
    all_exports=__all__,
)
