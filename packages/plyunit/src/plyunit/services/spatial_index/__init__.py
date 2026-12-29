"""Opt-in spatial index service."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from .service import SpatialIndex

__all__ = ("SpatialIndex",)

__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "SpatialIndex": "plyunit.services.spatial_index.service",
    },
    global_dict=globals(),
    all_exports=__all__,
)
