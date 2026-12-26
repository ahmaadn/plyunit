"""Pure RGBA color types and parsing helpers."""

from __future__ import annotations

__all__ = (
    "ColorFloat",
    "ColorU8",
    "color_to_u8",
    "format_hex_color",
    "parse_color",
)

ColorFloat = tuple[float, float, float, float]
ColorU8 = tuple[int, int, int, int]


def color_to_u8(rgba: ColorFloat) -> ColorU8:
    """Convert normalized RGBA ``(0..1)`` to byte RGBA ``(0..255)``."""
    return (
        round(rgba[0] * 255),
        round(rgba[1] * 255),
        round(rgba[2] * 255),
        round(rgba[3] * 255),
    )


def format_hex_color(rgba: ColorFloat) -> str:
    """Format a normalized RGBA tuple as ``#RRGGBB`` or ``#RRGGBBAA``."""
    r, g, b, a = color_to_u8(rgba)
    if a >= 255:
        return f"#{r:02X}{g:02X}{b:02X}"
    return f"#{r:02X}{g:02X}{b:02X}{a:02X}"


def parse_color(value: object) -> ColorFloat | None:
    """Parse ``#RRGGBB``, ``#RRGGBBAA``, or a 3/4-number sequence into RGBA floats."""
    if isinstance(value, str):
        raw = value.strip().removeprefix("#")
        if len(raw) not in (6, 8):
            return None
        try:
            r = int(raw[0:2], 16) / 255.0
            g = int(raw[2:4], 16) / 255.0
            b = int(raw[4:6], 16) / 255.0
            a = int(raw[6:8], 16) / 255.0 if len(raw) == 8 else 1.0
        except ValueError:
            return None
        return (r, g, b, a)

    if isinstance(value, (list, tuple)) and len(value) in (3, 4):
        try:
            nums = [float(c) for c in value]
        except (TypeError, ValueError):
            return None
        if len(nums) == 3:
            nums.append(1.0)
        if any(c > 1.0 for c in nums):
            nums = [max(0.0, min(1.0, c / 255.0)) for c in nums]
        else:
            nums = [max(0.0, min(1.0, c)) for c in nums]
        return (nums[0], nums[1], nums[2], nums[3])

    return None
