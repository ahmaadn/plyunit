"""Unit tests for ``plyunit.rendering.streaming_texture`` and Canvas wrappers."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import MagicMock

import pytest

import plyunit.rendering.streaming_texture as stream_mod
from plyunit.handler import StreamingTexture, Texture2D
from plyunit.rendering.streaming_texture import (
    create_streaming_texture,
    destroy_streaming_texture,
    init_streaming,
    is_streaming_available,
    reset_streaming,
    update_streaming_texture,
)
from plyunit.utils import ffi


@pytest.fixture(autouse=True)
def streaming_gl_state(monkeypatch: pytest.MonkeyPatch):
    """Isolate availability and native scalar queries from other GL tests."""
    reset_streaming()
    monkeypatch.setattr(
        ffi,
        "get_gl_integer",
        lambda parameter: 4 if parameter == stream_mod.GL_UNPACK_ALIGNMENT else 0,
    )
    yield
    reset_streaming()


def test_create_streaming_rejects_bad_channels() -> None:
    with pytest.raises(ValueError, match="channels"):
        create_streaming_texture(16, 16, channels=2)


@pytest.mark.parametrize(("width", "height"), [(0, 16), (-1, 16), (16, 0), (16, -2)])
def test_create_streaming_rejects_bad_size(width: int, height: int) -> None:
    with pytest.raises(ValueError, match="width"):
        create_streaming_texture(width, height, channels=4)


def test_create_streaming_returns_none_when_init_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        ffi,
        "proc_address",
        lambda name: (_ for _ in ()).throw(RuntimeError("no GL context")),
    )
    assert create_streaming_texture(4, 4, channels=4) is None
    assert is_streaming_available() is False


def _fake_tex(tex_id: int, width: int, height: int) -> Texture2D:
    raw: Any = SimpleNamespace(id=tex_id, width=width, height=height, format=7)
    return Texture2D.from_raw(raw)


def test_update_rejects_uninitialized_or_dead() -> None:
    tex = _fake_tex(1, 2, 2)
    st = StreamingTexture(texture=tex, width=2, height=2, channels=4, pbo_ids=[10, 11])
    assert update_streaming_texture(st, b"\x00" * 16) is False

    stream_mod._initialized = True
    st.alive = False
    assert update_streaming_texture(st, b"\x00" * 16) is False


def test_update_size_mismatch(monkeypatch: pytest.MonkeyPatch) -> None:
    stream_mod._initialized = True
    flush = MagicMock()
    monkeypatch.setattr(
        stream_mod, "rl", SimpleNamespace(rlDrawRenderBatchActive=flush)
    )

    tex = _fake_tex(1, 2, 2)
    st = StreamingTexture(texture=tex, width=2, height=2, channels=4, pbo_ids=[10, 11])
    assert st.buffer_size == 16
    assert update_streaming_texture(st, b"\x00" * 8) is False
    assert update_streaming_texture(st, memoryview(b"\x00" * 20)) is False
    flush.assert_not_called()


def test_update_map_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    stream_mod._initialized = True

    def fake_get(name: str, signature: str):
        if name == "glMapBuffer":
            return lambda *a: ffi.NULL_POINTER
        return lambda *a: None

    monkeypatch.setattr(ffi, "get_gl_func", fake_get)
    monkeypatch.setattr(
        stream_mod, "rl", SimpleNamespace(rlDrawRenderBatchActive=lambda: None)
    )

    tex = _fake_tex(7, 2, 2)
    st = StreamingTexture(texture=tex, width=2, height=2, channels=4, pbo_ids=[10, 11])
    assert update_streaming_texture(st, b"\x00" * 16) is False


@pytest.mark.parametrize(
    "payload",
    [
        b"\x01" * 16,
        bytearray(b"\x02" * 16),
        memoryview(b"\x03" * 16),
    ],
)
def test_update_success_swaps_pbo(
    monkeypatch: pytest.MonkeyPatch, payload: bytes | bytearray | memoryview
) -> None:
    mapped = object()
    moves: list[tuple[object, object, int]] = []
    flushes: list[str] = []

    stream_mod._initialized = True

    def fake_get(name: str, signature: str):
        if name == "glMapBuffer":
            return lambda *a: mapped
        if name == "glUnmapBuffer":
            return lambda *a: 1
        return lambda *a: None

    monkeypatch.setattr(ffi, "get_gl_func", fake_get)
    monkeypatch.setattr(
        stream_mod,
        "rl",
        SimpleNamespace(rlDrawRenderBatchActive=lambda: flushes.append("flush")),
    )
    monkeypatch.setattr(
        ffi,
        "rl",
        SimpleNamespace(
            ffi=SimpleNamespace(
                NULL=None,
                memmove=lambda ptr, data, size: moves.append((ptr, data, size)),
            )
        ),
    )

    tex = _fake_tex(3, 2, 2)
    st = StreamingTexture(texture=tex, width=2, height=2, channels=4, pbo_ids=[100, 101])
    assert st.update(payload) is True
    assert st.current_pbo == 1
    assert flushes == ["flush"]
    assert moves == [(mapped, payload, 16)]


def test_destroy_marks_dead_and_handles_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    deleted: list[int] = []
    unloaded: list[object] = []

    destroy_streaming_texture(None)
    stream_mod._initialized = True

    def fake_get(name: str, signature: str):
        if name == "glDeleteBuffers":
            return lambda n, ids: deleted.append(n)
        return lambda *a: None

    monkeypatch.setattr(ffi, "get_gl_func", fake_get)
    monkeypatch.setattr(
        ffi,
        "new_uint_buffer",
        lambda size, values=None: list(values) if values is not None else [0] * size,
    )
    monkeypatch.setattr(
        stream_mod,
        "rl",
        SimpleNamespace(
            rlDrawRenderBatchActive=lambda: None,
            UnloadTexture=lambda t: unloaded.append(t),
        ),
    )

    tex = _fake_tex(5, 4, 4)
    st = StreamingTexture(texture=tex, width=4, height=4, channels=4, pbo_ids=[1, 2])
    destroy_streaming_texture(st)
    assert st.alive is False
    assert deleted == [2]
    assert unloaded == [tex.raw_texture]
    destroy_streaming_texture(st)
    assert deleted == [2]


def test_init_streaming_idempotent_and_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_addr = object()
    monkeypatch.setattr(
        ffi,
        "rl",
        SimpleNamespace(
            rlGetProcAddress=lambda name: fake_addr,
            ffi=SimpleNamespace(
                NULL=None,
                cast=lambda signature, addr: (
                    1234 if signature == "uintptr_t" else lambda *a, **k: None
                ),
            ),
        ),
    )
    assert init_streaming() is True
    assert is_streaming_available() is True
    assert init_streaming() is True

    reset_streaming()
    assert is_streaming_available() is False
    monkeypatch.setattr(
        ffi,
        "rl",
        SimpleNamespace(
            rlGetProcAddress=lambda name: None,
            glfwGetProcAddress=lambda name: None,
            ffi=SimpleNamespace(NULL=None),
        ),
    )
    assert init_streaming() is False
    assert is_streaming_available() is False


def test_canvas_streaming_wrappers(monkeypatch: pytest.MonkeyPatch) -> None:
    from plyunit.rendering import canvas as Canvas

    calls: list[str] = []
    monkeypatch.setattr(
        Canvas, "init_streaming", lambda: calls.append("init") or True
    )
    monkeypatch.setattr(
        Canvas,
        "create_streaming_texture",
        lambda w, h, channels=4: calls.append(f"create:{w}x{h}:{channels}") or "tex",
    )
    monkeypatch.setattr(
        Canvas,
        "destroy_streaming_texture",
        lambda s: calls.append(f"destroy:{s}"),
    )

    assert Canvas.init_streaming() is True
    assert Canvas.create_streaming_texture(8, 4, channels=4) == "tex"
    Canvas.destroy_streaming_texture(cast(StreamingTexture, "tex"))
    assert calls == ["init", "create:8x4:4", "destroy:tex"]
