"""Text shaping, templates, and Text service."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from plyunit.handler import Font

    from ._cache import ShapeCache
    from ._models import ShapedText, TemplateText
    from ._types import ShapeKey
    from .components import TextAlign, TextRenderer, TextVAlign
    from .exceptions import TextError
    from .schemas import TemplateConfig
    from .service import Text

__all__ = (
    "Font",
    "ShapeCache",
    "ShapeKey",
    "ShapedText",
    "TemplateConfig",
    "TemplateText",
    "Text",
    "TextAlign",
    "TextError",
    "TextRenderer",
    "TextVAlign",
)


__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "Font": "plyunit.handler",
        "Text": "plyunit.services.text.service",
        "TextAlign": "plyunit.services.text.components.text_renderer",
        "TextError": "plyunit.services.text.exceptions",
        "TextRenderer": "plyunit.services.text.components.text_renderer",
        "TextVAlign": "plyunit.services.text.components.text_renderer",
        "ShapeCache": "plyunit.services.text._cache",
        "ShapeKey": "plyunit.services.text._types",
        "ShapedText": "plyunit.services.text._models",
        "TemplateText": "plyunit.services.text._models",
        "TemplateConfig": "plyunit.services.text.schemas",
    },
    global_dict=globals(),
    all_exports=__all__,
)
