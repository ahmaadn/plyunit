"""Internal constants for the text service."""

from __future__ import annotations

from collections.abc import Mapping

from plyunit._constants import (
    BASE_TEMPLATE_NAME as BASE_TEMPLATE_NAME,
    DEFAULT_TEMPLATE_SIZE as DEFAULT_TEMPLATE_SIZE,
    SPACING_DIVISOR as SPACING_DIVISOR,
)

DEFAULT_TEMPLATE_SIZES: Mapping[str, int] = {
    "base": 16,
    "small": 12,
    "medium": 16,
    "large": 24,
    "huge": 32,
}
