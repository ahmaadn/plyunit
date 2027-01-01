"""OpenGL 3.3 renderer backend for Dear ImGui backed by ``plyunit._native.imgui``.

Resolves GL entry points through ``plyunit.utils.ffi`` (``rlGetProcAddress``)
and delegates GL state backup/restore, texture uploads (``RGBA32`` & ``Alpha8``),
ABI-checked ``ImTextureData.Pixels`` access, and draw-list submission to Rust.
"""

from __future__ import annotations

from imgui_bundle import imgui

from plyunit.native import load_imgui
from plyunit.utils import ffi

__all__ = ("GL3Renderer",)

_REQUIRED_GL_FUNCS: tuple[str, ...] = (
    "glEnable",
    "glDisable",
    "glIsEnabled",
    "glGetIntegerv",
    "glViewport",
    "glScissor",
    "glBlendEquation",
    "glBlendEquationSeparate",
    "glBlendFuncSeparate",
    "glPolygonMode",
    "glActiveTexture",
    "glBindTexture",
    "glGenTextures",
    "glDeleteTextures",
    "glTexParameteri",
    "glTexParameteriv",
    "glPixelStorei",
    "glTexImage2D",
    "glTexSubImage2D",
    "glCreateShader",
    "glDeleteShader",
    "glShaderSource",
    "glCompileShader",
    "glGetShaderiv",
    "glGetShaderInfoLog",
    "glCreateProgram",
    "glDeleteProgram",
    "glAttachShader",
    "glLinkProgram",
    "glGetProgramiv",
    "glGetProgramInfoLog",
    "glUseProgram",
    "glGetUniformLocation",
    "glGetAttribLocation",
    "glUniform1i",
    "glUniformMatrix4fv",
    "glGenBuffers",
    "glDeleteBuffers",
    "glBindBuffer",
    "glBufferData",
    "glGenVertexArrays",
    "glDeleteVertexArrays",
    "glBindVertexArray",
    "glEnableVertexAttribArray",
    "glVertexAttribPointer",
    "glDrawElements",
)


def _collect_gl_dispatch() -> dict[str, int]:
    return {name: ffi.proc_address(name) for name in _REQUIRED_GL_FUNCS}


class GL3Renderer:
    """Thin wrapper over Rust ``plyunit._native.imgui.NativeImGuiGL3``."""

    def __init__(self) -> None:
        if not imgui.get_current_context():
            raise RuntimeError(
                "No valid ImGui context. Call imgui.create_context() and "
                "imgui.set_current_context() first."
            )
        native_imgui = load_imgui()
        self.io = imgui.get_io()
        self.io.delta_time = 1.0 / 60.0

        self._native = native_imgui.NativeImGuiGL3(
            _collect_gl_dispatch(),
            imgui.VERTEX_SIZE,
            imgui.VERTEX_BUFFER_POS_OFFSET,
            imgui.VERTEX_BUFFER_UV_OFFSET,
            imgui.VERTEX_BUFFER_COL_OFFSET,
            imgui.INDEX_SIZE,
        )

        self.io.backend_flags |= int(imgui.BackendFlags_.renderer_has_textures)
        platform_io = imgui.get_platform_io()
        platform_io.renderer_texture_max_width = self._native.max_texture_size
        platform_io.renderer_texture_max_height = self._native.max_texture_size

    def _update_textures(self) -> None:
        self._native.update_textures(imgui.get_platform_io().textures)

    def render(self, draw_data: imgui.ImDrawData) -> None:
        """Upload pending textures and submit ImGui draw lists in native Rust."""
        io = self.io
        display_width = float(io.display_size[0])
        display_height = float(io.display_size[1])
        scale_x = float(io.display_framebuffer_scale[0])
        scale_y = float(io.display_framebuffer_scale[1])
        self._native.render(
            draw_data,
            imgui.get_platform_io().textures,
            display_width,
            display_height,
            scale_x,
            scale_y,
        )

    def shutdown(self) -> None:
        """Destroy ImGui textures and GL3 pipeline objects."""
        self._native.shutdown(imgui.get_platform_io().textures)
        self.io.backend_flags &= ~int(imgui.BackendFlags_.renderer_has_textures)
