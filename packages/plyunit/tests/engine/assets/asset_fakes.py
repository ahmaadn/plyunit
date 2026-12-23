"""Stateful image and GPU test doubles for the dedicated raylib asset API."""

from __future__ import annotations

from copy import copy
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

from plyunit.handler import Image, Texture2D


@dataclass(eq=False)
class RawImage:
    width: int
    height: int
    name: str = "image"
    format: int = 7
    data: bytes = b"pixels"
    valid: bool = True
    unloaded: bool = False


@dataclass(eq=False)
class RawTexture:
    id: int
    width: int
    height: int
    name: str
    format: int = 7
    mipmaps: int = 1
    valid: bool = True
    unloaded: bool = False


class FakeImages:
    """Record image processing while enforcing live CPU-image ownership."""

    def __init__(self) -> None:
        self.loaded: list[Path] = []
        self.created: list[RawImage] = []
        self.unloaded: list[RawImage] = []
        self.drawn: list[tuple[str, tuple[int, int]]] = []
        self.filters: list[dict] = []
        self.alpha: list[dict] = []
        self.memory: list[tuple[bytes, str]] = []
        self.dimensions = (100, 100)
        self.decode_valid = True
        self.readback_valid = True
        self.crop_error = False
        self.blit_error = False

    def _image(self, width: int, height: int, name: str) -> Image:
        raw: Any = RawImage(width, height, name)
        self.created.append(raw)
        return Image(raw)

    def load_image(self, path: str | Path) -> Image:
        self.loaded.append(Path(path))
        image = self._image(*self.dimensions, Path(path).name)
        raw: Any = image.raw_image
        raw.valid = self.decode_valid
        return image

    def load_image_from_memory(self, data: bytes, file_type: str) -> Image:
        self.memory.append((data, file_type))
        image = self._image(*self.dimensions, "memory")
        raw: Any = image.raw_image
        raw.valid = self.decode_valid
        return image

    def load_image_from_texture(self, texture: Texture2D) -> Image:
        tex_raw: Any = texture.raw_texture
        assert not tex_raw.unloaded
        image = self._image(texture.width, texture.height, tex_raw.name)
        raw: Any = image.raw_image
        raw.valid = self.readback_valid
        return image

    def gen_image_color(self, width: int, height: int, color=(0, 0, 0, 0)) -> Image:
        return self._image(width, height, f"canvas:{width}x{height}")

    def copy_image(self, image: Image) -> Image:
        raw: Any = copy(image.raw_image)
        raw.unloaded = False
        self.created.append(raw)
        return Image(raw)

    def unload_image(self, image: Image | None) -> None:
        if image is not None:
            raw: Any = image.raw_image
            assert not raw.unloaded, "CPU image unloaded twice"
            raw.unloaded = True
            self.unloaded.append(raw)

    def is_image_valid(self, image: Image) -> bool:
        raw: Any = image.raw_image
        return raw.valid and not raw.unloaded

    def get_color(self, image: Image, x: int, y: int):
        return (255, 255, 255, 255)

    def get_alpha_border(self, image: Image, threshold: float):
        return (0.0, 0.0, float(image.width), float(image.height))

    def blit(self, dst: Image, src: Image, pos: tuple[int, int]) -> None:
        assert self.is_image_valid(dst) and self.is_image_valid(src)
        if self.blit_error:
            raise RuntimeError("blit failed")
        src_raw: Any = src.raw_image
        self.drawn.append((src_raw.name, pos))

    def transform(self, image: Image, *, crop_rect=None, **kwargs) -> None:
        if self.crop_error:
            raise RuntimeError("crop failed")
        if crop_rect is not None:
            image.raw_image.width = int(crop_rect[2])
            image.raw_image.height = int(crop_rect[3])

    def apply_filters(self, image: Image, **kwargs) -> None:
        self.filters.append(kwargs)

    def apply_alpha(self, image: Image, **kwargs) -> None:
        self.alpha.append(kwargs)

    def _raw_from_texture(self, raw_texture: RawTexture) -> RawImage:
        assert not raw_texture.unloaded
        image = self._image(raw_texture.width, raw_texture.height, raw_texture.name)
        raw: Any = image.raw_image
        raw.valid = self.readback_valid
        return raw

    def native_module(self) -> MagicMock:
        native = MagicMock()
        native.ffi.addressof.side_effect = lambda x: x
        native.WHITE = (255, 255, 255, 255)
        native.LoadImage.side_effect = lambda path: self.load_image(
            path.decode("utf-8") if isinstance(path, bytes) else path
        ).raw_image
        native.LoadImageFromMemory.side_effect = lambda file_type, data, _size: (
            self.load_image_from_memory(
                data,
                file_type.decode("utf-8")
                if isinstance(file_type, bytes)
                else file_type,
            ).raw_image
        )
        native.LoadImageFromTexture.side_effect = (
            lambda raw_texture: self._raw_from_texture(raw_texture)
        )
        native.GenImageColor.side_effect = (
            lambda width, height, color=(0, 0, 0, 0): self.gen_image_color(
                width, height, color
            ).raw_image
        )
        native.ImageCopy.side_effect = (
            lambda raw_image: self.copy_image(Image(raw_image)).raw_image
        )
        native.UnloadImage.side_effect = (
            lambda raw_image: self.unload_image(Image(raw_image))
        )
        native.IsImageValid.side_effect = (
            lambda raw_image: self.is_image_valid(Image(raw_image))
        )
        native.GetImageColor.side_effect = (
            lambda raw_image, x, y: SimpleNamespace(r=255, g=255, b=255, a=255)
        )
        native.GetImageAlphaBorder.side_effect = (
            lambda raw_image, threshold: SimpleNamespace(
                x=0.0,
                y=0.0,
                width=float(raw_image.width),
                height=float(raw_image.height),
            )
        )
        native.ImageDrawImageRec.side_effect = (
            lambda dst_raw, src_raw, _src_rect, pos, _tint: self.blit(
                Image(dst_raw), Image(src_raw), pos
            )
        )
        native.ImageCrop.side_effect = (
            lambda raw_image, crop_rect: self.transform(
                Image(raw_image), crop_rect=crop_rect
            )
        )
        native.ImageColorReplace.side_effect = (
            lambda raw_image, old, new: self.apply_filters(
                Image(raw_image), replace_color=(old, new)
            )
        )
        native.ImageAlphaPremultiply.side_effect = (
            lambda raw_image: self.apply_alpha(
                Image(raw_image), premultiply=True
            )
        )
        return native


@dataclass
class FakeGPU:
    """Track allocations and reject double unload or use-after-unload calls."""

    textures: list[RawTexture] = field(default_factory=list)
    unloaded: list[RawTexture] = field(default_factory=list)
    calls: list[tuple] = field(default_factory=list)
    upload_valid: bool = True
    fail_upload_at: int | None = None
    upload_count: int = 0
    filter_error: bool = False

    def texture(self, name: str, width: int, height: int) -> Texture2D:
        raw: Any = RawTexture(len(self.textures) + 1, width, height, name)
        self.textures.append(raw)
        return Texture2D.from_raw(raw)

    def upload(self, image: RawImage) -> RawTexture:
        assert not image.unloaded
        self.upload_count += 1
        if self.fail_upload_at == self.upload_count:
            raise RuntimeError("upload failed")
        raw: Any = self.texture(
            f"page:{image.width}x{image.height}", image.width, image.height
        ).raw_texture
        raw.valid = self.upload_valid
        self.calls.append(("upload", raw))
        return raw

    def unload(self, raw: RawTexture) -> None:
        assert not raw.unloaded, "GPU texture unloaded twice"
        raw.unloaded = True
        self.unloaded.append(raw)
        self.calls.append(("unload", raw))

    def is_valid(self, raw: RawTexture) -> bool:
        return raw.valid and not raw.unloaded

    def set_filter(self, raw: RawTexture, mode: int) -> None:
        assert not raw.unloaded
        if self.filter_error:
            raise RuntimeError("filter failed")
        self.calls.append(("filter", raw, mode))

    def set_wrap(self, raw: RawTexture, mode: int) -> None:
        assert not raw.unloaded
        self.calls.append(("wrap", raw, mode))

    def mipmaps(self, raw: RawTexture) -> None:
        assert not raw.unloaded
        raw.mipmaps += 1
        self.calls.append(("mipmaps", raw))

    def update(self, raw: RawTexture, rect, data) -> None:
        assert not raw.unloaded
        self.calls.append(("update", raw, rect, data))

    def native_module(self) -> MagicMock:
        native = MagicMock()
        native.ffi.addressof.side_effect = lambda x: x
        native.LoadTextureFromImage.side_effect = self.upload
        native.UnloadTexture.side_effect = self.unload
        native.IsTextureValid.side_effect = self.is_valid
        native.SetTextureFilter.side_effect = self.set_filter
        native.SetTextureWrap.side_effect = self.set_wrap
        native.GenTextureMipmaps.side_effect = self.mipmaps
        native.UpdateTextureRec.side_effect = self.update
        return native
