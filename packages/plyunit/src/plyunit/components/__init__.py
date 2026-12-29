"""Generic ``Component`` subclasses not tied to a single service."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from plyunit.components.mesh2d import (
        Mesh2D as Mesh2D,
        MeshPrimitive as MeshPrimitive,
    )
    from plyunit.components.nine_patch import NinePatchRenderer as NinePatchRenderer
    from plyunit.components.shape import (
        CircleShapeSpec as CircleShapeSpec,
        EllipseShapeSpec as EllipseShapeSpec,
        LineShapeSpec as LineShapeSpec,
        PolygonShapeSpec as PolygonShapeSpec,
        RectShapeSpec as RectShapeSpec,
        RingShapeSpec as RingShapeSpec,
        ShapeRenderer as ShapeRenderer,
        ShapeSpec as ShapeSpec,
    )
    from plyunit.components.sprite import SpriteRenderer as SpriteRenderer
    from plyunit.components.transform import (
        Transform2D as Transform2D,
        TransformState as TransformState,
    )

__all__ = (
    "CircleShapeSpec",
    "EllipseShapeSpec",
    "LineShapeSpec",
    "Mesh2D",
    "MeshPrimitive",
    "NinePatchRenderer",
    "PolygonShapeSpec",
    "RectShapeSpec",
    "RingShapeSpec",
    "ShapeRenderer",
    "ShapeSpec",
    "SpriteRenderer",
    "Transform2D",
    "TransformState",
)

__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "CircleShapeSpec": "plyunit.components.shape",
        "EllipseShapeSpec": "plyunit.components.shape",
        "LineShapeSpec": "plyunit.components.shape",
        "Mesh2D": "plyunit.components.mesh2d",
        "MeshPrimitive": "plyunit.components.mesh2d",
        "NinePatchRenderer": "plyunit.components.nine_patch",
        "PolygonShapeSpec": "plyunit.components.shape",
        "RectShapeSpec": "plyunit.components.shape",
        "RingShapeSpec": "plyunit.components.shape",
        "ShapeRenderer": "plyunit.components.shape",
        "ShapeSpec": "plyunit.components.shape",
        "SpriteRenderer": "plyunit.components.sprite",
        "Transform2D": "plyunit.components.transform",
        "TransformState": "plyunit.components.transform",
    },
    global_dict=globals(),
    all_exports=__all__,
)
