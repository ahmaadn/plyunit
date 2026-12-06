"""Template schemas and default template builders for the text service."""

from __future__ import annotations

from collections.abc import Mapping

from ._constants import DEFAULT_TEMPLATE_SIZES
from ._models import TemplateText

type TemplateConfig = Mapping[str, Mapping[str, str | int | float | None]]
"""JSON-compatible template settings, keyed by template name."""


def build_default_templates() -> dict[str, TemplateText]:
    """Build independent built-in templates for one text service."""
    return {
        name: TemplateText(font_name="default", spacing=None, font_size=size)
        for name, size in DEFAULT_TEMPLATE_SIZES.items()
    }
