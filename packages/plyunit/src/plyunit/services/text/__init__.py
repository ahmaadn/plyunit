from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

from .shape import (
    RESERVED_FONT_NAME,
    ShapeCache,
    ShapedText,
    ShapeKey,
    TemplateConfig,
    TemplateText,
)

if TYPE_CHECKING:
    from plyunit.handler import Font

    from .service import Text

__all__ = (
    "RESERVED_FONT_NAME",
    "Font",
    "ShapeCache",
    "ShapeKey",
    "ShapedText",
    "TemplateConfig",
    "TemplateText",
    "Text",
)


__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "Font": "plyunit.handler",
        "Text": "plyunit.services.text.service",
    },
    global_dict=globals(),
    all_exports=__all__,
)
