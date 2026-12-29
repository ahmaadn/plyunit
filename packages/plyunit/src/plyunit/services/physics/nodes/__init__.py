"""Physics query nodes (``RayCast2D``, ``ShapeCast2D``)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from plyunit.services.physics.nodes.raycast2d import RayCast2D as RayCast2D
    from plyunit.services.physics.nodes.shapecast2d import ShapeCast2D as ShapeCast2D

__all__ = (
    "RayCast2D",
    "ShapeCast2D",
)

__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "RayCast2D": "plyunit.services.physics.nodes.raycast2d",
        "ShapeCast2D": "plyunit.services.physics.nodes.shapecast2d",
    },
    global_dict=globals(),
    all_exports=__all__,
)
