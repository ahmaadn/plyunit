"""Lazy facade for Text service components."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from .text_renderer import TextAlign, TextRenderer, TextVAlign

__all__ = ("TextAlign", "TextRenderer", "TextVAlign")

__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "TextAlign": "plyunit.services.text.components.text_renderer",
        "TextRenderer": "plyunit.services.text.components.text_renderer",
        "TextVAlign": "plyunit.services.text.components.text_renderer",
    },
    global_dict=globals(),
    all_exports=__all__,
)
