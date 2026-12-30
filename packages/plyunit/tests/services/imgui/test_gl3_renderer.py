"""Headless unit tests for native GL3Renderer and plyunit._native.imgui."""

from __future__ import annotations

import ctypes
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from plyunit.native import has_imgui, load_imgui
from plyunit.services.imgui import _gl3_renderer as gl3


def test_real_imgui_texture_pointer_without_numpy_rust(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify Rust #[repr(C)] ABI validator works for RGBA32 and Alpha8 without NumPy."""
    if not has_imgui():
        pytest.skip("plyunit._native not built with --imgui")
    imgui = pytest.importorskip("imgui_bundle").imgui
    monkeypatch.setitem(__import__("sys").modules, "numpy", None)
    native_imgui = load_imgui()

    ctx = imgui.create_context()
    try:
        for fmt, expected_bpp in (
            (imgui.ImTextureFormat.rgba32, 4),
            (imgui.ImTextureFormat.alpha8, 1),
        ):
            tex = imgui.ImTextureData()
            tex.create(fmt, 16, 8)
            vec = imgui.ImVector_ImTextureData_ptr()
            vec.push_back(tex)
            try:
                assert tex.bytes_per_pixel == expected_bpp
                ptr = native_imgui.validate_texture_pixels_ptr(
                    vec.data_address(),
                    0,
                    tex.unique_id,
                    int(tex.status),
                    tex.tex_id,
                    int(tex.format),
                    tex.width,
                    tex.height,
                    tex.bytes_per_pixel,
                    tex.pixels,
                )
                assert ptr != 0
                assert ctypes.c_uint8.from_address(ptr).value == tex.pixels
            finally:
                tex.destroy_pixels()
    finally:
        imgui.destroy_context(ctx)


def test_texture_pointer_abi_mismatch_fails_fast_rust() -> None:
    if not has_imgui():
        pytest.skip("plyunit._native not built with --imgui")
    imgui = pytest.importorskip("imgui_bundle").imgui
    native_imgui = load_imgui()

    ctx = imgui.create_context()
    try:
        tex = imgui.ImTextureData()
        tex.create(imgui.ImTextureFormat.rgba32, 8, 4)
        vec = imgui.ImVector_ImTextureData_ptr()
        vec.push_back(tex)
        try:
            with pytest.raises(RuntimeError, match="ABI mismatch"):
                native_imgui.validate_texture_pixels_ptr(
                    vec.data_address(),
                    0,
                    tex.unique_id,
                    int(tex.status),
                    tex.tex_id,
                    int(tex.format),
                    tex.width + 1,  # simulated drift
                    tex.height,
                    tex.bytes_per_pixel,
                    tex.pixels,
                )
        finally:
            tex.destroy_pixels()
    finally:
        imgui.destroy_context(ctx)


def test_gl3_renderer_delegates_to_native_module(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_io = SimpleNamespace(
        backend_flags=0,
        delta_time=0.0,
        display_size=(1280.0, 720.0),
        display_framebuffer_scale=(1.5, 1.5),
    )
    fake_platform_io = SimpleNamespace(
        textures=["tex0"],
        renderer_texture_max_width=0,
        renderer_texture_max_height=0,
    )
    fake_native_instance = MagicMock()
    fake_native_instance.max_texture_size = 8192
    captured_init: list[tuple[object, ...]] = []

    def _fake_cls(*args: object) -> MagicMock:
        captured_init.append(args)
        return fake_native_instance

    fake_native_mod = SimpleNamespace(NativeImGuiGL3=_fake_cls)

    monkeypatch.setattr(gl3, "load_imgui", lambda: fake_native_mod)
    monkeypatch.setattr(gl3.ffi, "proc_address", lambda name: 0x1000)
    monkeypatch.setattr(
        gl3,
        "imgui",
        SimpleNamespace(
            BackendFlags_=SimpleNamespace(renderer_has_textures=16),
            VERTEX_SIZE=20,
            VERTEX_BUFFER_POS_OFFSET=0,
            VERTEX_BUFFER_UV_OFFSET=8,
            VERTEX_BUFFER_COL_OFFSET=16,
            INDEX_SIZE=4,
            get_current_context=lambda: object(),
            get_io=lambda: fake_io,
            get_platform_io=lambda: fake_platform_io,
        ),
    )

    renderer = gl3.GL3Renderer()
    assert len(captured_init) == 1
    dispatch, vtx_size, pos_off, uv_off, col_off, idx_size = captured_init[0]
    assert isinstance(dispatch, dict)
    assert len(dispatch) == len(gl3._REQUIRED_GL_FUNCS)
    assert (vtx_size, pos_off, uv_off, col_off, idx_size) == (20, 0, 8, 16, 4)
    assert fake_io.backend_flags == 16
    assert fake_platform_io.renderer_texture_max_width == 8192
    assert fake_platform_io.renderer_texture_max_height == 8192

    fake_draw_data = object()
    renderer.render(fake_draw_data)  # type: ignore[arg-type]
    fake_native_instance.render.assert_called_once_with(
        fake_draw_data,
        fake_platform_io.textures,
        1280.0,
        720.0,
        1.5,
        1.5,
    )

    renderer._update_textures()
    fake_native_instance.update_textures.assert_called_once_with(
        fake_platform_io.textures
    )

    renderer.shutdown()
    fake_native_instance.shutdown.assert_called_once_with(fake_platform_io.textures)
    assert fake_io.backend_flags == 0


def test_gl3_renderer_requires_active_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        gl3, "imgui", SimpleNamespace(get_current_context=lambda: None)
    )
    with pytest.raises(RuntimeError, match="No valid ImGui context"):
        gl3.GL3Renderer()
