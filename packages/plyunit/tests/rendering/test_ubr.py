"""Native batch tests using the canonical raylib renderer and NativeBuffer."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import plyunit.rendering.ubr as ubr_module
from plyunit.handler import RenderTexture, Texture2D
from plyunit.native import load_batch, load_buffer
from plyunit.rendering import Canvas2D, canvas


def _frame_arrays(size: int = 3) -> dict[str, object]:
    """Build native-typed contiguous NativeBuffers accepted by ``submit_frame``."""
    nb = load_buffer().NativeBuffer
    return {
        "pos_xy": nb.zeros("f32", (size, 2)),
        "size_wh": nb.full("f32", (size, 2), 1.0),
        "origin_xy": nb.zeros("f32", (size, 2)),
        "rotation_deg": nb.zeros("f32", (size,)),
        "rgba": nb.full("u8", (size, 4), 255),
        "uv_rect": nb.full("f32", (size, 4), 1.0),
        "run_starts": nb.from_sequence("i32", [0, 2]),
        "run_counts": nb.from_sequence("i32", [2, 1]),
        "run_tex_ids": nb.from_sequence("u32", [4, 5]),
    }


def _live_batch(
    monkeypatch: pytest.MonkeyPatch, capacity: int = 8
) -> tuple[ubr_module.UnifiedBufferBatch, MagicMock]:
    batch = ubr_module.UnifiedBufferBatch(max_sprites=capacity)
    ext = MagicMock(spec=load_batch())
    batch._ext = ext
    batch._shader = SimpleNamespace()
    batch._capacity = capacity
    monkeypatch.setattr(ubr_module, "_prepare_shader", MagicMock())
    monkeypatch.setattr(ubr_module, "rl", SimpleNamespace(rlDisableShader=MagicMock()))
    return batch, ext


def test_canvas_class_exposes_module_functions() -> None:
    result = Canvas2D()
    assert isinstance(result, Canvas2D)
    assert result.draw_circle is canvas.draw_circle


def test_batch_initial_capacity_is_zero() -> None:
    batch = ubr_module.UnifiedBufferBatch()
    assert isinstance(batch, ubr_module.UnifiedBufferBatch)
    assert batch.capacity == 0


def test_texture_id_uses_native_name_not_asset_id() -> None:
    batch = ubr_module.UnifiedBufferBatch()
    raw = SimpleNamespace(id=42, width=32, height=16, format=7)
    root = Texture2D.from_raw(raw, texture_id="sprites")
    region = root.derive(
        texture_id="hero", parent_id="sprites", source_rect=(1.0, 2.0, 8.0, 8.0)
    )
    assert root.texture_id == "sprites"
    assert region.texture_id == "hero"
    assert batch.texture_id(root) == 42
    assert batch.texture_id(region) == 42
    assert batch.capacity == 0


def test_texture_id_handles_render_target_attachment() -> None:
    batch = ubr_module.UnifiedBufferBatch()
    raw = SimpleNamespace(
        id=100, texture=SimpleNamespace(id=9, width=64, height=64, format=7)
    )
    target = RenderTexture(raw)
    assert batch.texture_id(target) == 9
    assert batch.texture_id(target.texture) == 9


@pytest.mark.parametrize(
    "raw",
    [
        None,
        4,
        SimpleNamespace(id=3),
        SimpleNamespace(raw_texture=SimpleNamespace(id=3)),
    ],
)
def test_texture_id_rejects_raw_or_foreign_handles(raw: object) -> None:
    batch = ubr_module.UnifiedBufferBatch()
    with pytest.raises(TypeError, match="raylib"):
        batch.texture_id(raw)  # type: ignore[arg-type]


def test_submit_frame_requires_initialization() -> None:
    batch = ubr_module.UnifiedBufferBatch(max_sprites=8)
    with pytest.raises(RuntimeError, match="not initialized"):
        batch.submit_frame(**_frame_arrays(), n_sprites=3, n_runs=2)  # type: ignore[arg-type]


def test_submit_frame_forwards_buffers_zero_copy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    batch, ext = _live_batch(monkeypatch)
    arrays = _frame_arrays()
    batch.submit_frame(**arrays, n_sprites=2, n_runs=1)  # type: ignore[arg-type]
    args = ext.ubr_submit_frame.call_args.args
    assert args[0] is arrays["pos_xy"]
    assert args[6] is arrays["run_starts"]
    assert args[-2:] == (2, 1)
    ubr_module.rl.rlDisableShader.assert_called_once()


def test_submit_frame_empty_is_noop(monkeypatch: pytest.MonkeyPatch) -> None:
    batch, ext = _live_batch(monkeypatch)
    batch.submit_frame(**_frame_arrays(0), n_sprites=0, n_runs=0)  # type: ignore[arg-type]
    ext.ubr_submit_frame.assert_not_called()
    ubr_module._prepare_shader.assert_not_called()


@pytest.mark.parametrize("n_sprites,n_runs", [(-1, 0), (9, 2), (2, 0), (2, 3), (4, 2)])
def test_submit_rejects_invalid_counts(
    monkeypatch: pytest.MonkeyPatch, n_sprites: int, n_runs: int
) -> None:
    batch, ext = _live_batch(monkeypatch)
    with pytest.raises(ValueError):
        batch.submit_frame(**_frame_arrays(), n_sprites=n_sprites, n_runs=n_runs)  # type: ignore[arg-type]
    ext.ubr_submit_frame.assert_not_called()
    ubr_module._prepare_shader.assert_not_called()


def test_submit_rejects_short_texture_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    batch, ext = _live_batch(monkeypatch)
    arrays = _frame_arrays()
    arrays["run_tex_ids"] = load_buffer().NativeBuffer.from_sequence("u32", [4])
    with pytest.raises(ValueError, match="texture-run"):
        batch.submit_frame(**arrays, n_sprites=3, n_runs=2)  # type: ignore[arg-type]
    ext.ubr_submit_frame.assert_not_called()


def test_shader_is_disabled_after_native_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    batch, ext = _live_batch(monkeypatch)
    ext.ubr_submit_frame.side_effect = RuntimeError("draw failed")
    with pytest.raises(RuntimeError, match="draw failed"):
        batch.submit_frame(**_frame_arrays(), n_sprites=3, n_runs=2)  # type: ignore[arg-type]
    ubr_module.rl.rlDisableShader.assert_called_once()


def test_shader_is_disabled_after_prepare_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    batch, _ = _live_batch(monkeypatch)
    ubr_module._prepare_shader.side_effect = RuntimeError("uniform failed")
    with pytest.raises(RuntimeError, match="uniform failed"):
        batch.submit_frame(**_frame_arrays(), n_sprites=3, n_runs=2)  # type: ignore[arg-type]
    ubr_module.rl.rlDisableShader.assert_called_once()


def test_failed_init_releases_native_buffers(monkeypatch: pytest.MonkeyPatch) -> None:
    ext = MagicMock(spec=load_batch())
    ext.ubr_is_ready.return_value = False
    shader = SimpleNamespace(sampler_loc=2)
    monkeypatch.setattr(ubr_module, "load_batch", lambda: ext)
    monkeypatch.setattr(ubr_module, "_resolve_shader_state", lambda: shader)
    monkeypatch.setattr(ubr_module, "_bind_dispatch", lambda *args, **kwargs: None)
    batch = ubr_module.UnifiedBufferBatch(max_sprites=8)
    with pytest.raises(RuntimeError, match="not ready"):
        batch.init()
    ext.ubr_shutdown.assert_called_once()
    assert batch.capacity == 0
    assert batch._ext is None


def test_live_batch_capacity_cannot_be_changed(monkeypatch: pytest.MonkeyPatch) -> None:
    batch, ext = _live_batch(monkeypatch)
    batch.init(8)
    with pytest.raises(ValueError, match="capacity"):
        batch.init(16)
    assert batch.capacity == 8
    ext.ubr_init.assert_not_called()


@pytest.mark.parametrize("capacity", [0, -1, True, 1.5])
def test_invalid_capacity_is_rejected(capacity: object) -> None:
    with pytest.raises(ValueError, match="positive integer"):
        ubr_module.UnifiedBufferBatch(capacity)  # type: ignore[arg-type]


def test_shutdown_and_singleton_reset(monkeypatch: pytest.MonkeyPatch) -> None:
    batch, ext = _live_batch(monkeypatch, capacity=12)
    monkeypatch.setattr(ubr_module, "_ubr", batch)
    assert ubr_module.get_unified_buffer_batch() is batch
    ubr_module.reset_unified_buffer_batch()
    batch.shutdown()
    ext.ubr_shutdown.assert_called_once()
    assert batch.capacity == 0
    assert ubr_module._ubr is None


def test_submit_frame_accepts_f64_and_i64_buffers_by_element_count(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import array

    batch, ext = _live_batch(monkeypatch)
    arrays = {
        "pos_xy": memoryview(array.array("d", [0.0] * 6)).cast("B").cast("d", shape=(3, 2)),
        "size_wh": memoryview(array.array("d", [1.0] * 6)).cast("B").cast("d", shape=(3, 2)),
        "origin_xy": memoryview(array.array("d", [0.0] * 6)).cast("B").cast("d", shape=(3, 2)),
        "rotation_deg": array.array("d", [0.0] * 3),
        "rgba": bytearray([255] * 12),
        "uv_rect": memoryview(array.array("d", [1.0] * 12)).cast("B").cast("d", shape=(3, 4)),
        "run_starts": array.array("q", [0, 2]),
        "run_counts": array.array("q", [2, 1]),
        "run_tex_ids": array.array("Q", [4, 5]),
    }
    batch.submit_frame(**arrays, n_sprites=3, n_runs=2)  # type: ignore[arg-type]
    ext.ubr_submit_frame.assert_called_once()

    # Element count validation catches short typed arrays.
    arrays["run_tex_ids"] = array.array("Q", [4])
    with pytest.raises(ValueError, match="texture-run"):
        batch.submit_frame(**arrays, n_sprites=3, n_runs=2)  # type: ignore[arg-type]


def test_ubr_gl_helpers_init_and_singleton(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_rl = SimpleNamespace(
        rl=SimpleNamespace(**{sym: object() for sym in ubr_module._RLGL_SYMBOLS.values()}),
        SHADER_LOC_MAP_ALBEDO=0,
        SHADER_LOC_MATRIX_MVP=1,
        SHADER_LOC_COLOR_DIFFUSE=2,
        SHADER_UNIFORM_VEC4=3,
        ffi=SimpleNamespace(unpack=lambda _ptr, n: [0] * n),
        rlGetShaderIdDefault=lambda: 5,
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
        rlDisableShader=MagicMock(),
    )
    fake_ffi = SimpleNamespace(
        address_of=lambda _sym: 111,
        proc_address=lambda _name: 222,
        get_gl_func=MagicMock(side_effect=RuntimeError("no gl")),
        to_int=lambda v: int(v),
        new_float_buffer=lambda vals: list(vals),
    )
    monkeypatch.setattr(ubr_module, "rl", fake_rl)
    monkeypatch.setattr(ubr_module, "ffi", fake_ffi)

    assert ubr_module._rlgl_address("rlLoadVertexArray") == 111
    with pytest.raises(AttributeError, match="rlgl symbol missing"):
        ubr_module._rlgl_address("missingSymbol")

    # _query_sampler_location fallback and success
    assert ubr_module._query_sampler_location(5, [4]) == 4
    fake_ffi.get_gl_func.side_effect = [
        lambda _sid, _name: 7,
        lambda _sid: None,
    ]
    assert ubr_module._query_sampler_location(5, [4]) == 7

    # _resolve_shader_state and _prepare_shader
    fake_ffi.get_gl_func.side_effect = RuntimeError("no gl")
    state = ubr_module._resolve_shader_state()
    assert state.shader_id == 5
    ubr_module._prepare_shader(state)
    fake_rl.rlEnableShader.assert_called_once_with(5)
    fake_rl.rlSetUniformMatrix.assert_called_once()
    fake_rl.rlSetUniform.assert_called_once()

    # _bind_dispatch failure and success
    ext = MagicMock(spec=load_batch())
    ext.has_rlgl.return_value = False
    with pytest.raises(RuntimeError, match="has_rlgl==0"):
        ubr_module._bind_dispatch(ext, sampler_loc=0)
    ext.has_rlgl.return_value = True
    ubr_module._bind_dispatch(ext, sampler_loc=0)

    # Full init happy path + invalid init capacity
    ext.ubr_is_ready.return_value = True
    monkeypatch.setattr(ubr_module, "load_batch", lambda: ext)
    batch = ubr_module.UnifiedBufferBatch(max_sprites=4)
    with pytest.raises(ValueError, match="positive integer"):
        batch.init(0)
    batch.init(4)
    assert batch.capacity == 4
    ext.ubr_init.assert_called_once_with(4)

    # Singleton creation when None
    monkeypatch.setattr(ubr_module, "_ubr", None)
    singleton = ubr_module.get_unified_buffer_batch(max_sprites=8)
    assert isinstance(singleton, ubr_module.UnifiedBufferBatch)
    assert ubr_module.get_unified_buffer_batch() is singleton
    ubr_module.reset_unified_buffer_batch()
