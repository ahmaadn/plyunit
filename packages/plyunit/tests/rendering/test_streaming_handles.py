"""Streaming texture handle tests at the concrete raylib boundary."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from plyunit.handler import StreamingTexture, Texture2D
from plyunit.rendering import streaming_texture as module


def test_streaming_texture_wraps_concrete_handle_and_native_id() -> None:
    """Streaming distinguishes numeric GPU names from string asset identities."""
    raw = SimpleNamespace(id=73, width=2, height=2, format=7)
    texture = Texture2D.from_raw(raw, texture_id="pixels")
    stream = StreamingTexture(texture, 2, 2, 4, [1, 2])
    assert isinstance(stream, StreamingTexture)
    assert isinstance(stream.texture, Texture2D)
    assert stream.texture is texture
    assert stream.texture.texture_id == "pixels"
    assert stream.texture_id == 73


def test_blank_texture_converts_pixel_data_not_just_format_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RGB streaming needs converted pixel bytes before upload, not relabeled RGBA."""
    image = SimpleNamespace(format=7)
    raw = SimpleNamespace(id=73, width=2, height=2, format=6)
    fake = SimpleNamespace(
        BLANK=(0, 0, 0, 0),
        PIXELFORMAT_UNCOMPRESSED_R8G8B8=6,
        PIXELFORMAT_UNCOMPRESSED_R8G8B8A8=7,
        GenImageColor=MagicMock(return_value=image),
        ImageFormat=MagicMock(),
        LoadTextureFromImage=MagicMock(return_value=raw),
        UnloadImage=MagicMock(),
        ffi=SimpleNamespace(addressof=lambda x: x),
    )
    monkeypatch.setattr(module, "rl", fake)
    texture = module._load_blank_texture(2, 2, 3)
    fake.ImageFormat.assert_called_once_with(image, 6)
    fake.LoadTextureFromImage.assert_called_once_with(image)
    fake.UnloadImage.assert_called_once_with(image)
    assert isinstance(texture, Texture2D)
    assert texture.raw_texture is raw


def test_blank_texture_always_releases_cpu_image(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A native upload error still frees its temporary image."""
    image = SimpleNamespace(format=7)
    fake = SimpleNamespace(
        BLANK=(0, 0, 0, 0),
        PIXELFORMAT_UNCOMPRESSED_R8G8B8A8=7,
        GenImageColor=MagicMock(return_value=image),
        ImageFormat=MagicMock(),
        LoadTextureFromImage=MagicMock(side_effect=RuntimeError("upload failed")),
        UnloadImage=MagicMock(),
        ffi=SimpleNamespace(addressof=lambda x: x),
    )
    monkeypatch.setattr(module, "rl", fake)
    with pytest.raises(RuntimeError, match="upload failed"):
        module._load_blank_texture(2, 2, 4)
    fake.UnloadImage.assert_called_once_with(image)
