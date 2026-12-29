"""Pure texture parameter models free of raylib imports.

Integer enum values match raylib's ``TextureFilter`` and ``TextureWrap``
constants so ``AssetService`` can convert without losing fidelity.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import IntEnum
from typing import Any, Final

from scripts.core.models.color import ColorU8

__all__ = (
    "TEXTURE_FILTER_OPTIONS",
    "TEXTURE_WRAP_OPTIONS",
    "TextureFilterMode",
    "TextureParams",
    "TextureWrapMode",
)


class TextureFilterMode(IntEnum):
    """Texture sampling filter modes matching raylib integer values."""

    POINT = 0
    BILINEAR = 1
    TRILINEAR = 2
    ANISOTROPIC_4X = 3
    ANISOTROPIC_8X = 4
    ANISOTROPIC_16X = 5


class TextureWrapMode(IntEnum):
    """Texture coordinate wrap modes matching raylib integer values."""

    REPEAT = 0
    CLAMP = 1
    MIRROR_REPEAT = 2
    MIRROR_CLAMP = 3


TEXTURE_FILTER_OPTIONS: Final[tuple[tuple[str, TextureFilterMode], ...]] = (
    ("Point", TextureFilterMode.POINT),
    ("Bilinear", TextureFilterMode.BILINEAR),
    ("Trilinear", TextureFilterMode.TRILINEAR),
    ("Anisotropic 4x", TextureFilterMode.ANISOTROPIC_4X),
    ("Anisotropic 8x", TextureFilterMode.ANISOTROPIC_8X),
    ("Anisotropic 16x", TextureFilterMode.ANISOTROPIC_16X),
)

TEXTURE_WRAP_OPTIONS: Final[tuple[tuple[str, TextureWrapMode], ...]] = (
    ("Repeat", TextureWrapMode.REPEAT),
    ("Clamp", TextureWrapMode.CLAMP),
    ("Mirror Repeat", TextureWrapMode.MIRROR_REPEAT),
    ("Mirror Clamp", TextureWrapMode.MIRROR_CLAMP),
)


@dataclass(slots=True)
class TextureParams:
    """Backend-neutral texture import/sampler settings."""

    filter: TextureFilterMode = TextureFilterMode.POINT
    wrap: TextureWrapMode = TextureWrapMode.CLAMP
    mipmap: bool = False
    srgb: bool = True
    premultiply_alpha: bool = False
    color_key: ColorU8 = field(default_factory=lambda: (0, 0, 0, 255))

    def copy(self) -> TextureParams:
        """Return an independent shallow copy of these parameters."""
        return replace(self)

    def matches(self, other: TextureParams) -> bool:
        """Return ``True`` when all normalized parameter values match."""
        return (
            int(self.filter) == int(other.filter)
            and int(self.wrap) == int(other.wrap)
            and self.mipmap == other.mipmap
            and self.srgb == other.srgb
            and self.premultiply_alpha == other.premultiply_alpha
            and tuple(self.color_key) == tuple(other.color_key)
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize into JSON-compatible values matching plyunit schema."""
        return {
            "filter": self.filter.name.lower(),
            "wrap": self.wrap.name.lower(),
            "mipmap": self.mipmap,
            "srgb": self.srgb,
            "premultiply_alpha": self.premultiply_alpha,
            "color_key": self.color_key,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TextureParams:
        """Parse from a JSON dict, falling back cleanly for valid ints/strings."""
        out = cls()
        raw_filter = data.get("filter")
        if isinstance(raw_filter, str):
            key = raw_filter.strip().upper().removeprefix("TEXTURE_FILTER_")
            if key in TextureFilterMode.__members__:
                out.filter = TextureFilterMode[key]
        elif isinstance(raw_filter, int) and not isinstance(raw_filter, bool):
            out.filter = TextureFilterMode(raw_filter)

        raw_wrap = data.get("wrap")
        if isinstance(raw_wrap, str):
            key = raw_wrap.strip().upper().removeprefix("TEXTURE_WRAP_")
            if key in TextureWrapMode.__members__:
                out.wrap = TextureWrapMode[key]
        elif isinstance(raw_wrap, int) and not isinstance(raw_wrap, bool):
            out.wrap = TextureWrapMode(raw_wrap)

        if "mipmap" in data:
            out.mipmap = bool(data["mipmap"])
        if "srgb" in data:
            out.srgb = bool(data["srgb"])
        if "premultiply_alpha" in data:
            out.premultiply_alpha = bool(data["premultiply_alpha"])
        raw_key = data.get("color_key")
        if isinstance(raw_key, (list, tuple)) and len(raw_key) == 4:
            out.color_key = (
                int(raw_key[0]),
                int(raw_key[1]),
                int(raw_key[2]),
                int(raw_key[3]),
            )
        return out
