"""Raylib resource handles with identity semantics."""

from __future__ import annotations

import logging
from collections.abc import Buffer
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import raylib as rl

from plyunit.utils import bstr, ffi

if TYPE_CHECKING:
    from plyunit.core.types import ColorType, RectType, TextureID
    from plyunit.services.assets.schemas import TextureProperty

type PixelBuffer = Buffer
"""Any Python buffer (``bytes``, ``bytearray``, ``memoryview``,
``NativeBuffer``, NumPy ``ndarray``, etc.) accepted by streaming uploads.
"""

type ResizeMode = Literal["bilinear", "nn", "canvas"]
"""CPU image resize algorithm."""

__all__ = (
    "Font",
    "Image",
    "PixelBuffer",
    "RenderTexture",
    "ResizeMode",
    "Shader",
    "StreamingTexture",
    "Texture2D",
    "TextureTarget",
)

logger = logging.getLogger(__name__)


def color_or_default(
    value: ColorType | None, default: ColorType = (0, 0, 0, 0)
) -> ColorType:
    """Return an RGBA tuple accepted by raylib (``None`` -> ``default``)."""
    return value if value is not None else default


@dataclass(frozen=True, slots=True, eq=False)
class Image:
    """CPU image backed by a ``raylib.Image``.

    Size and format are read from the struct on every access because raylib
    edits images in place (crop / resize / rotate change them).
    """

    raw_image: rl.Image

    @classmethod
    def load(cls, path: str | Path) -> Image:
        """Decode an image file."""
        return cls(rl.LoadImage(bstr(str(path))))

    @classmethod
    def from_memory(cls, data: bytes, file_type: str) -> Image:
        """Decode an encoded image held in memory (``file_type`` like ``".png"``)."""
        # pyrefly: ignore[bad-argument-type]
        return cls(rl.LoadImageFromMemory(bstr(file_type), data, len(data)))

    @classmethod
    def from_texture(cls, texture: Texture2D) -> Image:
        """Read the whole GPU texture back into a CPU image (needs a window)."""
        return cls(rl.LoadImageFromTexture(texture.raw_texture))

    @classmethod
    def gen_color(
        cls, width: int, height: int, color: ColorType = (0, 0, 0, 0)
    ) -> Image:
        """Create a ``width x height`` image filled with a solid color."""
        if width <= 0 or height <= 0:
            raise ValueError(f"Image dimensions must be positive: {width}x{height}")
        return cls(rl.GenImageColor(width, height, color))

    @property
    def width(self) -> int:
        """Current width in pixels."""
        return self.raw_image.width

    @property
    def height(self) -> int:
        """Current height in pixels."""
        return self.raw_image.height

    @property
    def format_id(self) -> int:
        """Raylib ``PixelFormat`` of the image."""
        return self.raw_image.format

    def copy(self) -> Image:
        """Return an independent copy of this image."""
        return Image(rl.ImageCopy(self.raw_image))

    def unload(self) -> None:
        """Release this CPU image."""
        rl.UnloadImage(self.raw_image)

    def is_valid(self) -> bool:
        """Return ``True`` if the image holds usable pixels."""
        return rl.IsImageValid(self.raw_image)

    def get_color(self, x: int, y: int) -> ColorType:
        """Return the RGBA color at pixel ``(x, y)``."""
        c = rl.GetImageColor(self.raw_image, x, y)
        return int(c.r), int(c.g), int(c.b), int(c.a)

    def get_alpha_border(self, threshold: float) -> RectType:
        """Return the bounding box of pixels with alpha >= ``threshold``."""
        r = rl.GetImageAlphaBorder(self.raw_image, float(threshold))
        return float(r.x), float(r.y), float(r.width), float(r.height)

    def blit(self, src: Image, pos: tuple[int, int]) -> None:
        """Blit ``src`` onto this image at ``pos`` without scaling."""
        source = src.raw_image
        rl.ImageDrawImageRec(
            ffi.ptr(self.raw_image),
            source,
            (0, 0, source.width, source.height),
            pos,
            rl.WHITE,
        )

    def transform(
        self,
        *,
        crop_rect: RectType | None = None,
        resize: tuple[int, int] | None = None,
        resize_mode: ResizeMode = "bilinear",
        canvas_offset: tuple[int, int] = (0, 0),
        canvas_fill: ColorType | None = None,
        flip_h: bool = False,
        flip_v: bool = False,
        rotate_deg: int = 0,
        to_pot: bool = False,
    ) -> None:
        """Apply geometric transforms in the documented order."""
        raw_ptr = ffi.ptr(self.raw_image)
        if crop_rect is not None:
            rl.ImageCrop(raw_ptr, crop_rect)
        if resize is not None:
            self._resize(raw_ptr, resize, resize_mode, canvas_offset, canvas_fill)
        if flip_h:
            rl.ImageFlipHorizontal(raw_ptr)
        if flip_v:
            rl.ImageFlipVertical(raw_ptr)
        if rotate_deg != 0:
            self._rotate(raw_ptr, rotate_deg)
        if to_pot:
            rl.ImageToPOT(raw_ptr, color_or_default(canvas_fill))

    def apply_filters(
        self,
        *,
        replace_color: tuple[ColorType, ColorType] | None = None,
        tint: ColorType | None = None,
        brightness: int = 0,
        contrast: int = 0,
        invert: bool = False,
        grayscale: bool = False,
        blur: int = 0,
    ) -> None:
        """Apply color adjustments in the documented order."""
        raw_ptr = ffi.ptr(self.raw_image)
        if replace_color is not None:
            old, new = replace_color
            rl.ImageColorReplace(raw_ptr, old, new)
        if tint is not None:
            rl.ImageColorTint(raw_ptr, tint)
        if invert:
            rl.ImageColorInvert(raw_ptr)
        if brightness != 0:
            rl.ImageColorBrightness(raw_ptr, brightness)
        if contrast != 0:
            rl.ImageColorContrast(raw_ptr, contrast)
        if grayscale:
            rl.ImageColorGrayscale(raw_ptr)
        if blur > 0:
            rl.ImageBlurGaussian(raw_ptr, blur)

    def apply_alpha(
        self,
        *,
        premultiply: bool = False,
        clear_threshold: float | None = None,
        clear_color: ColorType | None = None,
        crop_threshold: float | None = None,
        mask_image: Image | None = None,
    ) -> None:
        """Apply alpha-channel operations in the documented order."""
        raw_ptr = ffi.ptr(self.raw_image)
        if premultiply:
            rl.ImageAlphaPremultiply(raw_ptr)
        if clear_threshold is not None:
            rl.ImageAlphaClear(
                raw_ptr, color_or_default(clear_color), float(clear_threshold)
            )
        if crop_threshold is not None:
            rl.ImageAlphaCrop(raw_ptr, float(crop_threshold))
        if mask_image is not None:
            rl.ImageAlphaMask(raw_ptr, mask_image.raw_image)

    @staticmethod
    def _resize(
        raw_ptr: Any,
        size: tuple[int, int],
        mode: ResizeMode,
        canvas_offset: tuple[int, int],
        canvas_fill: ColorType | None,
    ) -> None:
        """Resize ``raw_ptr`` according to ``mode``."""
        width, height = size
        if width <= 0 or height <= 0:
            raise ValueError(f"Image dimensions must be positive: {width}x{height}")
        if mode not in {"bilinear", "nn", "canvas"}:
            raise ValueError(f"Unknown image resize mode: {mode!r}")
        if mode == "nn":
            rl.ImageResizeNN(raw_ptr, width, height)
        elif mode == "canvas":
            offset_x, offset_y = canvas_offset
            rl.ImageResizeCanvas(
                raw_ptr,
                width,
                height,
                offset_x,
                offset_y,
                color_or_default(canvas_fill),
            )
        else:
            rl.ImageResize(raw_ptr, width, height)

    @staticmethod
    def _rotate(raw_ptr: Any, degrees: int) -> None:
        """Rotate; quarter turns use the lossless raylib routines."""
        degrees %= 360
        if degrees == 90:
            rl.ImageRotateCW(raw_ptr)
        elif degrees in (-90, 270):
            rl.ImageRotateCCW(raw_ptr)
        elif degrees != 0:
            rl.ImageRotate(raw_ptr, degrees)


@dataclass(frozen=True, slots=True, eq=False)
class Texture2D:
    """GPU texture (or a region of one) backed by a ``raylib.Texture``."""

    raw_texture: rl.Texture
    texture_id: TextureID
    parent_id: TextureID
    source_rect: RectType
    metadata: TextureProperty
    _owns_texture: bool = field(default=True, repr=False, kw_only=True)
    uid: str | None = field(default=None, kw_only=True)
    generation: int = field(default=0, kw_only=True)
    sub_asset: str | None = field(default=None, kw_only=True)
    _valid: bool = field(default=True, repr=False, kw_only=True)

    @property
    def asset_id(self) -> str:
        """Canonical logical asset identifier (including ``#sub`` when a region)."""
        return self.texture_id

    @property
    def is_valid(self) -> bool:
        """Return whether this handle has not been marked invalid/released."""
        return self._valid

    @classmethod
    def from_raw(
        cls,
        raw_texture: rl.Texture,
        *,
        texture_id: TextureID = "",
        metadata: TextureProperty | None = None,
        uid: str | None = None,
        generation: int = 0,
    ) -> Texture2D:
        """Wrap an existing raylib texture as a root handle covering all of it.

        Use this for textures created outside ``Assets`` (e.g. baked from
        primitives) before passing them to ``Assets.store_texture``, which
        assigns the final ID.
        """
        from plyunit.services.assets.schemas import TextureProperty

        return cls(
            raw_texture=raw_texture,
            texture_id=texture_id,
            parent_id=texture_id,
            source_rect=(
                0.0,
                0.0,
                float(raw_texture.width),
                float(raw_texture.height),
            ),
            metadata=metadata or TextureProperty(),
            uid=uid,
            generation=generation,
        )

    @property
    def width(self) -> int:
        """Width in pixels of the whole GPU texture."""
        return self.raw_texture.width

    @property
    def height(self) -> int:
        """Height in pixels of the whole GPU texture."""
        return self.raw_texture.height

    @property
    def format_id(self) -> int:
        """Raylib ``PixelFormat`` of the texture."""
        return self.raw_texture.format

    def derive(
        self,
        *,
        texture_id: TextureID,
        parent_id: TextureID,
        source_rect: RectType,
        uid: str | None = None,
        generation: int | None = None,
        sub_asset: str | None = None,
    ) -> Texture2D:
        """Return a handle on the same GPU texture with a new identity/region."""
        return replace(
            self,
            texture_id=texture_id,
            parent_id=parent_id,
            source_rect=source_rect,
            _owns_texture=self._owns_texture
            and self._is_root
            and parent_id == texture_id,
            uid=self.uid if uid is None else uid,
            generation=self.generation if generation is None else generation,
            sub_asset=self.sub_asset if sub_asset is None else sub_asset,
        )

    @property
    def _is_root(self) -> bool:
        """Return whether this handle names a root rather than a texture region."""
        return self.parent_id == self.texture_id


@dataclass(slots=True, eq=False)
class Shader:
    """Shader resource and its per-handle uniform-location cache.

    Attributes:
        raw_shader: Native raylib shader object, or ``None`` after unloading.
        locations: Resolved uniform locations keyed by name.
        asset_id: Canonical logical asset ID within the ``shader`` domain.
        uid: Optional immutable UID from ``.meta.json``.
        generation: Registry generation assigned when loaded.
    """

    raw_shader: rl.Shader | None
    locations: dict[str, int] = field(default_factory=dict, repr=False)
    _valid: bool = field(default=True, repr=False)
    asset_id: str = field(default="", kw_only=True)
    uid: str | None = field(default=None, kw_only=True)
    generation: int = field(default=0, kw_only=True)

    @property
    def is_valid(self) -> bool:
        """Return True while the underlying shader has not been unloaded."""
        return self._valid and self.raw_shader is not None

    @classmethod
    def from_raw(
        cls,
        raw_shader: rl.Shader,
        *,
        asset_id: str = "",
        uid: str | None = None,
        generation: int = 0,
    ) -> Shader:
        """Wrap a newly loaded raylib shader with an empty location cache."""
        return cls(raw_shader, asset_id=asset_id, uid=uid, generation=generation)


@dataclass(frozen=True, slots=True, eq=False)
class RenderTexture:
    """Offscreen render target backed by a ``raylib.RenderTexture``."""

    raw_render_texture: rl.RenderTexture
    _texture_cache: Texture2D | None = field(default=None, init=False, repr=False)

    @property
    def texture(self) -> Texture2D:
        """Return a stable handle for the render target's color attachment."""
        texture = self._texture_cache
        if texture is None:
            texture = replace(
                Texture2D.from_raw(self.raw_render_texture.texture), _owns_texture=False
            )
            object.__setattr__(self, "_texture_cache", texture)
        return texture

    @property
    def raw_texture(self) -> rl.Texture:
        """Return the raylib color attachment, initializing its handle if needed."""
        return self.texture.raw_texture

    @property
    def width(self) -> int:
        """Render target width in pixels."""
        return self.texture.width

    @property
    def height(self) -> int:
        """Render target height in pixels."""
        return self.texture.height


class StreamingTexture:
    """Own a raylib texture and two pixel-unpack buffers.

    Buffer names, upload state, and native texture IDs are internal details.
    Consumers draw the borrowed ``texture`` handle and submit pixel buffers.
    """

    __slots__ = (
        "_channels",
        "_height",
        "_primed",
        "_texture",
        "_width",
        "alive",
        "buffer_size",
        "current_pbo",
        "pbo_ids",
    )

    def __init__(
        self,
        texture: Texture2D,
        width: int,
        height: int,
        channels: int,
        pbo_ids: list[int],
    ) -> None:
        """Wrap a texture and the pixel-unpack buffers that own its updates.

        Args:
            texture: Borrowed GPU texture receiving the streamed pixels.
            width: Width in pixels.
            height: Height in pixels.
            channels: Channels per pixel, either three or four.
            pbo_ids: Native names of the two pixel-unpack buffers.
        """
        self._texture = texture
        self._width = width
        self._height = height
        self._channels = channels
        self.pbo_ids = pbo_ids
        self.current_pbo = 0
        self.buffer_size = width * height * channels
        self.alive = True
        self._primed = False

    @property
    def texture(self) -> Texture2D:
        """Return the borrowed texture while the streaming resource is alive."""
        if not self.alive:
            raise ValueError("streaming texture handle has been released")
        return self._texture

    @property
    def width(self) -> int:
        """Return the width in pixels."""
        return self._width

    @property
    def height(self) -> int:
        """Return the height in pixels."""
        return self._height

    @property
    def channels(self) -> int:
        """Return the number of channels per pixel."""
        return self._channels

    @property
    def texture_id(self) -> int:
        """Return the native GPU texture ID."""
        return self.texture.raw_texture.id

    def update(self, pixels: PixelBuffer) -> bool:
        """Upload a frame, showing the first frame without uninitialized pixels.

        Args:
            pixels: Exactly ``width * height * channels`` bytes of pixel data.

        Returns:
            Whether the upload succeeded. Later frames have one-frame latency.
        """
        from plyunit.rendering.streaming_texture import update_streaming_texture

        return update_streaming_texture(self, pixels)

    def destroy(self) -> None:
        """Release the buffers and texture before their graphics context closes."""
        from plyunit.rendering.streaming_texture import destroy_streaming_texture

        destroy_streaming_texture(self)


@dataclass(slots=True, eq=False)
class Font:
    """Font resource with a borrowed atlas owned by its text service.

    Attributes:
        raw_font: Native raylib font object, or ``None`` after release.

    The atlas must not be unloaded separately. Releasing this handle does not
    mutate the native struct, which may belong to raylib's built-in font.
    """

    raw_font: rl.Font | None = field()
    _texture: Texture2D = field(repr=False)
    _valid: bool = field(default=True, repr=False)
    asset_id: str = field(default="", kw_only=True)
    uid: str | None = field(default=None, kw_only=True)
    generation: int = field(default=0, kw_only=True)

    @property
    def is_valid(self) -> bool:
        """Return True while the font handle remains live."""
        return self._valid and self.raw_font is not None

    @classmethod
    def from_raw(
        cls,
        raw_font: rl.Font,
        *,
        texture_id: TextureID = "",
        asset_id: str = "",
        uid: str | None = None,
        generation: int = 0,
    ) -> Font:
        """Wrap a loaded font and give its atlas a logical texture identity.

        Args:
            raw_font: Native font resource to wrap, not transfer or copy.
            texture_id: Logical atlas identity assigned by the text service.
            asset_id: Canonical logical asset ID within the ``font`` domain.
            uid: Optional immutable UID from ``.meta.json``.
            generation: Registry generation assigned when loaded.

        Returns:
            A font handle with a stable borrowed atlas handle.
        """
        return cls(
            raw_font,
            replace(
                Texture2D.from_raw(
                    raw_font.texture,
                    texture_id=texture_id,
                    uid=uid,
                    generation=generation,
                ),
                _owns_texture=False,
            ),
            asset_id=asset_id,
            uid=uid,
            generation=generation,
        )

    def _resource(self) -> rl.Font:
        """Return a live raylib font for internal service use."""
        if not self._valid or self.raw_font is None:
            raise ValueError("font handle has been released")
        return self.raw_font

    @property
    def base_size(self) -> int:
        """Return the atlas generation size, rejecting released handles."""
        return self._resource().baseSize

    @property
    def glyph_count(self) -> int:
        """Return the glyph count, rejecting released handles."""
        return self._resource().glyphCount

    @property
    def texture(self) -> Texture2D:
        """Return the stable borrowed atlas, rejecting released handles."""
        if not self._valid or self.raw_font is None:
            raise ValueError("font handle has been released")
        return self._texture


type TextureTarget = Texture2D | RenderTexture
"""Anything that owns a texture whose sampling state can be changed."""
