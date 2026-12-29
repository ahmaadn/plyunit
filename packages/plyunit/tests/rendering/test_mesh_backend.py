"""Tests for MeshBackend rendering adapter."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from plyunit.handler import Shader, Texture2D
from plyunit.rendering.mesh_backend import (
    MeshBackend,
    _next_capacity,
    _resolve_custom_shader_state,
)


def _make_fake_mesh_ext(*, cap_v: int = 64, cap_i: int = 128) -> MagicMock:
    ext = MagicMock()
    ext.has_rlgl.return_value = True
    ext.mesh_is_ready.return_value = False

    def _init(v: int, i: int) -> None:
        ext.mesh_is_ready.return_value = True
        ext.mesh_capacity.return_value = (v, i)

    ext.mesh_init.side_effect = _init
    ext.mesh_capacity.return_value = (cap_v, cap_i)

    def _resize(v: int, i: int) -> None:
        ext.mesh_capacity.return_value = (v, i)

    ext.mesh_resize.side_effect = _resize
    return ext


def test_mesh_backend_validation_and_capacity() -> None:
    assert _next_capacity(0, 10) == 64
    assert _next_capacity(64, 200) == 256

    with pytest.raises(ValueError, match="max_vertices"):
        MeshBackend(max_vertices=0)
    with pytest.raises(ValueError, match="max_vertices"):
        MeshBackend(max_vertices=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="max_indices"):
        MeshBackend(max_indices=0)

    mb = MeshBackend()
    assert mb.is_ready is False
    assert mb.capacity == (0, 0)
    with pytest.raises(ValueError, match="max_vertices"):
        mb.init(max_vertices=-1)
    with pytest.raises(ValueError, match="max_indices"):
        mb.init(max_indices=-1)


def test_mesh_backend_init_submit_resize_shader_and_shutdown() -> None:
    ext = _make_fake_mesh_ext()
    fake_shader_state = SimpleNamespace(
        shader_id=1,
        sampler_loc=5,
        loc_mvp=0,
        loc_diff=1,
        uniform_vec4=2,
        white=object(),
    )
    custom_shader_state = SimpleNamespace(
        shader_id=9,
        sampler_loc=8,
        loc_mvp=0,
        loc_diff=1,
        uniform_vec4=2,
        white=fake_shader_state.white,
    )
    with (
        patch("plyunit.rendering.mesh_backend.load_mesh", return_value=ext),
        patch(
            "plyunit.rendering.mesh_backend._resolve_default_shader_state",
            return_value=fake_shader_state,
        ),
        patch("plyunit.rendering.mesh_backend._bind_dispatch"),
        patch("plyunit.rendering.mesh_backend._prepare_shader"),
        patch(
            "plyunit.rendering.mesh_backend._resolve_custom_shader_state",
            return_value=custom_shader_state,
        ),
        patch("plyunit.rendering.mesh_backend.rl.rlGetTextureIdDefault", return_value=1),
        patch("plyunit.rendering.mesh_backend.rl.rlDisableShader") as mock_disable,
    ):
        mb = MeshBackend(max_vertices=64, max_indices=128)
        mb.init()
        assert mb.is_ready is True
        assert mb.capacity == (64, 128)
        # Idempotent init
        mb.init()
        ext.mesh_init.assert_called_once()

        # Empty geometry skipped
        empty_geom = SimpleNamespace(vertex_count=0, index_count=0)
        mb.submit(empty_geom, pos=(0.0, 0.0))  # type: ignore[arg-type]
        ext.mesh_submit.assert_not_called()

        # Large geometry triggers resize + default shader
        geom = SimpleNamespace(vertex_count=100, index_count=200)
        mb.submit(geom, pos=(10.0, 20.0))  # type: ignore[arg-type]
        ext.mesh_resize.assert_called_once_with(128, 256)
        ext.mesh_submit.assert_called_once()
        mock_disable.assert_called_once()

        # Texture validation
        tex = MagicMock(spec=Texture2D)
        tex.raw_texture = SimpleNamespace(id=55)
        assert mb.resolve_texture_id(tex) == 55
        assert mb.resolve_texture_id(None) == 1
        with pytest.raises(TypeError, match="Texture2D"):
            mb.resolve_texture_id("bad")  # type: ignore[arg-type]

        # Custom shader cached & keeps shader enabled
        shader = MagicMock(spec=Shader)
        shader._valid = True
        shader.raw_shader = SimpleNamespace(id=9, locs=None)
        mock_disable.reset_mock()
        mb.submit(geom, pos=(0.0, 0.0), active_shader=shader)  # type: ignore[arg-type]
        mb.submit(geom, pos=(1.0, 1.0), active_shader=shader)  # type: ignore[arg-type]
        mock_disable.assert_not_called()
        assert ext.set_sampler_loc.call_count == 4  # set + restore twice

        # Shutdown idempotent
        mb.shutdown()
        assert mb.is_ready is False
        mb.shutdown()


def test_resolve_custom_shader_state_invalid() -> None:
    shader = MagicMock(spec=Shader)
    shader._valid = False
    shader.raw_shader = None
    assert _resolve_custom_shader_state(shader, object()) is None


def test_mesh_backend_gl_helpers_and_failure_paths() -> None:
    from plyunit.rendering import mesh_backend as mb_mod

    # _rlgl_address missing and found
    fake_rl = SimpleNamespace(
        rl=SimpleNamespace(**{sym: object() for sym in mb_mod._RLGL_SYMBOLS.values()}),
        SHADER_LOC_MAP_ALBEDO=0,
        SHADER_LOC_MATRIX_MVP=1,
        SHADER_LOC_COLOR_DIFFUSE=2,
        SHADER_UNIFORM_VEC4=3,
        ffi=SimpleNamespace(unpack=lambda _ptr, n: [0] * n),
        rlGetShaderIdDefault=lambda: 7,
        rlGetShaderLocsDefault=lambda: object(),
        rlDrawRenderBatchActive=MagicMock(),
        rlEnableShader=MagicMock(),
        MatrixMultiply=lambda a, b: (a, b),
        rlGetMatrixModelview=lambda: "mv",
        rlGetMatrixProjection=lambda: "proj",
        rlSetUniformMatrix=MagicMock(),
        rlSetUniform=MagicMock(),
        rlDisableBackfaceCulling=MagicMock(),
        rlEnableColorBlend=MagicMock(),
        rlGetTextureIdDefault=lambda: 1,
        rlDisableShader=MagicMock(),
    )
    fake_ffi = SimpleNamespace(
        address_of=lambda _sym: 1234,
        proc_address=lambda _name: 5678,
        get_gl_func=MagicMock(side_effect=RuntimeError("no gl")),
        to_int=lambda v: int(v),
        new_float_buffer=lambda vals: list(vals),
    )

    with (
        patch.object(mb_mod, "rl", fake_rl),
        patch.object(mb_mod, "ffi", fake_ffi),
    ):
        assert mb_mod._rlgl_address("rlLoadVertexArray") == 1234
        with pytest.raises(AttributeError, match="rlgl symbol missing"):
            mb_mod._rlgl_address("doesNotExist")

        # Fallback when get_gl_func raises RuntimeError
        assert mb_mod._query_sampler_location(7, 9) == 9

        # Success path for _query_sampler_location
        fake_ffi.get_gl_func.side_effect = [
            lambda _sid, _name: 11,
            lambda _sid: None,
        ]
        assert mb_mod._query_sampler_location(7, 9) == 11

        # Default and custom shader states
        fake_ffi.get_gl_func.side_effect = RuntimeError("no gl")
        state = mb_mod._resolve_default_shader_state()
        assert state.shader_id == 7
        assert state.sampler_loc == 0

        custom = MagicMock(spec=Shader)
        custom._valid = True
        custom.raw_shader = SimpleNamespace(id=12, locs=object())
        custom_state = mb_mod._resolve_custom_shader_state(custom, state.white)
        assert custom_state is not None
        assert custom_state.shader_id == 12

        # _prepare_shader sets uniforms
        mb_mod._prepare_shader(state)
        fake_rl.rlEnableShader.assert_called_once_with(7)
        fake_rl.rlSetUniformMatrix.assert_called_once()
        fake_rl.rlSetUniform.assert_called_once()

        # _bind_dispatch failure when has_rlgl() stays False
        ext = MagicMock()
        ext.has_rlgl.return_value = False
        with pytest.raises(RuntimeError, match="has_rlgl==0"):
            mb_mod._bind_dispatch(ext, sampler_loc=0)

        # _bind_dispatch success
        ext.has_rlgl.return_value = True
        mb_mod._bind_dispatch(ext, sampler_loc=0)
        ext.set_rlgl.assert_called()

        # MeshBackend.init failure calls mesh_shutdown
        ext_fail = MagicMock()
        ext_fail.has_rlgl.return_value = True
        ext_fail.mesh_is_ready.return_value = False
        with patch.object(mb_mod, "load_mesh", return_value=ext_fail):
            mb = MeshBackend(max_vertices=64, max_indices=128)
            with pytest.raises(RuntimeError, match="not ready"):
                mb.init()
            ext_fail.mesh_shutdown.assert_called_once()

        # Lazy init in submit + invalid active_shader falls back to default
        ext_ok = _make_fake_mesh_ext()
        with patch.object(mb_mod, "load_mesh", return_value=ext_ok):
            mb = MeshBackend(max_vertices=64, max_indices=128)
            geom = SimpleNamespace(vertex_count=3, index_count=3)
            bad_shader = MagicMock(spec=Shader)
            bad_shader._valid = False
            bad_shader.raw_shader = None
            mb.submit(geom, pos=(0.0, 0.0), active_shader=bad_shader)  # type: ignore[arg-type]
            ext_ok.mesh_init.assert_called_once()
            ext_ok.mesh_submit.assert_called_once()


def test_mesh_backend_custom_shader_cache_evicts_on_gc() -> None:
    """Regression: GC'd custom shaders must be evicted from _custom_shaders."""
    import gc

    ext = _make_fake_mesh_ext()
    fake_default = SimpleNamespace(
        shader_id=1,
        sampler_loc=5,
        loc_mvp=0,
        loc_diff=1,
        uniform_vec4=2,
        white=object(),
    )
    fake_custom = SimpleNamespace(
        shader_id=9,
        sampler_loc=8,
        loc_mvp=0,
        loc_diff=1,
        uniform_vec4=2,
        white=fake_default.white,
    )

    class _WeakShader:
        def __init__(self, raw_id: int) -> None:
            self._valid = True
            self.raw_shader = SimpleNamespace(id=raw_id, locs=None)

    with (
        patch("plyunit.rendering.mesh_backend.load_mesh", return_value=ext),
        patch(
            "plyunit.rendering.mesh_backend._resolve_default_shader_state",
            return_value=fake_default,
        ),
        patch("plyunit.rendering.mesh_backend._bind_dispatch"),
        patch(
            "plyunit.rendering.mesh_backend._resolve_custom_shader_state",
            new=lambda _shader, _white: fake_custom,
        ),
    ):
        mb = MeshBackend(max_vertices=64, max_indices=128)
        mb.init()
        shader: _WeakShader | None = _WeakShader(raw_id=9)
        state, is_custom = mb._shader_state_for(shader)  # type: ignore[arg-type]
        assert is_custom is True
        assert state is fake_custom
        assert len(mb._custom_shaders) == 1

        shader = None
        gc.collect()
        assert len(mb._custom_shaders) == 0
