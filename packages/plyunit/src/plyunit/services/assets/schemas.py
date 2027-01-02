"""Backend-neutral image and spritesheet configuration schemas."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import IntEnum
from pathlib import Path
from typing import Any, Literal, Required, TypedDict, cast

from raylib.enums import TextureFilter, TextureWrap

from plyunit.core.types import ColorType, RectType


def _coerce_enum_int[E: IntEnum](value: Any, enum_cls: type[E], label: str) -> E:
    """Validate an enum member or integer against ``enum_cls`` (rejecting ``bool``)."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"Unknown {label}: {value!r}")
    try:
        return enum_cls(value)
    except ValueError:
        raise ValueError(f"Unknown {label}: {value!r}") from None


def _parse_enum[E: IntEnum](
    value: Any, enum_cls: type[E], prefix: str, label: str
) -> E:
    """Parse a raylib enum member, integer constant, or short/full enum name."""
    if isinstance(value, str):
        key = value.strip().upper()
        member = enum_cls.__members__.get(key)
        if member is None:
            member = enum_cls.__members__.get(f"{prefix}{key}")
        if member is not None:
            return member
        raise ValueError(f"Unknown {label}: {value!r}")
    return _coerce_enum_int(value, enum_cls, label)


def _parse_texture_filter(value: Any) -> TextureFilter:
    """Parse a raylib ``TextureFilter`` value or name."""
    return _parse_enum(value, TextureFilter, "TEXTURE_FILTER_", "texture filter")


def _parse_texture_wrap(value: Any) -> TextureWrap:
    """Parse a raylib ``TextureWrap`` value or name."""
    return _parse_enum(value, TextureWrap, "TEXTURE_WRAP_", "texture wrap")


class TextureConfig(TypedDict, total=False):
    """Texture properties for a JSON-loaded image asset.

    All keys are optional; the runtime defaults live on
    :class:`TextureProperty`.

    Attributes:
        filter: Texture filter mode (``"point"``, ``"bilinear"``, ``"trilinear"``,
            ``"anisotropic_4x"``, ``"anisotropic_8x"``, ``"anisotropic_16x"``, or
            a raylib ``TextureFilter`` / integer constant).
        wrap: Texture wrap mode (``"repeat"``, ``"clamp"``, ``"mirror_repeat"``,
            ``"mirror_clamp"``, or a raylib ``TextureWrap`` / integer constant).
        mipmap: Whether to generate mipmaps.
        srgb: Whether to use the sRGB color space.
        premultiply_alpha: Whether to pre-multiply the alpha channel.
        color_key: Color replaced with transparency on load.
    """

    filter: (
        Literal[
            "point",
            "bilinear",
            "trilinear",
            "anisotropic_4x",
            "anisotropic_8x",
            "anisotropic_16x",
        ]
        | TextureFilter
        | int
    )
    wrap: (
        Literal["repeat", "clamp", "mirror_repeat", "mirror_clamp"] | TextureWrap | int
    )
    mipmap: bool
    srgb: bool
    premultiply_alpha: bool
    color_key: ColorType


class ImageConfig(TypedDict, total=False):
    """JSON configuration for a single image asset.

    Attributes:
        id: Unique ID for the asset.
        name: Optional display name.
        image_path: Path to the image file (relative to the asset base).
        texture: Texture property configuration.
        config_path: Path of the JSON configuration file (injected by
            ``Assets`` when loading from disk).
        type: The asset kind (always "image").
    """

    id: Required[str]
    name: str | None
    image_path: Required[str]
    texture: TextureConfig
    config_path: Path | str
    type: Literal["image"]


class _RegionType(TypedDict, total=True):
    """A named spritesheet region.

    Attributes:
        name: Unique name of the region within the spritesheet.
        rect: Region rectangle (x, y, w, h).
    """

    name: Required[str]
    rect: Required[RectType]


class SpriteSheetConfig(ImageConfig):
    """JSON configuration for a spritesheet asset.

    Attributes:
        regions: Named sub-rectangles, either a mapping of names to
            rectangles or a list of ``{"name": ..., "rect": ...}``
            entries.
        type: The asset kind (always "spritesheet").

    See Also:
        :class:`ImageConfig`: Inherited keys (``id``, ``name``,
        ``image_path``, ``texture``).
    """

    regions: Required[dict[str, RectType] | list[_RegionType]]
    type: Literal["spritesheet"]  # pyrefly: ignore [bad-typed-dict-key]


@dataclass(slots=True)
class TextureProperty:
    """Texture property configuration (runtime).

    Attributes:
        filter: Texture filter mode (``TextureFilter`` enum or raylib
            ``TEXTURE_FILTER_*`` constant).
        wrap: Texture wrap mode (``TextureWrap`` enum or raylib
            ``TEXTURE_WRAP_*`` constant).
        mipmap: Whether to generate mipmaps.
        srgb: Whether to use the sRGB color space.
        premultiply_alpha: Whether to pre-multiply the alpha channel.
        color_key: Color replaced with transparency on load.
    """

    filter: TextureFilter | int = TextureFilter.TEXTURE_FILTER_POINT
    wrap: TextureWrap | int = TextureWrap.TEXTURE_WRAP_CLAMP
    mipmap: bool = False
    srgb: bool = True
    premultiply_alpha: bool = False
    color_key: ColorType = field(default_factory=lambda: (0, 0, 0, 255))

    @classmethod
    def from_dict(
        cls, data: TextureConfig, *, default: TextureProperty | None = None
    ) -> TextureProperty:
        """Build settings, overriding defaults only for supplied keys.

        Args:
            data: JSON texture settings.
            default: Settings to inherit for omitted keys.

        Returns:
            An independent settings object; neither input is modified.

        Raises:
            ValueError: If a filter, wrap mode, or color key is invalid.
        """
        base = replace(default) if default is not None else cls()
        if "filter" in data:
            base.filter = _parse_texture_filter(data["filter"])
        if "wrap" in data:
            base.wrap = _parse_texture_wrap(data["wrap"])
        if "mipmap" in data:
            base.mipmap = data["mipmap"]
        if "srgb" in data:
            base.srgb = data["srgb"]
        if "premultiply_alpha" in data:
            base.premultiply_alpha = data["premultiply_alpha"]
        if "color_key" in data:
            color_key = data["color_key"]
            if (
                not isinstance(color_key, (list, tuple))
                or len(color_key) != 4
                or any(
                    not isinstance(channel, int) or not 0 <= channel <= 255
                    for channel in color_key
                )
            ):
                raise ValueError("Texture color_key must contain four RGBA bytes")
            base.color_key = tuple(color_key)
        return base

    def to_dict(self) -> TextureConfig:
        """Serialize the settings into JSON-compatible values."""
        filter_mode = _coerce_enum_int(self.filter, TextureFilter, "texture filter")
        wrap_mode = _coerce_enum_int(self.wrap, TextureWrap, "texture wrap")
        return TextureConfig(
            filter=cast(
                Literal[
                    "point",
                    "bilinear",
                    "trilinear",
                    "anisotropic_4x",
                    "anisotropic_8x",
                    "anisotropic_16x",
                ],
                filter_mode.name.removeprefix("TEXTURE_FILTER_").lower(),
            ),
            wrap=cast(
                Literal["repeat", "clamp", "mirror_repeat", "mirror_clamp"],
                wrap_mode.name.removeprefix("TEXTURE_WRAP_").lower(),
            ),
            mipmap=self.mipmap,
            srgb=self.srgb,
            premultiply_alpha=self.premultiply_alpha,
            color_key=self.color_key,
        )

    def dedup_tuple(self) -> tuple[tuple[str, Any], ...]:
        """Return canonical hashable import settings for texture deduplication."""
        filter_mode = _coerce_enum_int(self.filter, TextureFilter, "texture filter")
        wrap_mode = _coerce_enum_int(self.wrap, TextureWrap, "texture wrap")
        return (
            ("color_key", tuple(self.color_key)),
            ("filter", int(filter_mode)),
            ("mipmap", bool(self.mipmap)),
            ("premultiply_alpha", bool(self.premultiply_alpha)),
            ("srgb", bool(self.srgb)),
            ("wrap", int(wrap_mode)),
        )
