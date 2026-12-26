"""Tests for Canvas2D ContextDecorator + ExitStack mode scopes."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

import pytest
from raylib import defines as rl_defs

import plyunit
import plyunit.rendering as rendering_mod
import plyunit.rendering.canvas as canvas_mod
import plyunit.rendering.scopes as scopes_mod
from plyunit.handler import RenderTexture, Shader
from plyunit.rendering.canvas import Canvas2D
from plyunit.rendering.enum import BlendMode
from plyunit.rendering.scopes import (
    _reset_scissor_stack,
    blend_mode,
    scissor_mode,
    shader_mode,
    stencil_mode,
    texture_mode,
)


class FakeScopeRl:
    """Fake raylib recording mode begin/end and blend factor calls."""

    def __init__(self, width: int = 800, height: int = 600) -> None:
        self.calls: list[tuple] = []
        self._w = width
        self._h = height

    def GetScreenWidth(self) -> int:
        return self._w

    def GetScreenHeight(self) -> int:
        return self._h

    def BeginBlendMode(self, mode: int) -> None:
        self.calls.append(("begin_blend", mode))

    def EndBlendMode(self) -> None:
        self.calls.append(("end_blend",))

    def rlSetBlendFactors(self, src: int, dst: int, eq: int) -> None:
        self.calls.append(("set_blend_factors", src, dst, eq))

    def rlSetBlendFactorsSeparate(
        self,
        src_rgb: int,
        dst_rgb: int,
        src_a: int,
        dst_a: int,
        eq_rgb: int,
        eq_a: int,
    ) -> None:
        self.calls.append((
            "set_blend_separate",
            src_rgb,
            dst_rgb,
            src_a,
            dst_a,
            eq_rgb,
            eq_a,
        ))

    def BeginScissorMode(self, x: int, y: int, w: int, h: int) -> None:
        self.calls.append(("begin_scissor", x, y, w, h))

    def EndScissorMode(self) -> None:
        self.calls.append(("end_scissor",))

    def BeginShaderMode(self, shader: object) -> None:
        self.calls.append(("begin_shader", shader))

    def EndShaderMode(self) -> None:
        self.calls.append(("end_shader",))

    def BeginTextureMode(self, target: object) -> None:
        self.calls.append(("begin_texture", target))

    def EndTextureMode(self) -> None:
        self.calls.append(("end_texture",))

    def ClearBackground(self, color: object) -> None:
        self.calls.append(("clear_bg", color))


@pytest.fixture()
def fake_rl(monkeypatch: pytest.MonkeyPatch) -> FakeScopeRl:
    _reset_scissor_stack()
    fake = FakeScopeRl()
    monkeypatch.setattr(canvas_mod, "rl", fake)
    monkeypatch.setattr(scopes_mod, "rl", fake)
    return fake


def test_public_exports_match_canvas_modes() -> None:
    for name, cls in (
        ("blend_mode", blend_mode),
        ("scissor_mode", scissor_mode),
        ("shader_mode", shader_mode),
        ("stencil_mode", stencil_mode),
        ("texture_mode", texture_mode),
    ):
        assert getattr(Canvas2D, name) is cls
        assert getattr(rendering_mod, name) is cls
        assert getattr(plyunit, name) is cls


def test_blend_mode_standard_custom_separate_and_decorator(
    fake_rl: FakeScopeRl,
) -> None:
    with Canvas2D.blend_mode(BlendMode.ADDITIVE):
        pass

    with blend_mode(
        src_factor=rl_defs.RL_ONE,
        dst_factor=rl_defs.RL_ONE,
        equation=rl_defs.RL_FUNC_ADD,
    ):
        pass

    @blend_mode()
    def draw_separate() -> str:
        return "ok"

    assert draw_separate() == "ok"

    bm = blend_mode(BlendMode.MULTIPLIED)
    bm.begin()
    bm.end()

    assert fake_rl.calls == [
        ("begin_blend", int(BlendMode.ADDITIVE)),
        ("end_blend",),
        ("set_blend_factors", rl_defs.RL_ONE, rl_defs.RL_ONE, rl_defs.RL_FUNC_ADD),
        ("begin_blend", int(BlendMode.CUSTOM)),
        ("end_blend",),
        (
            "set_blend_separate",
            rl_defs.RL_SRC_ALPHA,
            rl_defs.RL_ONE_MINUS_SRC_ALPHA,
            rl_defs.RL_ONE,
            rl_defs.RL_ONE_MINUS_SRC_ALPHA,
            rl_defs.RL_FUNC_ADD,
            rl_defs.RL_FUNC_ADD,
        ),
        ("begin_blend", int(BlendMode.CUSTOM_SEPARATE)),
        ("end_blend",),
        ("begin_blend", int(BlendMode.MULTIPLIED)),
        ("end_blend",),
    ]


def test_texture_mode_unwinds_submodes_in_reverse_order_on_error(
    fake_rl: FakeScopeRl,
) -> None:
    rt = RenderTexture(
        cast("Any", SimpleNamespace(id=1, texture=SimpleNamespace(id=2)))
    )
    shader = Shader(cast("Any", SimpleNamespace(id=9)))

    with (
        pytest.raises(ValueError, match="boom"),
        Canvas2D.texture_mode(
            rt,
            clear_color=(10, 20, 30, 255),
            blend=blend_mode(BlendMode.ADDITIVE),
            shader=shader,
            scissor=(10, 10, 100, 100),
        ) as entered,
    ):
        assert entered is rt
        raise ValueError("boom")

    assert fake_rl.calls == [
        ("begin_texture", rt.raw_render_texture),
        ("clear_bg", (10, 20, 30, 255)),
        ("begin_blend", int(BlendMode.ADDITIVE)),
        ("begin_shader", shader.raw_shader),
        ("begin_scissor", 10, 10, 100, 100),
        ("end_scissor",),
        ("end_shader",),
        ("end_blend",),
        ("end_texture",),
    ]


def test_texture_mode_imperative_begin_end(fake_rl: FakeScopeRl) -> None:
    rt = RenderTexture(
        cast("Any", SimpleNamespace(id=3, texture=SimpleNamespace(id=4)))
    )
    tm = texture_mode(rt, clear_color=(0, 0, 0, 0), blend=blend_mode(BlendMode.ALPHA))
    tm.begin()
    tm.end()

    assert fake_rl.calls == [
        ("begin_texture", rt.raw_render_texture),
        ("clear_bg", (0, 0, 0, 0)),
        ("begin_blend", int(BlendMode.ALPHA)),
        ("end_blend",),
        ("end_texture",),
    ]


def test_scissor_mode_nested_restores_parent_and_intersects(
    fake_rl: FakeScopeRl,
) -> None:
    with (
        Canvas2D.scissor_mode(10, 20, 200, 200),
        Canvas2D.scissor_mode(rect=(50, 50, 300, 300), intersect=True),
    ):
        pass

    assert fake_rl.calls == [
        ("begin_scissor", 10, 20, 200, 200),
        ("begin_scissor", 50, 50, 160, 170),
        ("begin_scissor", 10, 20, 200, 200),
        ("end_scissor",),
    ]


def test_shader_mode_with_optional_blend(fake_rl: FakeScopeRl) -> None:
    shader = Shader(cast("Any", SimpleNamespace(id=12)))
    with Canvas2D.shader_mode(shader, blend=blend_mode(BlendMode.ADDITIVE)) as active:
        assert active is shader

    assert fake_rl.calls == [
        ("begin_shader", shader.raw_shader),
        ("begin_blend", int(BlendMode.ADDITIVE)),
        ("end_blend",),
        ("end_shader",),
    ]


def test_stencil_mode_normal_inverse_and_error_cleanup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    fake_stencil = SimpleNamespace(
        is_stencil_available=lambda: True,
        init_stencil=lambda: events.append("init") or True,
        begin_stencil_mask=lambda: events.append("begin_mask"),
        end_stencil_mask=lambda: events.append("end_mask"),
        end_stencil_mask_inverse=lambda: events.append("end_mask_inv"),
        end_stencil_mode=lambda: events.append("end_stencil"),
    )
    monkeypatch.setattr(scopes_mod, "stencil", fake_stencil)

    with Canvas2D.stencil_mode(inverse=False) as st:
        with st.mask():
            events.append("draw_mask")
        events.append("draw_content")

    with (
        pytest.raises(RuntimeError, match="oops"),
        Canvas2D.stencil_mode(inverse=True) as st,
        st.mask(),
    ):
        raise RuntimeError("oops")

    assert events == [
        "begin_mask",
        "draw_mask",
        "end_mask",
        "draw_content",
        "end_stencil",
        "begin_mask",
        "end_mask_inv",
        "end_stencil",
    ]
