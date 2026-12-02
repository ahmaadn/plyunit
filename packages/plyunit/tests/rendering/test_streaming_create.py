"""Creation and destruction tests for ``plyunit.rendering.streaming_texture``."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import plyunit.rendering.streaming_texture as stream_mod
from plyunit.rendering.streaming_texture import (
    create_streaming_texture,
    destroy_streaming_texture,
    reset_streaming,
)
from plyunit.utils import ffi


@pytest.fixture(autouse=True)
def streaming_gl_state(monkeypatch: pytest.MonkeyPatch):
    """Isolate FFI buffers, scalar queries, and initialization state."""
    monkeypatch.setattr(stream_mod, "_initialized", True)
    monkeypatch.setattr(ffi, "get_gl_integer", lambda parameter: 0)
    monkeypatch.setattr(
        ffi,
        "new_uint_buffer",
        lambda size, values=None: list(values) if values is not None else [0] * size,
    )
    monkeypatch.setattr(ffi, "ptr", lambda value: value)
    yield
    reset_streaming()


def _patch_raylib_upload(
    monkeypatch: pytest.MonkeyPatch,
    *,
    texture_id: int = 42,
    width: int = 8,
    height: int = 4,
    calls: list[tuple] | None = None,
) -> SimpleNamespace:
    image = SimpleNamespace(format=0)
    texture = SimpleNamespace(id=texture_id, width=width, height=height, format=7)

    monkeypatch.setattr(
        stream_mod.rl,
        "rlDrawRenderBatchActive",
        lambda: calls.append(("flush",)) if calls is not None else None,
        raising=False,
    )
    monkeypatch.setattr(
        stream_mod.rl, "GenImageColor", lambda w, h, c: image, raising=False
    )
    monkeypatch.setattr(
        stream_mod.rl,
        "ImageFormat",
        lambda img, fmt: calls.append(("format", fmt)) if calls is not None else None,
        raising=False,
    )
    monkeypatch.setattr(
        stream_mod.rl, "LoadTextureFromImage", lambda img: texture, raising=False
    )
    monkeypatch.setattr(
        stream_mod.rl,
        "UnloadImage",
        lambda img: calls.append(("unload_image",)) if calls is not None else None,
        raising=False,
    )
    monkeypatch.setattr(
        stream_mod.rl,
        "UnloadTexture",
        lambda tex: calls.append(("unload", tex.id)) if calls is not None else None,
        raising=False,
    )
    monkeypatch.setattr(
        stream_mod.rl, "PIXELFORMAT_UNCOMPRESSED_R8G8B8A8", 7, raising=False
    )
    monkeypatch.setattr(
        stream_mod.rl, "PIXELFORMAT_UNCOMPRESSED_R8G8B8", 4, raising=False
    )
    monkeypatch.setattr(stream_mod.rl, "BLANK", (0, 0, 0, 0), raising=False)
    return texture


def test_create_streaming_texture_happy_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created_pbo: list[int] = []
    binds: list[tuple] = []

    def gl_gen_buffers(n: int, out: list[int]) -> None:
        out[0] = 10
        out[1] = 11
        created_pbo.extend([10, 11])

    def gl_bind_buffer(target: int, bid: int) -> None:
        binds.append((target, bid))

    def gl_buffer_data(target: int, size: int, data: object, usage: int) -> None:
        binds.append(("data", size, usage))

    def gl_delete(n: int, ids: list[int]) -> None:
        binds.append(("delete", n, list(ids)))

    funcs = {
        "glGenBuffers": gl_gen_buffers,
        "glBindBuffer": gl_bind_buffer,
        "glBufferData": gl_buffer_data,
        "glDeleteBuffers": gl_delete,
    }
    monkeypatch.setattr(ffi, "get_gl_func", lambda name, sig: funcs[name])
    _patch_raylib_upload(monkeypatch, texture_id=42, width=8, height=4, calls=binds)

    st = create_streaming_texture(8, 4, channels=4)
    assert st is not None
    assert st.texture_id == 42
    assert st.width == 8
    assert st.height == 4
    assert st.channels == 4
    assert st.buffer_size == 8 * 4 * 4
    assert st.pbo_ids == [10, 11]
    assert created_pbo == [10, 11]
    assert ("flush",) in binds
    assert ("format", 7) in binds
    assert ("unload_image",) in binds

    destroy_streaming_texture(st)
    assert st.alive is False
    assert ("delete", 2, [10, 11]) in binds
    assert ("unload", 42) in binds


def test_create_streaming_rgb_channels(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple] = []

    def fake_get(name: str, signature: str):
        if name == "glGenBuffers":
            return lambda n, out: out.__setitem__(slice(None), [1, 2])
        return lambda *a: None

    monkeypatch.setattr(ffi, "get_gl_func", fake_get)
    _patch_raylib_upload(monkeypatch, texture_id=9, width=2, height=2, calls=calls)

    st = create_streaming_texture(2, 2, channels=3)
    assert st is not None
    assert st.channels == 3
    assert st.buffer_size == 12
    assert ("format", 4) in calls


def test_create_streaming_returns_none_when_blank_texture_invalid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple] = []
    gen_buffers = MagicMock()
    monkeypatch.setattr(ffi, "get_gl_func", lambda name, sig: gen_buffers)
    _patch_raylib_upload(monkeypatch, texture_id=0, width=4, height=4, calls=calls)

    assert create_streaming_texture(4, 4, channels=4) is None
    assert ("unload_image",) in calls
    gen_buffers.assert_not_called()
