"""Texture configuration, atlas packing, and Assets service."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from plyunit.handler import Image, ResizeMode

    from .schemas import ImageConfig, SpriteSheetConfig, TextureConfig, TextureProperty
    from .service import Assets

__all__ = (
    "Assets",
    "Image",
    "ImageConfig",
    "ResizeMode",
    "SpriteSheetConfig",
    "TextureConfig",
    "TextureProperty",
)

__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "Assets": "plyunit.services.assets.service",
        "ImageConfig": "plyunit.services.assets.schemas",
        "SpriteSheetConfig": "plyunit.services.assets.schemas",
        "TextureConfig": "plyunit.services.assets.schemas",
        "TextureProperty": "plyunit.services.assets.schemas",
        "Image": "plyunit.handler",
        "ResizeMode": "plyunit.handler",
    },
    global_dict=globals(),
    all_exports=__all__,
)
