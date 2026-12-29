"""Generic ``NodeUnit`` subclasses not tied to a single service."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from plyunit.nodes.camera2d import Camera2D as Camera2D
    from plyunit.nodes.canvas_layer import CanvasLayer as CanvasLayer
    from plyunit.nodes.line2d import (
        Line2D as Line2D,
        LineCapMode as LineCapMode,
        LineJointMode as LineJointMode,
        LineTextureMode as LineTextureMode,
    )
    from plyunit.nodes.parallax2d import Parallax2D as Parallax2D
    from plyunit.nodes.path2d import Path2D as Path2D
    from plyunit.nodes.tilemap import (
        AutotileProcessor as AutotileProcessor,
        TileMapNode as TileMapNode,
    )
    from plyunit.nodes.visibility_notifier import (
        VisibleOnScreenNotifier2D as VisibleOnScreenNotifier2D,
    )

__all__ = (
    "AutotileProcessor",
    "Camera2D",
    "CanvasLayer",
    "Line2D",
    "LineCapMode",
    "LineJointMode",
    "LineTextureMode",
    "Parallax2D",
    "Path2D",
    "TileMapNode",
    "VisibleOnScreenNotifier2D",
)

__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "AutotileProcessor": "plyunit.nodes.tilemap",
        "Camera2D": "plyunit.nodes.camera2d",
        "CanvasLayer": "plyunit.nodes.canvas_layer",
        "Line2D": "plyunit.nodes.line2d",
        "LineCapMode": "plyunit.nodes.line2d",
        "LineJointMode": "plyunit.nodes.line2d",
        "LineTextureMode": "plyunit.nodes.line2d",
        "Parallax2D": "plyunit.nodes.parallax2d",
        "Path2D": "plyunit.nodes.path2d",
        "TileMapNode": "plyunit.nodes.tilemap",
        "VisibleOnScreenNotifier2D": "plyunit.nodes.visibility_notifier",
    },
    global_dict=globals(),
    all_exports=__all__,
)
