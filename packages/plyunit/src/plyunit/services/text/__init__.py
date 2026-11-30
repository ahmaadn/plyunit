from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

from .shape import ShapeCache

if TYPE_CHECKING:
    from plyunit.backends.integrations import Font, Text
    from plyunit.backends.integrations.raylib.text import (
        ShapeCache,
        ShapedText,
        ShapeKey,
        TemplateText,
    )

__all__ = ("Font", "ShapeCache", "ShapeKey", "ShapedText", "TemplateText", "Text")


__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "Font": "plyunit.backends.integrations",
        "Text": "plyunit.backends.integrations",
        "ShapeCache": "plyunit.backends.integrations.raylib.text",
        "ShapedText": "plyunit.backends.integrations.raylib.text",
        "ShapeKey": "plyunit.backends.integrations.raylib.text",
        "TemplateText": "plyunit.backends.integrations.raylib.text",
    },
    global_dict=globals(),
    all_exports=__all__,
)
