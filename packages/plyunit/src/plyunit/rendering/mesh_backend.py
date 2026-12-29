"""Raylib adapter for native Rust 2D mesh submission (`plyunit._native.mesh`).

Mirrors :mod:`plyunit.rendering.ubr` while supporting indexed and unindexed
arbitrary vertex counts (`triangles` and `triangle_strip`), active custom
shaders from :class:`RenderState`, and dynamic VBO/EBO capacity growth.
"""

from __future__ import annotations

import contextlib
import logging
import weakref
from collections.abc import Mapping
from dataclasses import dataclass

import raylib as rl

from plyunit.core.types import ColorType, Vec2Type
from plyunit.handler import RenderTexture, Shader, Texture2D
from plyunit.native import NativeMeshGeometry, NativeMeshModule, load_mesh
from plyunit.utils import ffi

__all__ = (
    "DEFAULT_MAX_MESH_INDICES",
    "DEFAULT_MAX_MESH_VERTICES",
    "MeshBackend",
    "NativeMeshGeometry",
    "NativeMeshModule",
)

logger = logging.getLogger(__name__)

DEFAULT_MAX_MESH_VERTICES = 16384
DEFAULT_MAX_MESH_INDICES = 49152
_MAX_CUSTOM_SHADERS = 256

_GL_TEXTURE0 = 0x84C0
_GL_TEXTURE_2D = 0x0DE1
_GL_ELEMENT_ARRAY_BUFFER = 0x8893
_GL_TRIANGLES = 0x0004
_GL_TRIANGLE_STRIP = 0x0005
_GL_UNSIGNED_INT = 0x1405
_RL_FLOAT = 0x1406
_RL_UNSIGNED_BYTE = 0x1401
_SHADER_LOC_COUNT = 32
_SAMPLER_UNIFORM = b"texture0"
_WHITE = (1.0, 1.0, 1.0, 1.0)

_RLGL_SYMBOLS: Mapping[str, str] = {
    "rl_load_vertex_array": "rlLoadVertexArray",
    "rl_enable_vertex_array": "rlEnableVertexArray",
    "rl_disable_vertex_array": "rlDisableVertexArray",
    "rl_unload_vertex_array": "rlUnloadVertexArray",
    "rl_load_vertex_buffer": "rlLoadVertexBuffer",
    "rl_load_vertex_buffer_element": "rlLoadVertexBufferElement",
    "rl_update_vertex_buffer": "rlUpdateVertexBuffer",
    "rl_unload_vertex_buffer": "rlUnloadVertexBuffer",
    "rl_set_vertex_attribute": "rlSetVertexAttribute",
    "rl_enable_vertex_attribute": "rlEnableVertexAttribute",
}

_GL_SYMBOLS: Mapping[str, str] = {
    "gl_bind_vertex_array": "glBindVertexArray",
    "gl_bind_buffer": "glBindBuffer",
    "gl_active_texture": "glActiveTexture",
    "gl_bind_texture": "glBindTexture",
    "gl_draw_elements": "glDrawElements",
    "gl_draw_arrays": "glDrawArrays",
    "gl_uniform1i": "glUniform1i",
}


@dataclass(frozen=True, slots=True)
class _MeshShaderState:
    shader_id: int
    sampler_loc: int
    loc_mvp: int
    loc_diff: int
    uniform_vec4: int
    white: object


def _rlgl_address(name: str) -> int:
    symbol: object | None = getattr(rl.rl, name, None)
    if symbol is None:
        raise AttributeError(f"rlgl symbol missing: {name}")
    return ffi.address_of(symbol)


def _query_sampler_location(shader_id: int, fallback_loc: int) -> int:
    try:
        get_location = ffi.get_gl_func(
            "glGetUniformLocation", "int(*)(unsigned int, const char *)"
        )
        use_program = ffi.get_gl_func("glUseProgram", "void(*)(unsigned int)")
    except RuntimeError:
        return fallback_loc
    use_program(shader_id)
    location = ffi.to_int(get_location(shader_id, _SAMPLER_UNIFORM))
    use_program(0)
    return location


def _resolve_default_shader_state() -> _MeshShaderState:
    shader_id = int(rl.rlGetShaderIdDefault())
    locs = [
        int(v) for v in rl.ffi.unpack(rl.rlGetShaderLocsDefault(), _SHADER_LOC_COUNT)
    ]
    return _MeshShaderState(
        shader_id=shader_id,
        sampler_loc=_query_sampler_location(shader_id, locs[rl.SHADER_LOC_MAP_ALBEDO]),
        loc_mvp=locs[rl.SHADER_LOC_MATRIX_MVP],
        loc_diff=locs[rl.SHADER_LOC_COLOR_DIFFUSE],
        uniform_vec4=rl.SHADER_UNIFORM_VEC4,
        white=ffi.new_float_buffer(_WHITE),
    )


def _resolve_custom_shader_state(
    shader: Shader, white_buf: object
) -> _MeshShaderState | None:
    raw = shader.raw_shader
    if not shader._valid or raw is None or raw.id <= 0:
        return None
    shader_id = int(raw.id)
    locs = [int(v) for v in rl.ffi.unpack(raw.locs, _SHADER_LOC_COUNT)]
    return _MeshShaderState(
        shader_id=shader_id,
        sampler_loc=_query_sampler_location(shader_id, locs[rl.SHADER_LOC_MAP_ALBEDO]),
        loc_mvp=locs[rl.SHADER_LOC_MATRIX_MVP],
        loc_diff=locs[rl.SHADER_LOC_COLOR_DIFFUSE],
        uniform_vec4=rl.SHADER_UNIFORM_VEC4,
        white=white_buf,
    )


def _bind_dispatch(ext: NativeMeshModule, *, sampler_loc: int) -> None:
    dispatch: dict[str, int] = {
        **{key: _rlgl_address(name) for key, name in _RLGL_SYMBOLS.items()},
        **{key: ffi.proc_address(name) for key, name in _GL_SYMBOLS.items()},
        "rl_float": _RL_FLOAT,
        "rl_unsigned_byte": _RL_UNSIGNED_BYTE,
        "sampler_uniform_loc": sampler_loc,
        "gl_texture0": _GL_TEXTURE0,
        "gl_texture_2d": _GL_TEXTURE_2D,
        "gl_element_array_buffer": _GL_ELEMENT_ARRAY_BUFFER,
        "gl_triangles": _GL_TRIANGLES,
        "gl_triangle_strip": _GL_TRIANGLE_STRIP,
        "gl_unsigned_int": _GL_UNSIGNED_INT,
    }
    ext.set_rlgl(dispatch)
    if not ext.has_rlgl():
        raise RuntimeError("mesh set_rlgl did not stick (has_rlgl==0)")


def _prepare_shader(state: _MeshShaderState) -> None:
    rl.rlDrawRenderBatchActive()
    rl.rlEnableShader(state.shader_id)
    mvp = rl.MatrixMultiply(rl.rlGetMatrixModelview(), rl.rlGetMatrixProjection())
    if state.loc_mvp >= 0:
        rl.rlSetUniformMatrix(state.loc_mvp, mvp)
    if state.loc_diff >= 0:
        rl.rlSetUniform(state.loc_diff, state.white, state.uniform_vec4, 1)
    rl.rlDisableBackfaceCulling()
    rl.rlEnableColorBlend()


def _next_capacity(current: int, needed: int) -> int:
    cap = max(current, 64)
    while cap < needed:
        cap *= 2
    return cap


class MeshBackend:
    """Native Rust mesh VAO/VBO/EBO uploader & raw GL draw dispatcher."""

    def __init__(
        self,
        *,
        max_vertices: int = DEFAULT_MAX_MESH_VERTICES,
        max_indices: int = DEFAULT_MAX_MESH_INDICES,
    ) -> None:
        if (
            isinstance(max_vertices, bool)
            or not isinstance(max_vertices, int)
            or max_vertices <= 0
        ):
            raise ValueError("max_vertices must be a positive integer")
        if (
            isinstance(max_indices, bool)
            or not isinstance(max_indices, int)
            or max_indices <= 0
        ):
            raise ValueError("max_indices must be a positive integer")
        self._max_vertices = max_vertices
        self._max_indices = max_indices
        self._ext: NativeMeshModule | None = None
        self._default_shader: _MeshShaderState | None = None
        self._custom_shaders: dict[
            tuple[int, int], tuple[weakref.ref[Shader] | None, _MeshShaderState]
        ] = {}

    @property
    def is_ready(self) -> bool:
        return self._ext is not None and bool(self._ext.mesh_is_ready())

    @property
    def capacity(self) -> tuple[int, int]:
        if self._ext is None:
            return (0, 0)
        return self._ext.mesh_capacity()

    def init(
        self,
        *,
        max_vertices: int | None = None,
        max_indices: int | None = None,
    ) -> None:
        """Bind native rlgl/GL dispatch and allocate initial mesh GPU buffers."""
        req_v = self._max_vertices if max_vertices is None else max_vertices
        req_i = self._max_indices if max_indices is None else max_indices
        if isinstance(req_v, bool) or not isinstance(req_v, int) or req_v <= 0:
            raise ValueError("max_vertices must be a positive integer")
        if isinstance(req_i, bool) or not isinstance(req_i, int) or req_i <= 0:
            raise ValueError("max_indices must be a positive integer")
        if self._ext is not None and self._ext.mesh_is_ready():
            return

        ext = load_mesh()
        shader = _resolve_default_shader_state()
        _bind_dispatch(ext, sampler_loc=shader.sampler_loc)
        try:
            ext.mesh_init(req_v, req_i)
            if not ext.mesh_is_ready():
                raise RuntimeError("mesh_init reported not ready")
        except BaseException:
            with contextlib.suppress(Exception):
                ext.mesh_shutdown()
            raise
        self._max_vertices = req_v
        self._max_indices = req_i
        self._ext = ext
        self._default_shader = shader
        self._custom_shaders.clear()

    def shutdown(self) -> None:
        """Release native VAO/VBO/EBO handles idempotently."""
        if self._ext is not None:
            with contextlib.suppress(Exception):
                self._ext.mesh_shutdown()
        self._ext = None
        self._default_shader = None
        self._custom_shaders.clear()

    def resolve_texture_id(self, texture: Texture2D | RenderTexture | None) -> int:
        """Return GPU texture ID, or raylib's 1x1 white default texture if None."""
        if texture is None:
            return int(rl.rlGetTextureIdDefault())
        if not isinstance(texture, (Texture2D, RenderTexture)):
            raise TypeError("MeshBackend requires a Texture2D, RenderTexture, or None")
        return int(texture.raw_texture.id)

    def _shader_state_for(
        self, active_shader: Shader | None
    ) -> tuple[_MeshShaderState, bool]:
        assert self._default_shader is not None
        if active_shader is None:
            return self._default_shader, False
        raw = active_shader.raw_shader
        if not active_shader._valid or raw is None or raw.id <= 0:
            return self._default_shader, False
        key = (id(active_shader), int(raw.id))
        cached = self._custom_shaders.get(key)
        if cached is not None:
            ref, state = cached
            if ref is None or ref() is active_shader:
                return state, True
            self._custom_shaders.pop(key, None)
        resolved = _resolve_custom_shader_state(
            active_shader, self._default_shader.white
        )
        if resolved is None:
            return self._default_shader, False
        if len(self._custom_shaders) >= _MAX_CUSTOM_SHADERS:
            stale = [
                k
                for k, (r, _) in self._custom_shaders.items()
                if r is not None and r() is None
            ]
            for k in stale:
                self._custom_shaders.pop(k, None)
            if len(self._custom_shaders) >= _MAX_CUSTOM_SHADERS:
                self._custom_shaders.pop(next(iter(self._custom_shaders)), None)
        cache = self._custom_shaders
        try:
            shader_ref: weakref.ref[Shader] | None = weakref.ref(
                active_shader, lambda _ref, k=key: cache.pop(k, None)
            )
        except TypeError:
            shader_ref = None
        cache[key] = (shader_ref, resolved)
        return resolved, True

    def submit(
        self,
        geometry: NativeMeshGeometry,
        *,
        pos: Vec2Type,
        origin: Vec2Type = (0.0, 0.0),
        scale: Vec2Type = (1.0, 1.0),
        rotation: float = 0.0,
        tint: ColorType = (255, 255, 255, 255),
        texture: Texture2D | RenderTexture | None = None,
        active_shader: Shader | None = None,
    ) -> None:
        """Transform and draw one ``NativeMeshGeometry`` natively."""
        n_verts = geometry.vertex_count
        n_indices = geometry.index_count
        if n_verts == 0 or (n_indices == 0 and n_verts < 3):
            return
        if self._ext is None or self._default_shader is None:
            self.init()
        assert self._ext is not None and self._default_shader is not None

        cap_v, cap_i = self._ext.mesh_capacity()
        need_i = max(n_indices, 3)
        if n_verts > cap_v or need_i > cap_i:
            new_v = _next_capacity(cap_v, n_verts)
            new_i = _next_capacity(cap_i, need_i)
            self._ext.mesh_resize(new_v, new_i)
            self._max_vertices = new_v
            self._max_indices = new_i

        tex_id = self.resolve_texture_id(texture)
        shader_state, keep_shader_enabled = self._shader_state_for(active_shader)
        default_loc = self._default_shader.sampler_loc

        if shader_state.sampler_loc != default_loc:
            self._ext.set_sampler_loc(shader_state.sampler_loc)
        try:
            _prepare_shader(shader_state)
            self._ext.mesh_submit(
                geometry,
                float(pos[0]),
                float(pos[1]),
                float(origin[0]),
                float(origin[1]),
                float(scale[0]),
                float(scale[1]),
                float(rotation),
                int(tint[0]),
                int(tint[1]),
                int(tint[2]),
                int(tint[3]),
                tex_id,
            )
        finally:
            if shader_state.sampler_loc != default_loc:
                self._ext.set_sampler_loc(default_loc)
            if not keep_shader_enabled:
                rl.rlDisableShader()
