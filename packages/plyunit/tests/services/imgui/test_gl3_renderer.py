"""Headless unit tests for GL3Renderer (zero PyOpenGL, zero NumPy)."""

from __future__ import annotations

import ctypes
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from plyunit.services.imgui import _gl3_renderer as gl3


class _FakeFFIBuffer:
    """Minimal cffi-like buffer supporting indexing and string()."""

    def __init__(self, data: object) -> None:
        self.data = data

    def __getitem__(self, idx: int) -> object:
        assert isinstance(self.data, list)
        return self.data[idx]

    def __setitem__(self, idx: int, value: object) -> None:
        assert isinstance(self.data, list)
        self.data[idx] = value


class _FakeCffi:
    NULL = None

    @staticmethod
    def cast(_sig: str, addr: int) -> tuple[str, int]:
        return ("ptr", addr)

    @staticmethod
    def new(ctype: str, init: object = None) -> _FakeFFIBuffer:
        if ctype.startswith("char[") and isinstance(init, bytes):
            return _FakeFFIBuffer(init)
        if ctype.startswith("char["):
            return _FakeFFIBuffer(b"")
        if ctype == "const char*[]":
            return _FakeFFIBuffer(list(init) if isinstance(init, list) else [])
        size = int(ctype.split("[", 1)[1].rstrip("]"))
        if isinstance(init, list):
            return _FakeFFIBuffer(list(init))
        return _FakeFFIBuffer([0.0 if "float" in ctype else 0] * size)

    @staticmethod
    def string(buf: _FakeFFIBuffer) -> bytes:
        return buf.data if isinstance(buf.data, bytes) else b""


class _FakeGL:
    """Records GL calls and serves configurable status/integer responses."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[object, ...]]] = []
        self.compile_ok = True
        self.link_ok = True
        self.uniform_locs = {"Texture": 1, "ProjMtx": 2}
        self.attrib_locs = {"Position": 0, "UV": 1, "Color": 2}
        self.next_id = 10
        self.integers: dict[int, tuple[int, ...]] = {
            gl3.GL_MAX_TEXTURE_SIZE: (4096,),
            gl3.GL_POLYGON_MODE: (gl3.GL_FILL, gl3.GL_FILL),
            gl3.GL_VIEWPORT: (0, 0, 800, 600),
            gl3.GL_SCISSOR_BOX: (0, 0, 800, 600),
            gl3.GL_ACTIVE_TEXTURE: (gl3.GL_TEXTURE0,),
        }
        self.enabled: dict[int, bool] = {
            gl3.GL_BLEND: False,
            gl3.GL_CULL_FACE: True,
            gl3.GL_DEPTH_TEST: True,
            gl3.GL_SCISSOR_TEST: False,
        }
        self.info_log = b"syntax error"

    def _alloc(self) -> int:
        val = self.next_id
        self.next_id += 1
        return val

    def make_getter(self) -> object:
        def get_gl_func(name: str, _sig: str) -> object:
            def fn(*args: object) -> object:
                self.calls.append((name, args))
                if name in ("glCreateShader", "glCreateProgram"):
                    return self._alloc()
                if name == "glGetShaderiv":
                    handle, pname, out = args
                    assert isinstance(out, _FakeFFIBuffer)
                    if pname == gl3.GL_COMPILE_STATUS:
                        out[0] = gl3.GL_TRUE if self.compile_ok else gl3.GL_FALSE
                    elif pname == gl3.GL_INFO_LOG_LENGTH:
                        out[0] = len(self.info_log) + 1
                    return None
                if name == "glGetProgramiv":
                    handle, pname, out = args
                    assert isinstance(out, _FakeFFIBuffer)
                    if pname == gl3.GL_LINK_STATUS:
                        out[0] = gl3.GL_TRUE if self.link_ok else gl3.GL_FALSE
                    elif pname == gl3.GL_INFO_LOG_LENGTH:
                        out[0] = len(self.info_log) + 1
                    return None
                if name in ("glGetShaderInfoLog", "glGetProgramInfoLog"):
                    buf = args[3]
                    assert isinstance(buf, _FakeFFIBuffer)
                    buf.data = self.info_log
                    return None
                if name == "glGetUniformLocation":
                    key = args[1].decode("ascii") if isinstance(args[1], bytes) else str(args[1])
                    return self.uniform_locs.get(key, -1)
                if name == "glGetAttribLocation":
                    key = args[1].decode("ascii") if isinstance(args[1], bytes) else str(args[1])
                    return self.attrib_locs.get(key, -1)
                if name in ("glGenBuffers", "glGenVertexArrays", "glGenTextures"):
                    out = args[1]
                    assert isinstance(out, _FakeFFIBuffer)
                    out[0] = self._alloc()
                    return None
                if name == "glGetIntegerv":
                    pname, out = args
                    assert isinstance(pname, int)
                    assert isinstance(out, _FakeFFIBuffer)
                    vals = self.integers.get(pname, (0,))
                    for i, v in enumerate(vals):
                        out[i] = v
                    return None
                if name == "glIsEnabled":
                    assert isinstance(args[0], int)
                    return 1 if self.enabled.get(args[0], False) else 0
                return None

            return fn

        return get_gl_func


def test_real_imgui_texture_pointer_without_numpy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify ABI-checked pixel pointer resolution works for RGBA32 and Alpha8 without NumPy."""
    imgui = pytest.importorskip("imgui_bundle").imgui
    monkeypatch.setitem(__import__("sys").modules, "numpy", None)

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
                ptr = gl3._read_texture_pixels_ptr(vec, 0, tex)
                assert ptr != 0
                assert ctypes.c_uint8.from_address(ptr).value == int(tex.pixels)
            finally:
                tex.destroy_pixels()
    finally:
        imgui.destroy_context(ctx)


def test_texture_pointer_abi_mismatch_fails_fast() -> None:
    pytest.importorskip("imgui_bundle")
    from imgui_bundle import imgui

    ctx = imgui.create_context()
    try:
        tex = imgui.ImTextureData()
        tex.create(imgui.ImTextureFormat.rgba32, 8, 4)
        vec = imgui.ImVector_ImTextureData_ptr()
        vec.push_back(tex)
        try:
            # Lie about width to simulate an ABI layout drift.
            fake_tex = SimpleNamespace(
                unique_id=tex.unique_id,
                status=tex.status,
                tex_id=tex.tex_id,
                format=tex.format,
                width=tex.width + 1,
                height=tex.height,
                bytes_per_pixel=tex.bytes_per_pixel,
                pixels=tex.pixels,
            )
            with pytest.raises(RuntimeError, match="ABI mismatch"):
                gl3._read_texture_pixels_ptr(vec, 0, fake_tex)  # type: ignore[arg-type]
        finally:
            tex.destroy_pixels()
    finally:
        imgui.destroy_context(ctx)


def test_texture_gl_params_supports_rgba32_and_alpha8() -> None:
    imgui = pytest.importorskip("imgui_bundle").imgui

    assert gl3._texture_gl_params(imgui.ImTextureFormat.rgba32) == (
        gl3.GL_RGBA,
        gl3.GL_RGBA,
        4,
    )
    assert gl3._texture_gl_params(imgui.ImTextureFormat.alpha8) == (
        gl3.GL_RED,
        gl3.GL_RED,
        1,
    )
    with pytest.raises(RuntimeError, match="Unsupported ImGui texture format"):
        gl3._texture_gl_params(999)  # type: ignore[arg-type]


def test_gl3_renderer_lifecycle_render_and_textures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_gl = _FakeGL()
    monkeypatch.setattr(gl3.ffi, "get_gl_func", fake_gl.make_getter())
    monkeypatch.setattr(gl3, "rl", SimpleNamespace(ffi=_FakeCffi))

    fake_io = SimpleNamespace(
        backend_flags=0,
        delta_time=0.0,
        display_size=(800.0, 600.0),
        display_framebuffer_scale=(1.0, 1.0),
    )
    fake_platform_io = SimpleNamespace(
        textures=[],
        renderer_texture_max_width=0,
        renderer_texture_max_height=0,
    )

    class _FakeImGui:
        BackendFlags_ = SimpleNamespace(renderer_has_textures=16)
        ImTextureFormat = SimpleNamespace(rgba32=0, alpha8=1)
        ImTextureStatus = SimpleNamespace(
            ok=0, destroyed=1, want_create=2, want_updates=3, want_destroy=4
        )
        VERTEX_SIZE = 20
        VERTEX_BUFFER_POS_OFFSET = 0
        VERTEX_BUFFER_UV_OFFSET = 8
        VERTEX_BUFFER_COL_OFFSET = 16
        INDEX_SIZE = 4

        @staticmethod
        def get_current_context() -> object:
            return object()

        @staticmethod
        def get_io() -> SimpleNamespace:
            return fake_io

        @staticmethod
        def get_platform_io() -> SimpleNamespace:
            return fake_platform_io

    monkeypatch.setattr(gl3, "imgui", _FakeImGui)

    renderer = gl3.GL3Renderer()
    assert fake_io.backend_flags == 16
    assert fake_platform_io.renderer_texture_max_width == 4096

    # Alpha8 create -> sets swizzle and alignment=1, then updates, then destroys.
    tex = SimpleNamespace(
        unique_id=1,
        status=2,
        tex_id=0,
        format=1,
        width=8,
        height=4,
        bytes_per_pixel=1,
        pixels=0,
        ref_count=1,
        updates=[SimpleNamespace(x=1, y=2, w=3, h=2)],
        set_tex_id=lambda tid: setattr(tex, "tex_id", tid),
        set_status=lambda st: setattr(tex, "status", st),
    )
    fake_platform_io.textures = [tex]
    monkeypatch.setattr(gl3, "_read_texture_pixels_ptr", lambda _t, _i, _tx: 0x1000)

    cmd_list = SimpleNamespace(
        vtx_buffer=SimpleNamespace(size=lambda: 4, data_address=lambda: 0x2000),
        idx_buffer=SimpleNamespace(size=lambda: 6, data_address=lambda: 0x3000),
        cmd_buffer=[
            SimpleNamespace(
                elem_count=0,
                clip_rect=(0.0, 0.0, 10.0, 10.0),
                idx_offset=0,
                tex_ref=SimpleNamespace(get_tex_id=lambda: tex.tex_id),
            ),
            SimpleNamespace(
                elem_count=6,
                clip_rect=(10.0, 20.0, 110.0, 120.0),
                idx_offset=0,
                tex_ref=SimpleNamespace(get_tex_id=lambda: tex.tex_id),
            ),
        ],
    )
    draw_data = SimpleNamespace(
        cmd_lists=[cmd_list],
        scale_clip_rects=MagicMock(),
    )

    renderer.render(draw_data)  # type: ignore[arg-type]
    assert tex.status == 0
    assert tex.tex_id != 0
    assert any(name == "glTexParameteriv" for name, _ in fake_gl.calls)
    assert any(name == "glDrawElements" for name, _ in fake_gl.calls)
    # Restore disabled blend and enabled depth test from initial fake state.
    assert ("glDisable", (gl3.GL_BLEND,)) in fake_gl.calls
    assert ("glEnable", (gl3.GL_DEPTH_TEST,)) in fake_gl.calls

    # Update path
    tex.status = 3
    fake_gl.calls.clear()
    renderer.render(draw_data)  # type: ignore[arg-type]
    assert tex.status == 0
    assert any(name == "glTexSubImage2D" for name, _ in fake_gl.calls)

    # Zero-sized framebuffer skips drawing cleanly.
    fake_io.display_size = (0.0, 0.0)
    fake_gl.calls.clear()
    renderer.render(draw_data)  # type: ignore[arg-type]
    assert not any(name == "glDrawElements" for name, _ in fake_gl.calls)

    renderer.shutdown()
    assert tex.status == 1
    assert tex.tex_id == 0
    assert fake_io.backend_flags == 0
    assert renderer._shader_handle == 0


def test_gl3_renderer_shader_and_link_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_gl = _FakeGL()
    monkeypatch.setattr(gl3.ffi, "get_gl_func", fake_gl.make_getter())
    monkeypatch.setattr(gl3, "rl", SimpleNamespace(ffi=_FakeCffi))
    monkeypatch.setattr(
        gl3,
        "imgui",
        SimpleNamespace(
            get_current_context=lambda: object(),
            get_io=lambda: SimpleNamespace(backend_flags=0, delta_time=0.0),
            get_platform_io=lambda: SimpleNamespace(),
            BackendFlags_=SimpleNamespace(renderer_has_textures=16),
            VERTEX_SIZE=20,
            VERTEX_BUFFER_POS_OFFSET=0,
            VERTEX_BUFFER_UV_OFFSET=8,
            VERTEX_BUFFER_COL_OFFSET=16,
        ),
    )

    fake_gl.compile_ok = False
    with pytest.raises(RuntimeError, match="Failed to compile ImGui vertex shader"):
        gl3.GL3Renderer()

    fake_gl.compile_ok = True
    fake_gl.link_ok = False
    with pytest.raises(RuntimeError, match="Failed to link ImGui shader program"):
        gl3.GL3Renderer()
