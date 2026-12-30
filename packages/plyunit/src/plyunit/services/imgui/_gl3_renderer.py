"""OpenGL 3.3 renderer backend for Dear ImGui (zero PyOpenGL, zero NumPy).

Loads GL entry points through ``plyunit.utils.ffi`` (``rlGetProcAddress``) and
supports ``RendererHasTextures`` for both ``RGBA32`` and ``Alpha8`` formats.
"""

from __future__ import annotations

import ctypes
from typing import Any

import raylib as rl
from imgui_bundle import imgui

from plyunit.utils import ffi

__all__ = ("GL3Renderer",)

# OpenGL 3.3 constants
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
GL_UNSIGNED_BYTE = 0x1401
GL_UNSIGNED_SHORT = 0x1403
GL_UNSIGNED_INT = 0x1405
GL_FLOAT = 0x1406
GL_RED = 0x1903
GL_RGBA = 0x1908
GL_TEXTURE_MAG_FILTER = 0x2800
GL_TEXTURE_MIN_FILTER = 0x2801
GL_TEXTURE_WRAP_S = 0x2802
GL_TEXTURE_WRAP_T = 0x2803
GL_LINEAR = 0x2601
GL_CLAMP_TO_EDGE = 0x812F
GL_TEXTURE_SWIZZLE_RGBA = 0x8E46
GL_TEXTURE0 = 0x84C0
GL_ACTIVE_TEXTURE = 0x84E0
GL_TEXTURE_BINDING_2D = 0x8069
GL_FUNC_ADD = 0x8006
GL_ARRAY_BUFFER = 0x8892
GL_ELEMENT_ARRAY_BUFFER = 0x8893
GL_ARRAY_BUFFER_BINDING = 0x8894
GL_ELEMENT_ARRAY_BUFFER_BINDING = 0x8895
GL_STREAM_DRAW = 0x88E0
GL_VERTEX_ARRAY_BINDING = 0x85B5
GL_CURRENT_PROGRAM = 0x8B8D
GL_FRAGMENT_SHADER = 0x8B30
GL_VERTEX_SHADER = 0x8B31
GL_COMPILE_STATUS = 0x8B81
GL_LINK_STATUS = 0x8B82
GL_INFO_LOG_LENGTH = 0x8B84

# CFFI GL signatures
_SIG_ENABLE = "void(*)(unsigned int)"
_SIG_DISABLE = "void(*)(unsigned int)"
_SIG_IS_ENABLED = "unsigned char(*)(unsigned int)"
_SIG_GET_INTV = "void(*)(unsigned int, int*)"
_SIG_VIEWPORT = "void(*)(int, int, int, int)"
_SIG_SCISSOR = "void(*)(int, int, int, int)"
_SIG_BLEND_EQ = "void(*)(unsigned int)"
_SIG_BLEND_EQ_SEP = "void(*)(unsigned int, unsigned int)"
_SIG_BLEND_FUNC_SEP = "void(*)(unsigned int, unsigned int, unsigned int, unsigned int)"
_SIG_POLYGON_MODE = "void(*)(unsigned int, unsigned int)"
_SIG_ACTIVE_TEXTURE = "void(*)(unsigned int)"
_SIG_BIND_TEXTURE = "void(*)(unsigned int, unsigned int)"
_SIG_GEN_OBJECTS = "void(*)(int, unsigned int*)"
_SIG_DELETE_OBJECTS = "void(*)(int, const unsigned int*)"
_SIG_TEX_PARAM_I = "void(*)(unsigned int, unsigned int, int)"
_SIG_TEX_PARAM_IV = "void(*)(unsigned int, unsigned int, const int*)"
_SIG_PIXEL_STORE = "void(*)(unsigned int, int)"
_SIG_TEX_IMAGE_2D = (
    "void(*)(unsigned int, int, int, int, int, int, "
    "unsigned int, unsigned int, const void*)"
)
_SIG_TEX_SUB_IMAGE_2D = (
    "void(*)(unsigned int, int, int, int, int, int, "
    "unsigned int, unsigned int, const void*)"
)
_SIG_CREATE_SHADER = "unsigned int(*)(unsigned int)"
_SIG_DELETE_SHADER = "void(*)(unsigned int)"
_SIG_SHADER_SOURCE = "void(*)(unsigned int, int, const char* const*, const int*)"
_SIG_COMPILE_SHADER = "void(*)(unsigned int)"
_SIG_GET_SHADER_IV = "void(*)(unsigned int, unsigned int, int*)"
_SIG_GET_SHADER_LOG = "void(*)(unsigned int, int, int*, char*)"
_SIG_CREATE_PROGRAM = "unsigned int(*)()"
_SIG_DELETE_PROGRAM = "void(*)(unsigned int)"
_SIG_ATTACH_SHADER = "void(*)(unsigned int, unsigned int)"
_SIG_LINK_PROGRAM = "void(*)(unsigned int)"
_SIG_GET_PROGRAM_IV = "void(*)(unsigned int, unsigned int, int*)"
_SIG_GET_PROGRAM_LOG = "void(*)(unsigned int, int, int*, char*)"
_SIG_USE_PROGRAM = "void(*)(unsigned int)"
_SIG_GET_LOC = "int(*)(unsigned int, const char*)"
_SIG_UNIFORM_1I = "void(*)(int, int)"
_SIG_UNIFORM_MAT4 = "void(*)(int, int, unsigned char, const float*)"
_SIG_BIND_BUFFER = "void(*)(unsigned int, unsigned int)"
_SIG_BUFFER_DATA = "void(*)(unsigned int, long long, const void*, unsigned int)"
_SIG_BIND_VAO = "void(*)(unsigned int)"
_SIG_ENABLE_ATTRIB = "void(*)(unsigned int)"
_SIG_ATTRIB_PTR = (
    "void(*)(unsigned int, int, unsigned int, unsigned char, int, const void*)"
)
_SIG_DRAW_ELEMENTS = "void(*)(unsigned int, int, unsigned int, const void*)"

_VERTEX_SHADER_SRC = b"""#version 330
uniform mat4 ProjMtx;
in vec2 Position;
in vec2 UV;
in vec4 Color;
out vec2 Frag_UV;
out vec4 Frag_Color;

void main() {
    Frag_UV = UV;
    Frag_Color = Color;
    gl_Position = ProjMtx * vec4(Position.xy, 0.0, 1.0);
}
"""

_FRAGMENT_SHADER_SRC = b"""#version 330
uniform sampler2D Texture;
in vec2 Frag_UV;
in vec4 Frag_Color;
out vec4 Out_Color;

void main() {
    Out_Color = Frag_Color * texture(Texture, Frag_UV.st);
}
"""

# Verified 64-bit struct layout of imgui_bundle's ImTextureData (1.93.x).
# imgui_bundle mis-binds ImTextureData.pixels as `uchar` (first byte) and
# get_pixels_array() hard-requires NumPy via nanobind::ndarray.
_TEX_OFF_UNIQUE_ID = 0  # int32
_TEX_OFF_STATUS = 4  # int32
_TEX_OFF_TEX_ID = 24  # uint32
_TEX_OFF_FORMAT = 28  # int32
_TEX_OFF_WIDTH = 32  # int32
_TEX_OFF_HEIGHT = 36  # int32
_TEX_OFF_BPP = 40  # int32
_TEX_OFF_PIXELS = 48  # uint8_t*


def _void_ptr(address: int) -> Any:
    return rl.ffi.cast("const void*", address)


def _read_texture_pixels_ptr(
    textures: Any,
    index: int,
    tex: imgui.ImTextureData,
) -> int:
    """Resolve ``tex->Pixels`` directly with fail-fast ABI validation."""
    if ctypes.sizeof(ctypes.c_void_p) != 8:
        raise RuntimeError(
            "GL3Renderer requires a 64-bit Python runtime to read ImTextureData.Pixels "
            "without NumPy."
        )
    vec_addr = int(textures.data_address())
    if vec_addr == 0:
        raise RuntimeError("ImGui textures vector returned NULL data_address().")
    tex_ptr = ctypes.c_uint64.from_address(vec_addr + index * 8).value
    if tex_ptr == 0:
        raise RuntimeError(f"ImGui texture entry #{index} pointer is NULL.")

    checks: tuple[tuple[str, int, int], ...] = (
        (
            "unique_id",
            ctypes.c_int32.from_address(tex_ptr + _TEX_OFF_UNIQUE_ID).value,
            tex.unique_id,
        ),
        (
            "status",
            ctypes.c_int32.from_address(tex_ptr + _TEX_OFF_STATUS).value,
            int(tex.status),
        ),
        (
            "tex_id",
            ctypes.c_uint32.from_address(tex_ptr + _TEX_OFF_TEX_ID).value,
            tex.tex_id,
        ),
        (
            "format",
            ctypes.c_int32.from_address(tex_ptr + _TEX_OFF_FORMAT).value,
            int(tex.format),
        ),
        (
            "width",
            ctypes.c_int32.from_address(tex_ptr + _TEX_OFF_WIDTH).value,
            tex.width,
        ),
        (
            "height",
            ctypes.c_int32.from_address(tex_ptr + _TEX_OFF_HEIGHT).value,
            tex.height,
        ),
        (
            "bytes_per_pixel",
            ctypes.c_int32.from_address(tex_ptr + _TEX_OFF_BPP).value,
            tex.bytes_per_pixel,
        ),
    )
    for field_name, actual, expected in checks:
        if actual != expected:
            raise RuntimeError(
                "ImTextureData ABI mismatch detected while reading pixels pointer "
                f"(field '{field_name}': got {actual}, expected {expected}). "
                "Verify the installed imgui-bundle version."
            )

    pixels_ptr = ctypes.c_uint64.from_address(tex_ptr + _TEX_OFF_PIXELS).value
    if pixels_ptr == 0:
        raise RuntimeError(
            f"ImTextureData #{tex.unique_id} has NULL Pixels pointer during upload."
        )
    first_byte = ctypes.c_uint8.from_address(pixels_ptr).value
    expected_first = tex.pixels
    if first_byte != expected_first:
        raise RuntimeError(
            "ImTextureData ABI mismatch detected while verifying first pixel byte "
            f"(got {first_byte}, expected {expected_first})."
        )
    return pixels_ptr


def _texture_gl_params(tex_format: imgui.ImTextureFormat) -> tuple[int, int, int]:
    """Return ``(internal_format, upload_format, unpack_alignment)`` for a format."""
    if tex_format == imgui.ImTextureFormat.rgba32:
        return GL_RGBA, GL_RGBA, 4
    if tex_format == imgui.ImTextureFormat.alpha8:
        return GL_RED, GL_RED, 1
    raise RuntimeError(f"Unsupported ImGui texture format: {tex_format!r}")


class GL3Renderer:
    """OpenGL 3.3 programmable-pipeline renderer for Dear ImGui."""

    def __init__(self) -> None:
        if not imgui.get_current_context():
            raise RuntimeError(
                "No valid ImGui context. Call imgui.create_context() and "
                "imgui.set_current_context() first."
            )
        self.io = imgui.get_io()
        self.io.delta_time = 1.0 / 60.0

        self._shader_handle = 0
        self._attrib_location_tex = -1
        self._attrib_proj_mtx = -1
        self._attrib_location_position = -1
        self._attrib_location_uv = -1
        self._attrib_location_color = -1
        self._vbo_handle = 0
        self._elements_handle = 0
        self._vao_handle = 0

        self._int1 = rl.ffi.new("int[1]")
        self._int2 = rl.ffi.new("int[2]")
        self._int4 = rl.ffi.new("int[4]")
        self._uint1 = rl.ffi.new("unsigned int[1]")
        self._swizzle_alpha = rl.ffi.new("int[4]", [GL_ONE, GL_ONE, GL_ONE, GL_RED])
        self._ortho_buf = rl.ffi.new("float[16]")

        self._load_gl_functions()
        self._create_device_objects()

        self.io.backend_flags |= int(imgui.BackendFlags_.renderer_has_textures)
        max_texture_size = self._get_int(GL_MAX_TEXTURE_SIZE)
        platform_io = imgui.get_platform_io()
        platform_io.renderer_texture_max_width = max_texture_size
        platform_io.renderer_texture_max_height = max_texture_size

    def _load_gl_functions(self) -> None:
        self._gl_enable = ffi.get_gl_func("glEnable", _SIG_ENABLE)
        self._gl_disable = ffi.get_gl_func("glDisable", _SIG_DISABLE)
        self._gl_is_enabled = ffi.get_gl_func("glIsEnabled", _SIG_IS_ENABLED)
        self._gl_get_integerv = ffi.get_gl_func("glGetIntegerv", _SIG_GET_INTV)
        self._gl_viewport = ffi.get_gl_func("glViewport", _SIG_VIEWPORT)
        self._gl_scissor = ffi.get_gl_func("glScissor", _SIG_SCISSOR)
        self._gl_blend_equation = ffi.get_gl_func("glBlendEquation", _SIG_BLEND_EQ)
        self._gl_blend_equation_separate = ffi.get_gl_func(
            "glBlendEquationSeparate", _SIG_BLEND_EQ_SEP
        )
        self._gl_blend_func_separate = ffi.get_gl_func(
            "glBlendFuncSeparate", _SIG_BLEND_FUNC_SEP
        )
        self._gl_polygon_mode = ffi.get_gl_func("glPolygonMode", _SIG_POLYGON_MODE)
        self._gl_active_texture = ffi.get_gl_func(
            "glActiveTexture", _SIG_ACTIVE_TEXTURE
        )
        self._gl_bind_texture = ffi.get_gl_func("glBindTexture", _SIG_BIND_TEXTURE)
        self._gl_gen_textures = ffi.get_gl_func("glGenTextures", _SIG_GEN_OBJECTS)
        self._gl_delete_textures = ffi.get_gl_func(
            "glDeleteTextures", _SIG_DELETE_OBJECTS
        )
        self._gl_tex_parameteri = ffi.get_gl_func("glTexParameteri", _SIG_TEX_PARAM_I)
        self._gl_tex_parameteriv = ffi.get_gl_func(
            "glTexParameteriv", _SIG_TEX_PARAM_IV
        )
        self._gl_pixel_storei = ffi.get_gl_func("glPixelStorei", _SIG_PIXEL_STORE)
        self._gl_tex_image_2d = ffi.get_gl_func("glTexImage2D", _SIG_TEX_IMAGE_2D)
        self._gl_tex_sub_image_2d = ffi.get_gl_func(
            "glTexSubImage2D", _SIG_TEX_SUB_IMAGE_2D
        )
        self._gl_create_shader = ffi.get_gl_func("glCreateShader", _SIG_CREATE_SHADER)
        self._gl_delete_shader = ffi.get_gl_func("glDeleteShader", _SIG_DELETE_SHADER)
        self._gl_shader_source = ffi.get_gl_func("glShaderSource", _SIG_SHADER_SOURCE)
        self._gl_compile_shader = ffi.get_gl_func(
            "glCompileShader", _SIG_COMPILE_SHADER
        )
        self._gl_get_shaderiv = ffi.get_gl_func("glGetShaderiv", _SIG_GET_SHADER_IV)
        self._gl_get_shader_info_log = ffi.get_gl_func(
            "glGetShaderInfoLog", _SIG_GET_SHADER_LOG
        )
        self._gl_create_program = ffi.get_gl_func(
            "glCreateProgram", _SIG_CREATE_PROGRAM
        )
        self._gl_delete_program = ffi.get_gl_func(
            "glDeleteProgram", _SIG_DELETE_PROGRAM
        )
        self._gl_attach_shader = ffi.get_gl_func("glAttachShader", _SIG_ATTACH_SHADER)
        self._gl_link_program = ffi.get_gl_func("glLinkProgram", _SIG_LINK_PROGRAM)
        self._gl_get_programiv = ffi.get_gl_func("glGetProgramiv", _SIG_GET_PROGRAM_IV)
        self._gl_get_program_info_log = ffi.get_gl_func(
            "glGetProgramInfoLog", _SIG_GET_PROGRAM_LOG
        )
        self._gl_use_program = ffi.get_gl_func("glUseProgram", _SIG_USE_PROGRAM)
        self._gl_get_uniform_location = ffi.get_gl_func(
            "glGetUniformLocation", _SIG_GET_LOC
        )
        self._gl_get_attrib_location = ffi.get_gl_func(
            "glGetAttribLocation", _SIG_GET_LOC
        )
        self._gl_uniform1i = ffi.get_gl_func("glUniform1i", _SIG_UNIFORM_1I)
        self._gl_uniform_matrix4fv = ffi.get_gl_func(
            "glUniformMatrix4fv", _SIG_UNIFORM_MAT4
        )
        self._gl_gen_buffers = ffi.get_gl_func("glGenBuffers", _SIG_GEN_OBJECTS)
        self._gl_delete_buffers = ffi.get_gl_func(
            "glDeleteBuffers", _SIG_DELETE_OBJECTS
        )
        self._gl_bind_buffer = ffi.get_gl_func("glBindBuffer", _SIG_BIND_BUFFER)
        self._gl_buffer_data = ffi.get_gl_func("glBufferData", _SIG_BUFFER_DATA)
        self._gl_gen_vertex_arrays = ffi.get_gl_func(
            "glGenVertexArrays", _SIG_GEN_OBJECTS
        )
        self._gl_delete_vertex_arrays = ffi.get_gl_func(
            "glDeleteVertexArrays", _SIG_DELETE_OBJECTS
        )
        self._gl_bind_vertex_array = ffi.get_gl_func("glBindVertexArray", _SIG_BIND_VAO)
        self._gl_enable_vertex_attrib_array = ffi.get_gl_func(
            "glEnableVertexAttribArray", _SIG_ENABLE_ATTRIB
        )
        self._gl_vertex_attrib_pointer = ffi.get_gl_func(
            "glVertexAttribPointer", _SIG_ATTRIB_PTR
        )
        self._gl_draw_elements = ffi.get_gl_func("glDrawElements", _SIG_DRAW_ELEMENTS)

    def _get_int(self, pname: int) -> int:
        self._int1[0] = 0
        self._gl_get_integerv(pname, self._int1)
        return int(self._int1[0])

    def _get_int2(self, pname: int) -> tuple[int, int]:
        self._int2[0] = 0
        self._int2[1] = 0
        self._gl_get_integerv(pname, self._int2)
        return int(self._int2[0]), int(self._int2[1])

    def _get_int4(self, pname: int) -> tuple[int, int, int, int]:
        for i in range(4):
            self._int4[i] = 0
        self._gl_get_integerv(pname, self._int4)
        return (
            int(self._int4[0]),
            int(self._int4[1]),
            int(self._int4[2]),
            int(self._int4[3]),
        )

    def _is_enabled(self, cap: int) -> bool:
        return bool(ffi.to_int(self._gl_is_enabled(cap)))

    def _compile_shader(self, shader_type: int, source: bytes, stage: str) -> int:
        handle = ffi.to_int(self._gl_create_shader(shader_type), unsigned=True)
        if handle == 0:
            raise RuntimeError(f"Failed to allocate ImGui {stage} shader.")
        src_cstr = rl.ffi.new("char[]", source)
        src_arr = rl.ffi.new("const char*[]", [src_cstr])
        self._gl_shader_source(handle, 1, src_arr, rl.ffi.NULL)
        self._gl_compile_shader(handle)

        self._int1[0] = 0
        self._gl_get_shaderiv(handle, GL_COMPILE_STATUS, self._int1)
        if int(self._int1[0]) == GL_FALSE:
            log = self._read_info_log(
                handle, self._gl_get_shaderiv, self._gl_get_shader_info_log
            )
            self._gl_delete_shader(handle)
            raise RuntimeError(f"Failed to compile ImGui {stage} shader:\n{log}")
        return handle

    def _read_info_log(self, handle: int, get_iv: Any, get_log: Any) -> str:
        self._int1[0] = 0
        get_iv(handle, GL_INFO_LOG_LENGTH, self._int1)
        length = int(self._int1[0])
        if length <= 1:
            return "<empty info log>"
        buf = rl.ffi.new(f"char[{length}]")
        get_log(handle, length, self._int1, buf)
        raw = rl.ffi.string(buf)
        text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw
        return text.strip()

    def _require_location(self, getter: Any, name: str, kind: str) -> int:
        loc = ffi.to_int(getter(self._shader_handle, name.encode("ascii")))
        if loc < 0:
            raise RuntimeError(f"Failed to locate ImGui shader {kind} '{name}'.")
        return loc

    def _create_device_objects(self) -> None:
        last_texture = self._get_int(GL_TEXTURE_BINDING_2D)
        last_array_buffer = self._get_int(GL_ARRAY_BUFFER_BINDING)
        last_vertex_array = self._get_int(GL_VERTEX_ARRAY_BINDING)

        vertex_shader = 0
        fragment_shader = 0
        try:
            vertex_shader = self._compile_shader(
                GL_VERTEX_SHADER, _VERTEX_SHADER_SRC, "vertex"
            )
            fragment_shader = self._compile_shader(
                GL_FRAGMENT_SHADER, _FRAGMENT_SHADER_SRC, "fragment"
            )
            program = ffi.to_int(self._gl_create_program(), unsigned=True)
            if program == 0:
                raise RuntimeError("Failed to allocate ImGui shader program.")
            self._shader_handle = program
            self._gl_attach_shader(program, vertex_shader)
            self._gl_attach_shader(program, fragment_shader)
            self._gl_link_program(program)

            self._int1[0] = 0
            self._gl_get_programiv(program, GL_LINK_STATUS, self._int1)
            if int(self._int1[0]) == GL_FALSE:
                log = self._read_info_log(
                    program, self._gl_get_programiv, self._gl_get_program_info_log
                )
                raise RuntimeError(f"Failed to link ImGui shader program:\n{log}")

            self._attrib_location_tex = self._require_location(
                self._gl_get_uniform_location, "Texture", "uniform"
            )
            self._attrib_proj_mtx = self._require_location(
                self._gl_get_uniform_location, "ProjMtx", "uniform"
            )
            self._attrib_location_position = self._require_location(
                self._gl_get_attrib_location, "Position", "attribute"
            )
            self._attrib_location_uv = self._require_location(
                self._gl_get_attrib_location, "UV", "attribute"
            )
            self._attrib_location_color = self._require_location(
                self._gl_get_attrib_location, "Color", "attribute"
            )

            self._uint1[0] = 0
            self._gl_gen_buffers(1, self._uint1)
            self._vbo_handle = int(self._uint1[0])
            self._uint1[0] = 0
            self._gl_gen_buffers(1, self._uint1)
            self._elements_handle = int(self._uint1[0])
            self._uint1[0] = 0
            self._gl_gen_vertex_arrays(1, self._uint1)
            self._vao_handle = int(self._uint1[0])

            self._gl_bind_vertex_array(self._vao_handle)
            self._gl_bind_buffer(GL_ARRAY_BUFFER, self._vbo_handle)

            self._gl_enable_vertex_attrib_array(self._attrib_location_position)
            self._gl_enable_vertex_attrib_array(self._attrib_location_uv)
            self._gl_enable_vertex_attrib_array(self._attrib_location_color)

            self._gl_vertex_attrib_pointer(
                self._attrib_location_position,
                2,
                GL_FLOAT,
                GL_FALSE,
                imgui.VERTEX_SIZE,
                _void_ptr(imgui.VERTEX_BUFFER_POS_OFFSET),
            )
            self._gl_vertex_attrib_pointer(
                self._attrib_location_uv,
                2,
                GL_FLOAT,
                GL_FALSE,
                imgui.VERTEX_SIZE,
                _void_ptr(imgui.VERTEX_BUFFER_UV_OFFSET),
            )
            self._gl_vertex_attrib_pointer(
                self._attrib_location_color,
                4,
                GL_UNSIGNED_BYTE,
                GL_TRUE,
                imgui.VERTEX_SIZE,
                _void_ptr(imgui.VERTEX_BUFFER_COL_OFFSET),
            )
        except BaseException:
            self._invalidate_device_objects()
            raise
        finally:
            if vertex_shader != 0:
                self._gl_delete_shader(vertex_shader)
            if fragment_shader != 0:
                self._gl_delete_shader(fragment_shader)
            self._gl_bind_texture(GL_TEXTURE_2D, last_texture)
            self._gl_bind_buffer(GL_ARRAY_BUFFER, last_array_buffer)
            self._gl_bind_vertex_array(last_vertex_array)

    def _update_textures(self) -> None:
        textures = imgui.get_platform_io().textures
        for index in range(len(textures)):
            tex = textures[index]
            if tex.status != imgui.ImTextureStatus.ok:
                self._update_texture(textures, index, tex)

    def _destroy_all_textures(self) -> None:
        textures = imgui.get_platform_io().textures
        for index in range(len(textures)):
            tex = textures[index]
            if tex.ref_count == 1:
                tex.set_status(imgui.ImTextureStatus.want_destroy)
                self._update_texture(textures, index, tex)

    def _update_texture(
        self,
        textures: Any,
        index: int,
        tex: imgui.ImTextureData,
    ) -> None:
        status = tex.status
        if status == imgui.ImTextureStatus.want_create:
            internal_fmt, upload_fmt, alignment = _texture_gl_params(tex.format)
            pixels_ptr = _read_texture_pixels_ptr(textures, index, tex)

            last_texture = self._get_int(GL_TEXTURE_BINDING_2D)
            last_row_length = self._get_int(GL_UNPACK_ROW_LENGTH)
            last_alignment = self._get_int(GL_UNPACK_ALIGNMENT)
            try:
                self._uint1[0] = 0
                self._gl_gen_textures(1, self._uint1)
                gl_tex_id = int(self._uint1[0])
                self._gl_bind_texture(GL_TEXTURE_2D, gl_tex_id)
                self._gl_tex_parameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
                self._gl_tex_parameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
                self._gl_tex_parameteri(
                    GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE
                )
                self._gl_tex_parameteri(
                    GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE
                )
                if tex.format == imgui.ImTextureFormat.alpha8:
                    self._gl_tex_parameteriv(
                        GL_TEXTURE_2D, GL_TEXTURE_SWIZZLE_RGBA, self._swizzle_alpha
                    )
                self._gl_pixel_storei(GL_UNPACK_ROW_LENGTH, 0)
                self._gl_pixel_storei(GL_UNPACK_ALIGNMENT, alignment)
                self._gl_tex_image_2d(
                    GL_TEXTURE_2D,
                    0,
                    internal_fmt,
                    tex.width,
                    tex.height,
                    0,
                    upload_fmt,
                    GL_UNSIGNED_BYTE,
                    _void_ptr(pixels_ptr),
                )
                tex.set_tex_id(gl_tex_id)
                tex.set_status(imgui.ImTextureStatus.ok)
            finally:
                self._gl_pixel_storei(GL_UNPACK_ROW_LENGTH, last_row_length)
                self._gl_pixel_storei(GL_UNPACK_ALIGNMENT, last_alignment)
                self._gl_bind_texture(GL_TEXTURE_2D, last_texture)

        elif status == imgui.ImTextureStatus.want_updates:
            _internal_fmt, upload_fmt, alignment = _texture_gl_params(tex.format)
            pixels_ptr = _read_texture_pixels_ptr(textures, index, tex)

            last_texture = self._get_int(GL_TEXTURE_BINDING_2D)
            last_row_length = self._get_int(GL_UNPACK_ROW_LENGTH)
            last_alignment = self._get_int(GL_UNPACK_ALIGNMENT)
            try:
                self._gl_bind_texture(GL_TEXTURE_2D, tex.tex_id)
                self._gl_pixel_storei(GL_UNPACK_ROW_LENGTH, tex.width)
                self._gl_pixel_storei(GL_UNPACK_ALIGNMENT, alignment)
                bpp = tex.bytes_per_pixel
                width = tex.width
                for rect in tex.updates:
                    offset = (rect.y * width + rect.x) * bpp
                    self._gl_tex_sub_image_2d(
                        GL_TEXTURE_2D,
                        0,
                        rect.x,
                        rect.y,
                        rect.w,
                        rect.h,
                        upload_fmt,
                        GL_UNSIGNED_BYTE,
                        _void_ptr(pixels_ptr + offset),
                    )
                tex.set_status(imgui.ImTextureStatus.ok)
            finally:
                self._gl_pixel_storei(GL_UNPACK_ROW_LENGTH, last_row_length)
                self._gl_pixel_storei(GL_UNPACK_ALIGNMENT, last_alignment)
                self._gl_bind_texture(GL_TEXTURE_2D, last_texture)

        elif status == imgui.ImTextureStatus.want_destroy:
            gl_tex_id = tex.tex_id
            if gl_tex_id != 0:
                self._uint1[0] = gl_tex_id
                self._gl_delete_textures(1, self._uint1)
            tex.set_tex_id(0)
            tex.set_status(imgui.ImTextureStatus.destroyed)

    def render(self, draw_data: imgui.ImDrawData) -> None:
        """Upload pending textures and render ImGui draw lists with GL3."""
        io = self.io
        display_width = float(io.display_size[0])
        display_height = float(io.display_size[1])
        scale_x = float(io.display_framebuffer_scale[0])
        scale_y = float(io.display_framebuffer_scale[1])
        fb_width = int(display_width * scale_x)
        fb_height = int(display_height * scale_y)

        self._update_textures()
        if fb_width <= 0 or fb_height <= 0 or display_width <= 0 or display_height <= 0:
            return

        draw_data.scale_clip_rects(io.display_framebuffer_scale)

        # Backup GL state
        last_active_texture = self._get_int(GL_ACTIVE_TEXTURE)
        self._gl_active_texture(GL_TEXTURE0)
        last_program = self._get_int(GL_CURRENT_PROGRAM)
        last_texture = self._get_int(GL_TEXTURE_BINDING_2D)
        last_array_buffer = self._get_int(GL_ARRAY_BUFFER_BINDING)
        last_element_array_buffer = self._get_int(GL_ELEMENT_ARRAY_BUFFER_BINDING)
        last_vertex_array = self._get_int(GL_VERTEX_ARRAY_BINDING)
        last_polygon_mode, _ = self._get_int2(GL_POLYGON_MODE)
        last_viewport = self._get_int4(GL_VIEWPORT)
        last_scissor_box = self._get_int4(GL_SCISSOR_BOX)
        last_blend_src_rgb = self._get_int(GL_BLEND_SRC_RGB)
        last_blend_dst_rgb = self._get_int(GL_BLEND_DST_RGB)
        last_blend_src_alpha = self._get_int(GL_BLEND_SRC_ALPHA)
        last_blend_dst_alpha = self._get_int(GL_BLEND_DST_ALPHA)
        last_blend_eq_rgb = self._get_int(GL_BLEND_EQUATION_RGB)
        last_blend_eq_alpha = self._get_int(GL_BLEND_EQUATION_ALPHA)
        last_enable_blend = self._is_enabled(GL_BLEND)
        last_enable_cull_face = self._is_enabled(GL_CULL_FACE)
        last_enable_depth_test = self._is_enabled(GL_DEPTH_TEST)
        last_enable_scissor_test = self._is_enabled(GL_SCISSOR_TEST)

        try:
            self._gl_enable(GL_BLEND)
            self._gl_blend_equation(GL_FUNC_ADD)
            self._gl_blend_func_separate(
                GL_SRC_ALPHA,
                GL_ONE_MINUS_SRC_ALPHA,
                GL_ONE,
                GL_ONE_MINUS_SRC_ALPHA,
            )
            self._gl_disable(GL_CULL_FACE)
            self._gl_disable(GL_DEPTH_TEST)
            self._gl_enable(GL_SCISSOR_TEST)
            self._gl_polygon_mode(GL_FRONT_AND_BACK, GL_FILL)
            self._gl_viewport(0, 0, fb_width, fb_height)

            ortho = self._ortho_buf
            ortho[0] = 2.0 / display_width
            ortho[1] = 0.0
            ortho[2] = 0.0
            ortho[3] = 0.0
            ortho[4] = 0.0
            ortho[5] = 2.0 / -display_height
            ortho[6] = 0.0
            ortho[7] = 0.0
            ortho[8] = 0.0
            ortho[9] = 0.0
            ortho[10] = -1.0
            ortho[11] = 0.0
            ortho[12] = -1.0
            ortho[13] = 1.0
            ortho[14] = 0.0
            ortho[15] = 1.0

            self._gl_use_program(self._shader_handle)
            self._gl_uniform1i(self._attrib_location_tex, 0)
            self._gl_uniform_matrix4fv(self._attrib_proj_mtx, 1, GL_FALSE, ortho)
            self._gl_bind_vertex_array(self._vao_handle)

            index_type = GL_UNSIGNED_SHORT if imgui.INDEX_SIZE == 2 else GL_UNSIGNED_INT
            for commands in draw_data.cmd_lists:
                vtx_bytes = commands.vtx_buffer.size() * imgui.VERTEX_SIZE
                idx_bytes = commands.idx_buffer.size() * imgui.INDEX_SIZE
                self._gl_bind_buffer(GL_ARRAY_BUFFER, self._vbo_handle)
                self._gl_buffer_data(
                    GL_ARRAY_BUFFER,
                    vtx_bytes,
                    _void_ptr(commands.vtx_buffer.data_address()),
                    GL_STREAM_DRAW,
                )
                self._gl_bind_buffer(GL_ELEMENT_ARRAY_BUFFER, self._elements_handle)
                self._gl_buffer_data(
                    GL_ELEMENT_ARRAY_BUFFER,
                    idx_bytes,
                    _void_ptr(commands.idx_buffer.data_address()),
                    GL_STREAM_DRAW,
                )

                for command in commands.cmd_buffer:
                    if command.elem_count == 0:
                        continue
                    x, y, z, w = command.clip_rect
                    if z <= x or w <= y:
                        continue
                    self._gl_bind_texture(GL_TEXTURE_2D, command.tex_ref.get_tex_id())
                    self._gl_scissor(
                        int(x),
                        int(fb_height - w),
                        int(z - x),
                        int(w - y),
                    )
                    self._gl_draw_elements(
                        GL_TRIANGLES,
                        command.elem_count,
                        index_type,
                        _void_ptr(command.idx_offset * imgui.INDEX_SIZE),
                    )
        finally:
            self._gl_use_program(last_program)
            self._gl_bind_texture(GL_TEXTURE_2D, last_texture)
            self._gl_active_texture(last_active_texture)
            self._gl_bind_vertex_array(last_vertex_array)
            self._gl_bind_buffer(GL_ARRAY_BUFFER, last_array_buffer)
            self._gl_bind_buffer(GL_ELEMENT_ARRAY_BUFFER, last_element_array_buffer)
            self._gl_blend_equation_separate(last_blend_eq_rgb, last_blend_eq_alpha)
            self._gl_blend_func_separate(
                last_blend_src_rgb,
                last_blend_dst_rgb,
                last_blend_src_alpha,
                last_blend_dst_alpha,
            )
            if last_enable_blend:
                self._gl_enable(GL_BLEND)
            else:
                self._gl_disable(GL_BLEND)
            if last_enable_cull_face:
                self._gl_enable(GL_CULL_FACE)
            else:
                self._gl_disable(GL_CULL_FACE)
            if last_enable_depth_test:
                self._gl_enable(GL_DEPTH_TEST)
            else:
                self._gl_disable(GL_DEPTH_TEST)
            if last_enable_scissor_test:
                self._gl_enable(GL_SCISSOR_TEST)
            else:
                self._gl_disable(GL_SCISSOR_TEST)
            self._gl_polygon_mode(GL_FRONT_AND_BACK, last_polygon_mode)
            self._gl_viewport(*last_viewport)
            self._gl_scissor(*last_scissor_box)

    def _invalidate_device_objects(self) -> None:
        if self._vao_handle > 0:
            self._uint1[0] = self._vao_handle
            self._gl_delete_vertex_arrays(1, self._uint1)
        if self._vbo_handle > 0:
            self._uint1[0] = self._vbo_handle
            self._gl_delete_buffers(1, self._uint1)
        if self._elements_handle > 0:
            self._uint1[0] = self._elements_handle
            self._gl_delete_buffers(1, self._uint1)
        self._vao_handle = 0
        self._vbo_handle = 0
        self._elements_handle = 0

        if self._shader_handle > 0:
            self._gl_delete_program(self._shader_handle)
            self._shader_handle = 0

    def shutdown(self) -> None:
        """Destroy ImGui textures and GL3 pipeline objects."""
        self._destroy_all_textures()
        self.io.backend_flags &= ~int(imgui.BackendFlags_.renderer_has_textures)
        self._invalidate_device_objects()
