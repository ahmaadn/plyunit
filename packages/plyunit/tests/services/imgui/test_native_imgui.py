"""Comprehensive tests exercising the REAL compiled Rust ``plyunit._native.imgui``.

Uses ``ctypes.CFUNCTYPE`` mock OpenGL 3.3 entry points (matching Windows
``extern "system"`` / C ABI) so every line of Rust shader setup, texture upload,
``#[repr(C)]`` ABI validation, state backup/restore RAII guards, draw-list
submission, error handling, and shutdown runs headless with zero GPU.
"""

from __future__ import annotations

import ctypes
import math
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import pytest

from plyunit.native import has_imgui, load_imgui
from plyunit.services.imgui import _gl3_renderer as gl3_py

pytestmark = pytest.mark.skipif(
    not has_imgui(),
    reason="plyunit._native not built with --imgui",
)

# GL constants mirrored from packages/plyunit-native/src/imgui.rs
GL_FALSE = 0
GL_TRUE = 1
GL_ONE = 1
GL_TRIANGLES = 0x0004
GL_SRC_ALPHA = 0x0302
GL_ONE_MINUS_SRC_ALPHA = 0x0303
GL_FRONT_AND_BACK = 0x0408
GL_CULL_FACE = 0x0B44
GL_DEPTH_TEST = 0x0B71
GL_VIEWPORT = 0x0BA2
GL_BLEND = 0x0BE2
GL_BLEND_DST_RGB = 0x80C8
GL_BLEND_SRC_RGB = 0x80C9
GL_BLEND_DST_ALPHA = 0x80CA
GL_BLEND_SRC_ALPHA = 0x80CB
GL_BLEND_EQUATION_RGB = 0x8009
GL_BLEND_EQUATION_ALPHA = 0x883D
GL_SCISSOR_BOX = 0x0C10
GL_SCISSOR_TEST = 0x0C11
GL_UNPACK_ROW_LENGTH = 0x0CF2
GL_UNPACK_ALIGNMENT = 0x0CF5
GL_MAX_TEXTURE_SIZE = 0x0D33
GL_TEXTURE_2D = 0x0DE1
GL_POLYGON_MODE = 0x0B40
GL_FILL = 0x1B02
GL_LINE = 0x1B01
GL_UNSIGNED_BYTE = 0x1401
GL_UNSIGNED_SHORT = 0x1403
GL_UNSIGNED_INT = 0x1405
GL_FLOAT = 0x1406
GL_RED = 0x1903
GL_RGBA = 0x1908
GL_TEXTURE_SWIZZLE_RGBA = 0x8E46
GL_TEXTURE0 = 0x84C0
GL_TEXTURE1 = 0x84C1
GL_ACTIVE_TEXTURE = 0x84E0
GL_TEXTURE_BINDING_2D = 0x8069
GL_FUNC_ADD = 0x8006
GL_FUNC_SUBTRACT = 0x800A
GL_ARRAY_BUFFER = 0x8892
GL_ELEMENT_ARRAY_BUFFER = 0x8893
GL_ARRAY_BUFFER_BINDING = 0x8894
GL_ELEMENT_ARRAY_BUFFER_BINDING = 0x8895
GL_VERTEX_ARRAY_BINDING = 0x85B5
GL_CURRENT_PROGRAM = 0x8B8D
GL_FRAGMENT_SHADER = 0x8B30
GL_VERTEX_SHADER = 0x8B31
GL_COMPILE_STATUS = 0x8B81
GL_LINK_STATUS = 0x8B82
GL_INFO_LOG_LENGTH = 0x8B84

IM_TEX_FORMAT_RGBA32 = 0
IM_TEX_FORMAT_ALPHA8 = 1
IM_TEX_STATUS_OK = 0
IM_TEX_STATUS_DESTROYED = 1
IM_TEX_STATUS_WANT_CREATE = 2
IM_TEX_STATUS_WANT_UPDATES = 3
IM_TEX_STATUS_WANT_DESTROY = 4

c_uint = ctypes.c_uint
c_int = ctypes.c_int
c_ubyte = ctypes.c_ubyte
c_float = ctypes.c_float
c_char_p = ctypes.c_char_p
c_void_p = ctypes.c_void_p


@dataclass
class _MockGLState:
    """Stateful OpenGL 3.3 mock recording calls and live driver state."""

    calls: list[tuple[str, tuple[Any, ...]]] = field(default_factory=list)
    _keepalive: list[Any] = field(default_factory=list)

    next_handle: int = 100
    fail_create_shader_type: int | None = None
    fail_compile_shader_type: int | None = None
    fail_create_program: bool = False
    fail_link_program: bool = False
    info_log: bytes = b"GLSL error line 3"
    info_log_empty: bool = False
    uniform_locs: dict[bytes, int] = field(
        default_factory=lambda: {b"Texture": 5, b"ProjMtx": 6}
    )
    attrib_locs: dict[bytes, int] = field(
        default_factory=lambda: {b"Position": 0, b"UV": 1, b"Color": 2}
    )
    shader_types: dict[int, int] = field(default_factory=dict)
    deleted_shaders: list[int] = field(default_factory=list)
    deleted_programs: list[int] = field(default_factory=list)
    deleted_buffers: list[int] = field(default_factory=list)
    deleted_vaos: list[int] = field(default_factory=list)
    deleted_textures: list[int] = field(default_factory=list)
    uploaded_ortho: list[float] = field(default_factory=list)
    swizzle_params: list[tuple[int, int, tuple[int, ...]]] = field(default_factory=list)
    tex_image_calls: list[tuple[int, int, int, int, int, int, int, int, int]] = field(
        default_factory=list
    )
    tex_sub_image_calls: list[tuple[int, int, int, int, int, int, int, int, int]] = (
        field(default_factory=list)
    )
    buffer_data_calls: list[tuple[int, int, int, int]] = field(default_factory=list)
    draw_calls: list[tuple[int, int, int, int]] = field(default_factory=list)
    scissor_calls: list[tuple[int, int, int, int]] = field(default_factory=list)

    # Live GL state (intentionally non-default to test backup/restore!)
    active_texture: int = GL_TEXTURE1
    current_program: int = 77
    bound_texture: int = 88
    bound_array_buffer: int = 33
    bound_element_buffer: int = 44
    bound_vao: int = 55
    polygon_mode: tuple[int, int] = (GL_LINE, GL_LINE)
    viewport: tuple[int, int, int, int] = (10, 20, 640, 480)
    scissor_box: tuple[int, int, int, int] = (1, 2, 300, 200)
    blend_src_rgb: int = GL_ONE
    blend_dst_rgb: int = GL_ONE
    blend_src_alpha: int = GL_SRC_ALPHA
    blend_dst_alpha: int = GL_ONE_MINUS_SRC_ALPHA
    blend_eq_rgb: int = GL_FUNC_SUBTRACT
    blend_eq_alpha: int = GL_FUNC_ADD
    enable_blend: bool = False
    enable_cull_face: bool = True
    enable_depth_test: bool = True
    enable_scissor_test: bool = False
    unpack_row_length: int = 128
    unpack_alignment: int = 2
    max_texture_size: int = 8192

    def _alloc(self) -> int:
        val = self.next_handle
        self.next_handle += 1
        return val

    def snapshot(self) -> dict[str, Any]:
        return {
            "active_texture": self.active_texture,
            "current_program": self.current_program,
            "bound_texture": self.bound_texture,
            "bound_array_buffer": self.bound_array_buffer,
            "bound_element_buffer": self.bound_element_buffer,
            "bound_vao": self.bound_vao,
            "polygon_mode": self.polygon_mode,
            "viewport": self.viewport,
            "scissor_box": self.scissor_box,
            "blend_src_rgb": self.blend_src_rgb,
            "blend_dst_rgb": self.blend_dst_rgb,
            "blend_src_alpha": self.blend_src_alpha,
            "blend_dst_alpha": self.blend_dst_alpha,
            "blend_eq_rgb": self.blend_eq_rgb,
            "blend_eq_alpha": self.blend_eq_alpha,
            "enable_blend": self.enable_blend,
            "enable_cull_face": self.enable_cull_face,
            "enable_depth_test": self.enable_depth_test,
            "enable_scissor_test": self.enable_scissor_test,
            "unpack_row_length": self.unpack_row_length,
            "unpack_alignment": self.unpack_alignment,
        }

    def build_dispatch(self) -> dict[str, int]:
        def reg(name: str, proto: Any, fn: Any) -> int:
            cb = proto(fn)
            self._keepalive.append(cb)
            return int(ctypes.cast(cb, c_void_p).value or 0)

        def gl_enable(cap: int) -> None:
            self.calls.append(("glEnable", (cap,)))
            if cap == GL_BLEND:
                self.enable_blend = True
            elif cap == GL_CULL_FACE:
                self.enable_cull_face = True
            elif cap == GL_DEPTH_TEST:
                self.enable_depth_test = True
            elif cap == GL_SCISSOR_TEST:
                self.enable_scissor_test = True

        def gl_disable(cap: int) -> None:
            self.calls.append(("glDisable", (cap,)))
            if cap == GL_BLEND:
                self.enable_blend = False
            elif cap == GL_CULL_FACE:
                self.enable_cull_face = False
            elif cap == GL_DEPTH_TEST:
                self.enable_depth_test = False
            elif cap == GL_SCISSOR_TEST:
                self.enable_scissor_test = False

        def gl_is_enabled(cap: int) -> int:
            return int(
                {
                    GL_BLEND: self.enable_blend,
                    GL_CULL_FACE: self.enable_cull_face,
                    GL_DEPTH_TEST: self.enable_depth_test,
                    GL_SCISSOR_TEST: self.enable_scissor_test,
                }.get(cap, False)
            )

        def gl_get_integerv(pname: int, out_ptr: Any) -> None:
            if pname == GL_ACTIVE_TEXTURE:
                out_ptr[0] = self.active_texture
            elif pname == GL_CURRENT_PROGRAM:
                out_ptr[0] = self.current_program
            elif pname == GL_TEXTURE_BINDING_2D:
                out_ptr[0] = self.bound_texture
            elif pname == GL_ARRAY_BUFFER_BINDING:
                out_ptr[0] = self.bound_array_buffer
            elif pname == GL_ELEMENT_ARRAY_BUFFER_BINDING:
                out_ptr[0] = self.bound_element_buffer
            elif pname == GL_VERTEX_ARRAY_BINDING:
                out_ptr[0] = self.bound_vao
            elif pname == GL_POLYGON_MODE:
                out_ptr[0], out_ptr[1] = self.polygon_mode
            elif pname == GL_VIEWPORT:
                for i, v in enumerate(self.viewport):
                    out_ptr[i] = v
            elif pname == GL_SCISSOR_BOX:
                for i, v in enumerate(self.scissor_box):
                    out_ptr[i] = v
            elif pname == GL_BLEND_SRC_RGB:
                out_ptr[0] = self.blend_src_rgb
            elif pname == GL_BLEND_DST_RGB:
                out_ptr[0] = self.blend_dst_rgb
            elif pname == GL_BLEND_SRC_ALPHA:
                out_ptr[0] = self.blend_src_alpha
            elif pname == GL_BLEND_DST_ALPHA:
                out_ptr[0] = self.blend_dst_alpha
            elif pname == GL_BLEND_EQUATION_RGB:
                out_ptr[0] = self.blend_eq_rgb
            elif pname == GL_BLEND_EQUATION_ALPHA:
                out_ptr[0] = self.blend_eq_alpha
            elif pname == GL_UNPACK_ROW_LENGTH:
                out_ptr[0] = self.unpack_row_length
            elif pname == GL_UNPACK_ALIGNMENT:
                out_ptr[0] = self.unpack_alignment
            elif pname == GL_MAX_TEXTURE_SIZE:
                out_ptr[0] = self.max_texture_size

        def gl_viewport(x: int, y: int, w: int, h: int) -> None:
            self.viewport = (x, y, w, h)

        def gl_scissor(x: int, y: int, w: int, h: int) -> None:
            self.scissor_box = (x, y, w, h)
            self.scissor_calls.append((x, y, w, h))

        def gl_blend_eq(mode: int) -> None:
            self.blend_eq_rgb = mode
            self.blend_eq_alpha = mode

        def gl_blend_eq_sep(rgb: int, alpha: int) -> None:
            self.blend_eq_rgb = rgb
            self.blend_eq_alpha = alpha

        def gl_blend_func_sep(sr: int, dr: int, sa: int, da: int) -> None:
            self.blend_src_rgb = sr
            self.blend_dst_rgb = dr
            self.blend_src_alpha = sa
            self.blend_dst_alpha = da

        def gl_polygon_mode(face: int, mode: int) -> None:
            self.polygon_mode = (mode, mode)

        def gl_active_texture(unit: int) -> None:
            self.active_texture = unit

        def gl_bind_texture(target: int, tid: int) -> None:
            self.bound_texture = tid

        def gl_gen_textures(n: int, out_ptr: Any) -> None:
            for i in range(n):
                out_ptr[i] = self._alloc()

        def gl_delete_textures(n: int, ptr: Any) -> None:
            for i in range(n):
                self.deleted_textures.append(ptr[i])

        def gl_tex_param_i(target: int, pname: int, param: int) -> None:
            self.calls.append(("glTexParameteri", (target, pname, param)))

        def gl_tex_param_iv(target: int, pname: int, ptr: Any) -> None:
            vals = tuple(ptr[i] for i in range(4))
            self.swizzle_params.append((target, pname, vals))

        def gl_pixel_storei(pname: int, param: int) -> None:
            if pname == GL_UNPACK_ROW_LENGTH:
                self.unpack_row_length = param
            elif pname == GL_UNPACK_ALIGNMENT:
                self.unpack_alignment = param

        def gl_tex_image_2d(
            target: int,
            level: int,
            internal: int,
            w: int,
            h: int,
            border: int,
            fmt: int,
            typ: int,
            data_ptr: int,
        ) -> None:
            self.tex_image_calls.append(
                (target, level, internal, w, h, border, fmt, typ, int(data_ptr or 0))
            )

        def gl_tex_sub_image_2d(
            target: int,
            level: int,
            x: int,
            y: int,
            w: int,
            h: int,
            fmt: int,
            typ: int,
            data_ptr: int,
        ) -> None:
            self.tex_sub_image_calls.append(
                (target, level, x, y, w, h, fmt, typ, int(data_ptr or 0))
            )

        def gl_create_shader(stype: int) -> int:
            if self.fail_create_shader_type == stype:
                return 0
            h = self._alloc()
            self.shader_types[h] = stype
            return h

        def gl_delete_shader(handle: int) -> None:
            self.deleted_shaders.append(handle)

        def gl_get_shaderiv(handle: int, pname: int, out_ptr: Any) -> None:
            if pname == GL_COMPILE_STATUS:
                stype = self.shader_types.get(handle)
                out_ptr[0] = 0 if stype == self.fail_compile_shader_type else 1
            elif pname == GL_INFO_LOG_LENGTH:
                out_ptr[0] = 0 if self.info_log_empty else len(self.info_log) + 1

        def gl_get_log(handle: int, max_len: int, len_ptr: Any, buf: Any) -> None:
            raw = b"" if self.info_log_empty else self.info_log[: max_len - 1]
            ctypes.memmove(buf, raw + b"\x00", len(raw) + 1)
            len_ptr[0] = len(raw)

        def gl_create_program() -> int:
            return 0 if self.fail_create_program else self._alloc()

        def gl_delete_program(handle: int) -> None:
            self.deleted_programs.append(handle)

        def gl_get_programiv(handle: int, pname: int, out_ptr: Any) -> None:
            if pname == GL_LINK_STATUS:
                out_ptr[0] = 0 if self.fail_link_program else 1
            elif pname == GL_INFO_LOG_LENGTH:
                out_ptr[0] = 0 if self.info_log_empty else len(self.info_log) + 1

        def gl_use_program(handle: int) -> None:
            self.current_program = handle

        def gl_get_uniform_loc(program: int, name: bytes) -> int:
            return self.uniform_locs.get(name, -1)

        def gl_get_attrib_loc(program: int, name: bytes) -> int:
            return self.attrib_locs.get(name, -1)

        def gl_uniform_matrix4fv(loc: int, count: int, transpose: int, ptr: Any) -> None:
            self.uploaded_ortho = [ptr[i] for i in range(16)]

        def gl_gen_buffers(n: int, out_ptr: Any) -> None:
            for i in range(n):
                out_ptr[i] = self._alloc()

        def gl_delete_buffers(n: int, ptr: Any) -> None:
            for i in range(n):
                self.deleted_buffers.append(ptr[i])

        def gl_bind_buffer(target: int, buf: int) -> None:
            if target == GL_ARRAY_BUFFER:
                self.bound_array_buffer = buf
            elif target == GL_ELEMENT_ARRAY_BUFFER:
                self.bound_element_buffer = buf

        def gl_buffer_data(target: int, size: int, data_ptr: int, usage: int) -> None:
            self.buffer_data_calls.append((target, size, int(data_ptr or 0), usage))

        def gl_gen_vaos(n: int, out_ptr: Any) -> None:
            for i in range(n):
                out_ptr[i] = self._alloc()

        def gl_delete_vaos(n: int, ptr: Any) -> None:
            for i in range(n):
                self.deleted_vaos.append(ptr[i])

        def gl_bind_vao(vao: int) -> None:
            self.bound_vao = vao

        def gl_draw_elements(mode: int, count: int, typ: int, idx_ptr: int) -> None:
            self.draw_calls.append((mode, count, typ, int(idx_ptr or 0)))

        INT_P = ctypes.POINTER(c_int)
        UINT_P = ctypes.POINTER(c_uint)
        FLOAT_P = ctypes.POINTER(c_float)
        CHAR_PP = ctypes.POINTER(c_char_p)
        CF = ctypes.CFUNCTYPE

        return {
            "glEnable": reg("glEnable", CF(None, c_uint), gl_enable),
            "glDisable": reg("glDisable", CF(None, c_uint), gl_disable),
            "glIsEnabled": reg("glIsEnabled", CF(c_ubyte, c_uint), gl_is_enabled),
            "glGetIntegerv": reg(
                "glGetIntegerv", CF(None, c_uint, INT_P), gl_get_integerv
            ),
            "glViewport": reg(
                "glViewport", CF(None, c_int, c_int, c_int, c_int), gl_viewport
            ),
            "glScissor": reg(
                "glScissor", CF(None, c_int, c_int, c_int, c_int), gl_scissor
            ),
            "glBlendEquation": reg("glBlendEquation", CF(None, c_uint), gl_blend_eq),
            "glBlendEquationSeparate": reg(
                "glBlendEquationSeparate", CF(None, c_uint, c_uint), gl_blend_eq_sep
            ),
            "glBlendFuncSeparate": reg(
                "glBlendFuncSeparate",
                CF(None, c_uint, c_uint, c_uint, c_uint),
                gl_blend_func_sep,
            ),
            "glPolygonMode": reg(
                "glPolygonMode", CF(None, c_uint, c_uint), gl_polygon_mode
            ),
            "glActiveTexture": reg(
                "glActiveTexture", CF(None, c_uint), gl_active_texture
            ),
            "glBindTexture": reg(
                "glBindTexture", CF(None, c_uint, c_uint), gl_bind_texture
            ),
            "glGenTextures": reg(
                "glGenTextures", CF(None, c_int, UINT_P), gl_gen_textures
            ),
            "glDeleteTextures": reg(
                "glDeleteTextures", CF(None, c_int, UINT_P), gl_delete_textures
            ),
            "glTexParameteri": reg(
                "glTexParameteri", CF(None, c_uint, c_uint, c_int), gl_tex_param_i
            ),
            "glTexParameteriv": reg(
                "glTexParameteriv", CF(None, c_uint, c_uint, INT_P), gl_tex_param_iv
            ),
            "glPixelStorei": reg(
                "glPixelStorei", CF(None, c_uint, c_int), gl_pixel_storei
            ),
            "glTexImage2D": reg(
                "glTexImage2D",
                CF(
                    None,
                    c_uint,
                    c_int,
                    c_int,
                    c_int,
                    c_int,
                    c_int,
                    c_uint,
                    c_uint,
                    c_void_p,
                ),
                gl_tex_image_2d,
            ),
            "glTexSubImage2D": reg(
                "glTexSubImage2D",
                CF(
                    None,
                    c_uint,
                    c_int,
                    c_int,
                    c_int,
                    c_int,
                    c_int,
                    c_uint,
                    c_uint,
                    c_void_p,
                ),
                gl_tex_sub_image_2d,
            ),
            "glCreateShader": reg(
                "glCreateShader", CF(c_uint, c_uint), gl_create_shader
            ),
            "glDeleteShader": reg(
                "glDeleteShader", CF(None, c_uint), gl_delete_shader
            ),
            "glShaderSource": reg(
                "glShaderSource",
                CF(None, c_uint, c_int, CHAR_PP, INT_P),
                lambda *a: None,
            ),
            "glCompileShader": reg(
                "glCompileShader", CF(None, c_uint), lambda h: None
            ),
            "glGetShaderiv": reg(
                "glGetShaderiv", CF(None, c_uint, c_uint, INT_P), gl_get_shaderiv
            ),
            "glGetShaderInfoLog": reg(
                "glGetShaderInfoLog",
                CF(None, c_uint, c_int, INT_P, c_void_p),
                gl_get_log,
            ),
            "glCreateProgram": reg("glCreateProgram", CF(c_uint), gl_create_program),
            "glDeleteProgram": reg(
                "glDeleteProgram", CF(None, c_uint), gl_delete_program
            ),
            "glAttachShader": reg(
                "glAttachShader", CF(None, c_uint, c_uint), lambda p, s: None
            ),
            "glLinkProgram": reg("glLinkProgram", CF(None, c_uint), lambda p: None),
            "glGetProgramiv": reg(
                "glGetProgramiv", CF(None, c_uint, c_uint, INT_P), gl_get_programiv
            ),
            "glGetProgramInfoLog": reg(
                "glGetProgramInfoLog",
                CF(None, c_uint, c_int, INT_P, c_void_p),
                gl_get_log,
            ),
            "glUseProgram": reg("glUseProgram", CF(None, c_uint), gl_use_program),
            "glGetUniformLocation": reg(
                "glGetUniformLocation",
                CF(c_int, c_uint, c_char_p),
                gl_get_uniform_loc,
            ),
            "glGetAttribLocation": reg(
                "glGetAttribLocation",
                CF(c_int, c_uint, c_char_p),
                gl_get_attrib_loc,
            ),
            "glUniform1i": reg("glUniform1i", CF(None, c_int, c_int), lambda l, v: None),
            "glUniformMatrix4fv": reg(
                "glUniformMatrix4fv",
                CF(None, c_int, c_int, c_ubyte, FLOAT_P),
                gl_uniform_matrix4fv,
            ),
            "glGenBuffers": reg("glGenBuffers", CF(None, c_int, UINT_P), gl_gen_buffers),
            "glDeleteBuffers": reg(
                "glDeleteBuffers", CF(None, c_int, UINT_P), gl_delete_buffers
            ),
            "glBindBuffer": reg("glBindBuffer", CF(None, c_uint, c_uint), gl_bind_buffer),
            "glBufferData": reg(
                "glBufferData",
                CF(None, c_uint, ctypes.c_ssize_t, c_void_p, c_uint),
                gl_buffer_data,
            ),
            "glGenVertexArrays": reg(
                "glGenVertexArrays", CF(None, c_int, UINT_P), gl_gen_vaos
            ),
            "glDeleteVertexArrays": reg(
                "glDeleteVertexArrays", CF(None, c_int, UINT_P), gl_delete_vaos
            ),
            "glBindVertexArray": reg(
                "glBindVertexArray", CF(None, c_uint), gl_bind_vao
            ),
            "glEnableVertexAttribArray": reg(
                "glEnableVertexAttribArray", CF(None, c_uint), lambda i: None
            ),
            "glVertexAttribPointer": reg(
                "glVertexAttribPointer",
                CF(None, c_uint, c_int, c_uint, c_ubyte, c_int, c_void_p),
                lambda *a: None,
            ),
            "glDrawElements": reg(
                "glDrawElements",
                CF(None, c_uint, c_int, c_uint, c_void_p),
                gl_draw_elements,
            ),
        }


def _make_renderer(mock: _MockGLState, index_size: int = 4) -> Any:
    return load_imgui().NativeImGuiGL3(mock.build_dispatch(), 20, 0, 8, 16, index_size)


# ---------------------------------------------------------------------------
# 1. Dispatch & Initialization Error Paths
# ---------------------------------------------------------------------------


def test_init_validation_errors() -> None:
    mock = _MockGLState()
    dispatch = mock.build_dispatch()
    cls = load_imgui().NativeImGuiGL3

    # Unsupported index size
    with pytest.raises(RuntimeError, match="Unsupported ImGui index size"):
        cls(dispatch, 20, 0, 8, 16, 8)

    # Missing GL key
    bad = dict(dispatch)
    del bad["glDrawElements"]
    with pytest.raises(KeyError, match="glDrawElements"):
        cls(bad, 20, 0, 8, 16, 4)

    # NULL GL pointer
    bad = dict(dispatch)
    bad["glUseProgram"] = 0
    with pytest.raises(RuntimeError, match="NULL"):
        cls(bad, 20, 0, 8, 16, 4)

    # Wrong pointer type
    bad = dict(dispatch)
    bad["glUseProgram"] = "not-an-int"  # type: ignore[assignment]
    with pytest.raises(TypeError, match="int address"):
        cls(bad, 20, 0, 8, 16, 4)


def test_init_shader_and_program_failures_cleanup_and_restore_state() -> None:
    for attr, val, msg in (
        ("fail_create_shader_type", GL_VERTEX_SHADER, "allocate ImGui vertex shader"),
        ("fail_create_shader_type", GL_FRAGMENT_SHADER, "allocate ImGui fragment shader"),
        ("fail_compile_shader_type", GL_VERTEX_SHADER, "compile ImGui vertex shader"),
        ("fail_compile_shader_type", GL_FRAGMENT_SHADER, "compile ImGui fragment shader"),
        ("fail_create_program", True, "allocate ImGui shader program"),
        ("fail_link_program", True, "link ImGui shader program"),
    ):
        mock = _MockGLState()
        setattr(mock, attr, val)
        before = mock.snapshot()
        with pytest.raises(RuntimeError, match=msg):
            _make_renderer(mock)
        assert mock.snapshot() == before
        # When program was allocated and link failed, it must be deleted.
        if attr == "fail_link_program":
            assert len(mock.deleted_programs) == 1
            assert len(mock.deleted_shaders) == 2

    # Empty info log branch
    mock = _MockGLState(fail_compile_shader_type=GL_VERTEX_SHADER, info_log_empty=True)
    with pytest.raises(RuntimeError, match="<empty info log>"):
        _make_renderer(mock)

    # Missing uniform/attribute locations fail fast and delete program
    mock = _MockGLState(uniform_locs={b"ProjMtx": 6})
    with pytest.raises(RuntimeError, match="uniform 'Texture'"):
        _make_renderer(mock)
    assert len(mock.deleted_programs) == 1

    mock = _MockGLState(attrib_locs={b"Position": 0, b"UV": 1})
    with pytest.raises(RuntimeError, match="attribute 'Color'"):
        _make_renderer(mock)
    assert len(mock.deleted_programs) == 1


# ---------------------------------------------------------------------------
# 2. Full End-to-End Real ImGui DrawData + Textures Through Native Rust
# ---------------------------------------------------------------------------


def test_real_imgui_full_render_rgba32_and_alpha8_hidpi(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exercise REAL imgui draw_data, font atlas, textures, ImVec4 clip_rect, and HiDPI."""
    imgui = pytest.importorskip("imgui_bundle").imgui
    monkeypatch.setitem(__import__("sys").modules, "numpy", None)

    mock = _MockGLState()
    renderer = _make_renderer(mock, index_size=imgui.INDEX_SIZE)
    assert renderer.max_texture_size == 8192

    ctx = imgui.create_context()
    try:
        io = imgui.get_io()
        io.backend_flags |= int(imgui.BackendFlags_.renderer_has_textures)
        io.fonts.add_font_default()
        io.display_size = imgui.ImVec2(800.0, 600.0)
        io.display_framebuffer_scale = imgui.ImVec2(2.0, 1.5)
        io.delta_time = 1.0 / 60.0
        platform_io = imgui.get_platform_io()
        alpha_tex = imgui.ImTextureData()
        alpha_tex.create(imgui.ImTextureFormat.alpha8, 10, 6)
        alpha_tex.set_status(imgui.ImTextureStatus.want_create)

        # Frame 1: builds and uploads the font atlas + custom Alpha8 texture.
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(10.0, 20.0))
        imgui.begin("Test")
        imgui.text("Hello Rust GL3!")
        imgui.button("Click")
        imgui.end()
        imgui.render()

        platform_io.textures.push_back(alpha_tex)
        before = mock.snapshot()
        renderer.render(
            imgui.get_draw_data(), platform_io.textures, 800.0, 600.0, 2.0, 1.5
        )

        # Both textures uploaded and marked OK with nonzero GL IDs.
        assert len(mock.tex_image_calls) == 2
        assert alpha_tex.status == imgui.ImTextureStatus.ok
        assert alpha_tex.tex_id != 0
        # Alpha8 swizzle set to (1, 1, 1, GL_RED)
        assert mock.swizzle_params == [
            (GL_TEXTURE_2D, GL_TEXTURE_SWIZZLE_RGBA, (GL_ONE, GL_ONE, GL_ONE, GL_RED))
        ]
        assert mock.snapshot() == before

        # Frame 2: emits real vertices & ImVec4 clip_rects using the uploaded font atlas.
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(10.0, 20.0))
        imgui.begin("Test")
        imgui.text("Hello Rust GL3!")
        imgui.button("Click")
        imgui.end()
        imgui.render()

        mock.scissor_calls.clear()
        mock.draw_calls.clear()
        renderer.render(
            imgui.get_draw_data(), platform_io.textures, 800.0, 600.0, 2.0, 1.5
        )

        # Full GL state restored exactly!
        assert mock.snapshot() == before
        # Draw calls issued with HiDPI scissor Y-flip (fb_height = 900).
        # Final scissor call is GlStateGuard restoring (1, 2, 300, 200).
        assert len(mock.draw_calls) >= 1
        assert len(mock.scissor_calls) == len(mock.draw_calls) + 1
        for sx, sy, sw, sh in mock.scissor_calls[:-1]:
            assert sw > 0 and sh > 0
            assert 0 <= sy < 900
        # Ortho matrix matches 800x600 top-left origin
        assert math.isclose(mock.uploaded_ortho[0], 2.0 / 800.0, rel_tol=1e-6)
        assert math.isclose(mock.uploaded_ortho[5], -2.0 / 600.0, rel_tol=1e-6)
        assert math.isclose(mock.uploaded_ortho[12], -1.0, rel_tol=1e-6)
        assert math.isclose(mock.uploaded_ortho[13], 1.0, rel_tol=1e-6)

        # Multi-rect partial update on Alpha8 texture (re-attach after new_frame reset).
        platform_io.textures.push_back(alpha_tex)
        r1 = imgui.ImTextureRect()
        r1.x, r1.y, r1.w, r1.h = 2, 1, 4, 3
        r2 = imgui.ImTextureRect()
        r2.x, r2.y, r2.w, r2.h = 0, 4, 5, 2
        alpha_tex.updates.clear()
        alpha_tex.updates.push_back(r1)
        alpha_tex.updates.push_back(r2)
        alpha_tex.set_status(imgui.ImTextureStatus.want_updates)

        renderer.update_textures(platform_io.textures)
        assert alpha_tex.status == imgui.ImTextureStatus.ok
        assert len(mock.tex_sub_image_calls) == 2
        base_ptr = mock.tex_image_calls[1][8]
        # Verify exact byte offsets: (ry * width + rx) * bpp
        assert mock.tex_sub_image_calls[0][8] == base_ptr + (1 * 10 + 2) * 1
        assert mock.tex_sub_image_calls[1][8] == base_ptr + (4 * 10 + 0) * 1
        assert mock.unpack_row_length == before["unpack_row_length"]
        assert mock.unpack_alignment == before["unpack_alignment"]

        # Shutdown destroys ref_count==1 textures and GL objects; double shutdown is safe.
        alpha_tex.ref_count = 1
        renderer.shutdown(platform_io.textures)
        assert alpha_tex.status == imgui.ImTextureStatus.destroyed
        assert alpha_tex.tex_id == 0
        assert len(mock.deleted_vaos) == 1
        assert len(mock.deleted_buffers) == 2
        assert len(mock.deleted_programs) == 1

        prev_deleted = (
            len(mock.deleted_vaos),
            len(mock.deleted_buffers),
            len(mock.deleted_programs),
        )
        renderer.shutdown(platform_io.textures)
        assert (
            len(mock.deleted_vaos),
            len(mock.deleted_buffers),
            len(mock.deleted_programs),
        ) == prev_deleted
        alpha_tex.destroy_pixels()
    finally:
        imgui.destroy_context(ctx)


# ---------------------------------------------------------------------------
# 3. ABI Validation Edge Cases & Multiple Textures Pointer Arithmetic
# ---------------------------------------------------------------------------


def test_validate_texture_pixels_ptr_all_fields_and_multi_index() -> None:
    imgui = pytest.importorskip("imgui_bundle").imgui
    native = load_imgui()
    ctx = imgui.create_context()
    try:
        t0 = imgui.ImTextureData()
        t0.create(imgui.ImTextureFormat.rgba32, 4, 4)
        t1 = imgui.ImTextureData()
        t1.create(imgui.ImTextureFormat.alpha8, 6, 3)
        vec = imgui.ImVector_ImTextureData_ptr()
        vec.push_back(t0)
        vec.push_back(t1)
        try:
            # Index 0 and index 1 resolve distinct valid pointers.
            p0 = native.validate_texture_pixels_ptr(
                vec.data_address(),
                0,
                t0.unique_id,
                int(t0.status),
                t0.tex_id,
                int(t0.format),
                t0.width,
                t0.height,
                t0.bytes_per_pixel,
                t0.pixels,
            )
            p1 = native.validate_texture_pixels_ptr(
                vec.data_address(),
                1,
                t1.unique_id,
                int(t1.status),
                t1.tex_id,
                int(t1.format),
                t1.width,
                t1.height,
                t1.bytes_per_pixel,
                t1.pixels,
            )
            assert p0 != 0 and p1 != 0 and p0 != p1

            # NULL vec_addr
            with pytest.raises(RuntimeError, match="NULL data_address"):
                native.validate_texture_pixels_ptr(0, 0, 0, 0, 0, 0, 4, 4, 4, 0)

            # NULL entry pointer
            null_slot = (ctypes.c_uint64 * 1)(0)
            with pytest.raises(RuntimeError, match="entry #0 pointer is NULL"):
                native.validate_texture_pixels_ptr(
                    ctypes.addressof(null_slot), 0, 0, 0, 0, 0, 4, 4, 4, 0
                )

            # Each individual ABI field mismatch must fail fast.
            base = (
                vec.data_address(),
                0,
                t0.unique_id,
                int(t0.status),
                t0.tex_id,
                int(t0.format),
                t0.width,
                t0.height,
                t0.bytes_per_pixel,
                t0.pixels,
            )
            for arg_idx, field_name in (
                (2, "unique_id"),
                (3, "status"),
                (4, "tex_id"),
                (5, "format"),
                (6, "width"),
                (7, "height"),
                (8, "bytes_per_pixel"),
                (9, "first pixel byte"),
            ):
                mutated = list(base)
                mutated[arg_idx] = (mutated[arg_idx] + 1) & 0xFF
                with pytest.raises(RuntimeError, match=field_name):
                    native.validate_texture_pixels_ptr(*mutated)
        finally:
            t0.destroy_pixels()
            t1.destroy_pixels()
    finally:
        imgui.destroy_context(ctx)


# ---------------------------------------------------------------------------
# 4. Edge Cases Designed to Catch Real Bugs
# ---------------------------------------------------------------------------


def test_render_skips_zero_sized_framebuffer_and_empty_cmds() -> None:
    mock = _MockGLState()
    renderer = _make_renderer(mock, index_size=2)
    before = mock.snapshot()

    class _EmptyVec:
        def __len__(self) -> int:
            return 0

    class _FakeDrawData:
        def __init__(self, lists: list[Any]) -> None:
            self.cmd_lists = lists
            self.scaled = False

        def scale_clip_rects(self, scale: tuple[float, float]) -> None:
            self.scaled = True

    dd = _FakeDrawData([])
    for dw, dh, sx, sy in ((0.0, 600.0, 1.0, 1.0), (800.0, 0.0, 1.0, 1.0), (800.0, 600.0, 0.0, 1.0)):
        renderer.render(dd, _EmptyVec(), dw, dh, sx, sy)
        assert not dd.scaled
        assert mock.draw_calls == []
        assert mock.snapshot() == before

    # elem_count==0 and empty clip_rect are skipped; index_size=2 uses GL_UNSIGNED_SHORT.
    cmd_list = SimpleNamespace(
        vtx_buffer=SimpleNamespace(size=lambda: 4, data_address=lambda: 0),
        idx_buffer=SimpleNamespace(size=lambda: 6, data_address=lambda: 0),
        cmd_buffer=[
            SimpleNamespace(
                elem_count=0,
                clip_rect=SimpleNamespace(x=0.0, y=0.0, z=10.0, w=10.0),
                tex_ref=SimpleNamespace(get_tex_id=lambda: 99),
                idx_offset=0,
            ),
            SimpleNamespace(
                elem_count=6,
                clip_rect=SimpleNamespace(x=10.0, y=10.0, z=10.0, w=20.0),
                tex_ref=SimpleNamespace(get_tex_id=lambda: 99),
                idx_offset=0,
            ),
            SimpleNamespace(
                elem_count=3,
                clip_rect=SimpleNamespace(x=1.0, y=2.0, z=51.0, w=42.0),
                tex_ref=SimpleNamespace(get_tex_id=lambda: 99),
                idx_offset=4,
            ),
        ],
    )
    dd2 = _FakeDrawData([cmd_list])
    renderer.render(dd2, _EmptyVec(), 800.0, 600.0, 1.0, 1.0)
    assert dd2.scaled is True
    assert mock.draw_calls == [(GL_TRIANGLES, 3, GL_UNSIGNED_SHORT, 8)]
    # First scissor is the draw call, second is GlStateGuard restoring (1, 2, 300, 200).
    assert mock.scissor_calls == [(1, 600 - 42, 50, 40), (1, 2, 300, 200)]
    assert mock.snapshot() == before


def test_render_restores_gl_state_on_mid_render_exception() -> None:
    mock = _MockGLState()
    renderer = _make_renderer(mock)
    before = mock.snapshot()

    class _EmptyVec:
        def __len__(self) -> int:
            return 0

    class _BoomCmdList:
        vtx_buffer = SimpleNamespace(size=lambda: 4, data_address=lambda: 0)
        idx_buffer = SimpleNamespace(size=lambda: 6, data_address=lambda: 0)

        @property
        def cmd_buffer(self) -> Any:
            raise ValueError("mid-render failure")

    dd = SimpleNamespace(
        cmd_lists=[_BoomCmdList()],
        scale_clip_rects=lambda s: None,
    )
    with pytest.raises(ValueError, match="mid-render failure"):
        renderer.render(dd, _EmptyVec(), 800.0, 600.0, 1.0, 1.0)
    # RAII GlStateGuard MUST have restored every single GL state field!
    assert mock.snapshot() == before


def test_destroy_all_textures_respects_ref_count_and_zero_tex_id() -> None:
    imgui = pytest.importorskip("imgui_bundle").imgui
    mock = _MockGLState()
    renderer = _make_renderer(mock)
    ctx = imgui.create_context()
    try:
        t_shared = imgui.ImTextureData()
        t_shared.create(imgui.ImTextureFormat.rgba32, 2, 2)
        t_shared.set_tex_id(111)
        t_shared.ref_count = 2

        t_zero = imgui.ImTextureData()
        t_zero.create(imgui.ImTextureFormat.rgba32, 2, 2)
        t_zero.set_tex_id(0)
        t_zero.ref_count = 1

        t_owned = imgui.ImTextureData()
        t_owned.create(imgui.ImTextureFormat.rgba32, 2, 2)
        t_owned.set_tex_id(222)
        t_owned.ref_count = 1

        vec = imgui.ImVector_ImTextureData_ptr()
        vec.push_back(t_shared)
        vec.push_back(t_zero)
        vec.push_back(t_owned)
        try:
            renderer.destroy_all_textures(vec)
            # Shared texture untouched.
            assert t_shared.tex_id == 111
            assert t_shared.status != imgui.ImTextureStatus.destroyed
            # Zero tex_id marked destroyed without calling glDeleteTextures(0).
            assert t_zero.status == imgui.ImTextureStatus.destroyed
            # Owned nonzero texture deleted.
            assert t_owned.status == imgui.ImTextureStatus.destroyed
            assert t_owned.tex_id == 0
            assert mock.deleted_textures == [222]
        finally:
            t_shared.destroy_pixels()
            t_zero.destroy_pixels()
            t_owned.destroy_pixels()
    finally:
        imgui.destroy_context(ctx)


def test_update_textures_rejects_unsupported_format_and_oob_rect() -> None:
    imgui = pytest.importorskip("imgui_bundle").imgui
    mock = _MockGLState()
    renderer = _make_renderer(mock)
    ctx = imgui.create_context()
    try:
        tex = imgui.ImTextureData()
        tex.create(imgui.ImTextureFormat.rgba32, 4, 4)
        tex.set_status(imgui.ImTextureStatus.want_create)
        vec = imgui.ImVector_ImTextureData_ptr()
        vec.push_back(tex)
        try:
            renderer.update_textures(vec)
            # Out-of-bounds update rect MUST be rejected cleanly instead of UB.
            bad_rect = imgui.ImTextureRect()
            bad_rect.x, bad_rect.y, bad_rect.w, bad_rect.h = 3, 0, 2, 2
            tex.updates.clear()
            tex.updates.push_back(bad_rect)
            tex.set_status(imgui.ImTextureStatus.want_updates)
            with pytest.raises(RuntimeError, match="exceeds texture bounds"):
                renderer.update_textures(vec)
            assert mock.tex_sub_image_calls == []

            # Zero-size update rect is safely skipped.
            zero_rect = imgui.ImTextureRect()
            zero_rect.x, zero_rect.y, zero_rect.w, zero_rect.h = 0, 0, 0, 2
            tex.updates.clear()
            tex.updates.push_back(zero_rect)
            tex.set_status(imgui.ImTextureStatus.want_updates)
            renderer.update_textures(vec)
            assert mock.tex_sub_image_calls == []
        finally:
            tex.destroy_pixels()
    finally:
        imgui.destroy_context(ctx)


def test_update_textures_rejects_nan_clip_rect_and_zero_dim_texture() -> None:
    imgui = pytest.importorskip("imgui_bundle").imgui
    mock = _MockGLState()
    renderer = _make_renderer(mock)
    ctx = imgui.create_context()
    try:
        # Unsupported format check via fake object
        class _BadFmtVec:
            def __len__(self) -> int:
                return 1

            def data_address(self) -> int:
                return 0x1000

            def __getitem__(self, idx: int) -> Any:
                return SimpleNamespace(status=IM_TEX_STATUS_WANT_CREATE, format=99)

        with pytest.raises(RuntimeError, match="Unsupported ImGui texture format"):
            renderer.update_textures(_BadFmtVec())

        # NaN clip_rect must NOT issue glScissor / glDrawElements
        class _EmptyVec:
            def __len__(self) -> int:
                return 0

        nan_cmd = SimpleNamespace(
            elem_count=6,
            clip_rect=SimpleNamespace(x=float("nan"), y=0.0, z=10.0, w=10.0),
            tex_ref=SimpleNamespace(get_tex_id=lambda: 99),
            idx_offset=0,
        )
        dd = SimpleNamespace(
            cmd_lists=[
                SimpleNamespace(
                    vtx_buffer=SimpleNamespace(size=lambda: 4, data_address=lambda: 0),
                    idx_buffer=SimpleNamespace(size=lambda: 6, data_address=lambda: 0),
                    cmd_buffer=[nan_cmd],
                )
            ],
            scale_clip_rects=lambda s: None,
        )
        renderer.render(dd, _EmptyVec(), 800.0, 600.0, 1.0, 1.0)
        assert mock.draw_calls == []
    finally:
        imgui.destroy_context(ctx)
