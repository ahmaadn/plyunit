"""Tests for RenderPipeline service."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from plyunit.rendering.enum import BlendMode
from plyunit.services.render_pipeline import PipelineStage, RenderPipeline, RenderPipelineError


def _fake_rt(w: int = 320, h: int = 180) -> SimpleNamespace:
    return SimpleNamespace(width=w, height=h, raw_texture=object())


def test_render_pipeline_stage_management_and_validation() -> None:
    with pytest.raises(ValueError, match="positive width and height"):
        RenderPipeline(size=(0, 100))

    rp = RenderPipeline(size=(320, 180))
    assert rp.size == (320, 180)
    assert rp.stages == ()

    with pytest.raises(RenderPipelineError, match="non-empty"):
        rp.add_stage(PipelineStage(name="", custom_draw=lambda s, sz: None))
    with pytest.raises(ValueError, match="resolution_scale"):
        rp.add_stage(
            PipelineStage(name="bad_scale", resolution_scale=0.0, custom_draw=lambda s, sz: None)
        )
    with pytest.raises(RenderPipelineError, match="requires shader or custom_draw"):
        rp.add_stage(PipelineStage(name="empty"))

    s1 = PipelineStage(name="s1", custom_draw=lambda s, sz: None)
    s2 = PipelineStage(name="s2", custom_draw=lambda s, sz: None)
    rp.add_stage(s1)
    rp.add_stage(s2, index=0)
    assert [s.name for s in rp.stages] == ["s2", "s1"]

    with pytest.raises(RenderPipelineError, match="Duplicate"):
        rp.add_stage(PipelineStage(name="s1", custom_draw=lambda s, sz: None))

    assert rp.get_stage("s1") is s1
    assert rp.get_stage("missing") is None
    rp.set_stage_enabled("s1", False)
    assert s1.enabled is False
    with pytest.raises(RenderPipelineError, match="Unknown pipeline stage"):
        rp.set_stage_enabled("nope", True)

    assert rp.remove_stage("s2") is True
    assert rp.remove_stage("s2") is False
    rp.clear_stages()
    assert rp.stages == ()

    rp.resize(320, 180)  # no-op
    rp.resize(640, 360)
    assert rp.size == (640, 360)


def test_render_pipeline_execute_and_shutdown() -> None:
    rp = RenderPipeline(size=(320, 180))
    src = _fake_rt()
    dst = _fake_rt()
    rt_a = _fake_rt()
    rt_b = _fake_rt()

    with (
        patch("plyunit.services.render_pipeline.service.begin_texture_mode"),
        patch("plyunit.services.render_pipeline.service.end_texture_mode"),
        patch("plyunit.services.render_pipeline.service.clear_background"),
        patch("plyunit.services.render_pipeline.service.begin_shader_mode"),
        patch("plyunit.services.render_pipeline.service.end_shader_mode"),
        patch("plyunit.services.render_pipeline.service.begin_blend_mode"),
        patch("plyunit.services.render_pipeline.service.end_blend_mode"),
        patch("plyunit.services.render_pipeline.service.rl.DrawTexturePro") as mock_draw,
        patch.object(rp._pool, "acquire_pair", return_value=(rt_a, rt_b)),
        patch.object(rp, "_restore_virtual_if_active"),
    ):
        # No active stages: same target is no-op
        rp.execute(src, target=src)  # type: ignore[arg-type]
        mock_draw.assert_not_called()

        # No active stages: blit to different target / screen
        rp.execute(src, target=dst)  # type: ignore[arg-type]
        rp.execute(src)  # type: ignore[arg-type]
        assert mock_draw.call_count == 2

        # Multi-stage with shader, on_bind, blend mode, and custom_draw
        on_bind = MagicMock()
        custom_draw = MagicMock()
        fake_shader = SimpleNamespace(id=1)
        rp.add_stage(
            PipelineStage(
                name="bloom",
                shader=fake_shader,  # type: ignore[arg-type]
                on_bind=on_bind,
                blend_mode=BlendMode.ADDITIVE,
            )
        )
        rp.add_stage(PipelineStage(name="final", custom_draw=custom_draw))

        rp.execute(src)  # type: ignore[arg-type]
        on_bind.assert_called_once()
        custom_draw.assert_called_once()

        rp.execute(src, target=dst)  # type: ignore[arg-type]
        assert custom_draw.call_count == 2

        rp.shutdown()
        rp.shutdown()  # idempotent
        with pytest.raises(RuntimeError, match="after shutdown"):
            rp.execute(src)  # type: ignore[arg-type]


def test_ping_pong_pool_unloads_first_on_second_failure() -> None:
    from plyunit.services.render_pipeline._models import PingPongPool

    pool = PingPongPool()
    first = _fake_rt()
    calls = 0

    def _load(_w: int, _h: int):
        nonlocal calls
        calls += 1
        if calls == 1:
            return first
        raise RuntimeError("second allocation failed")

    with (
        patch("plyunit.services.render_pipeline._models.load_render_texture", side_effect=_load),
        patch("plyunit.services.render_pipeline._models.unload_render_texture") as mock_unload,
    ):
        with pytest.raises(RuntimeError, match="second allocation failed"):
            pool.acquire_pair(320, 180)
        mock_unload.assert_called_once_with(first)
        assert pool._pairs == {}
