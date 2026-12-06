"""Service-local helpers for text layout and spacing."""

from __future__ import annotations

from plyunit.utils.math import finite_float

from ._constants import SPACING_DIVISOR


def validate_font_size(font_size: int) -> int:
    """Return a positive font size.

    Args:
        font_size: Requested size in pixels.

    Returns:
        The validated size.

    Raises:
        ValueError: If the size is not a positive integer.
    """
    if not isinstance(font_size, int) or font_size <= 0:
        raise ValueError("font_size must be a positive integer")
    return font_size


def resolve_spacing(
    spacing: float | None, template_spacing: float | None, font_size: int
) -> float:
    """Resolve explicit, template, or size-derived letter spacing.

    Args:
        spacing: Per-call override; zero is an explicit override.
        template_spacing: Template setting used when the override is absent.
        font_size: Positive target size in pixels.

    Returns:
        Finite extra pixels between characters.

    Raises:
        ValueError: If the resulting spacing is not finite.
    """
    gap = spacing if spacing is not None else template_spacing
    if gap is None:
        gap = font_size / SPACING_DIVISOR
    return finite_float(gap, "spacing")


