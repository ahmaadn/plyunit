from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

import plyunit.rendering.canvas as Canvas
from plyunit.handler import (
    RenderTexture,
    Shader,
    Texture2D,
)


@pytest.fixture()
def fake_pr(monkeypatch: pytest.MonkeyPatch):
    calls = []

    def rec(*a, **k):
        calls.append(a)

    fake = SimpleNamespace(
        BLACK=(0, 0, 0, 255),
        WHITE=(255, 255, 255, 255),
        BLANK=(0, 0, 0, 0),
        DrawPixel=rec,
        DrawPixelV=rec,
        DrawLine=rec,
        DrawLineV=rec,
        DrawLineEx=rec,
        DrawCircle=rec,
        DrawCircleV=rec,
        DrawCircleLines=rec,
        DrawCircleLinesV=rec,
        DrawEllipse=rec,
        DrawEllipseV=rec,
        DrawEllipseLines=rec,
        DrawEllipseLinesV=rec,
        DrawRing=rec,
        DrawRingLines=rec,
        DrawRectangle=rec,
        DrawRectangleV=rec,
        DrawRectangleRec=rec,
        DrawRectanglePro=rec,
        DrawRectangleLines=rec,
        DrawRectangleLinesEx=rec,
        DrawRectangleRounded=rec,
        DrawRectangleRoundedLines=rec,
        DrawTriangle=rec,
        DrawTriangleLines=rec,
        DrawPoly=rec,
        DrawPolyLines=rec,
        DrawPolyLinesEx=rec,
        DrawText=rec,
        DrawTextEx=rec,
        DrawTextPro=rec,
        DrawTexture=rec,
        DrawTextureV=rec,
        DrawTextureEx=rec,
        DrawTextureRec=rec,
        DrawTexturePro=rec,
        DrawTextureNPatch=rec,
        BeginScissorMode=rec,
        # pyrefly: ignore [bad-argument-type]
        EndScissorMode=lambda: calls.append("end_scissor"),
        BeginBlendMode=rec,
        # pyrefly: ignore [bad-argument-type]
        EndBlendMode=lambda: calls.append("end_blend"),
        BeginShaderMode=rec,
        # pyrefly: ignore [bad-argument-type]
        EndShaderMode=lambda: calls.append("end_shader"),
        BeginTextureMode=rec,
        # pyrefly: ignore [bad-argument-type]
        EndTextureMode=lambda: calls.append("end_texmode"),
        ClearBackground=rec,
        # pyrefly: ignore [bad-argument-type]
        rlPushMatrix=lambda: calls.append("push"),
        # pyrefly: ignore [bad-argument-type]
        rlPopMatrix=lambda: calls.append("pop"),
        rlTranslatef=rec,
        rlRotatef=rec,
        rlScalef=rec,
        GetScreenWidth=lambda: 800,
        GetScreenHeight=lambda: 600,
        GetFontDefault=lambda: SimpleNamespace(name="default"),
        DrawCircleSector=rec,
        DrawCircleSectorLines=rec,
    )
    monkeypatch.setattr(Canvas, "rl", fake)
    return calls


def test_canvas_helpers(fake_pr):
    assert Canvas.to_color((1, 2, 3, 4)) is not None
    assert Canvas.to_vec2((1, 2)) is not None
    assert Canvas.to_rect((0, 0, 10, 10)) is not None
    assert Canvas.rgb(1, 2, 3) is not None
    assert Canvas.rgba(1, 2, 3, 4) is not None


def test_canvas_many_draw_paths(fake_pr):
    calls = fake_pr
    Canvas.draw_pixel(pos=(1, 2), color=(255, 0, 0, 255))
    Canvas.draw_line(start=(0, 0), end=(1, 1), color=(0, 0, 0, 255), thickness=2)
    Canvas.draw_circle(center=(0, 0), radius=5, color=(1, 1, 1, 255))
    Canvas.draw_circle(center=(0, 0), radius=5, color=(1, 1, 1, 255), outline_only=True)
    Canvas.draw_ellipse(center=(0, 0), radius_h=3, radius_v=2, color=(1, 1, 1, 255))
    Canvas.draw_ellipse(
        center=(0, 0), radius_h=3, radius_v=2, color=(1, 1, 1, 255), outline_only=True
    )
    Canvas.draw_ring(
        center=(0, 0),
        inner_radius=2,
        outer_radius=5,
        start_angle=0,
        end_angle=90,
        color=(1, 1, 1, 255),
    )
    Canvas.draw_rectangle(rect=(0, 0, 10, 10), color=(1, 1, 1, 255))
    Canvas.draw_rectangle(rect=(0, 0, 10, 10), color=(1, 1, 1, 255), outline_only=True)
    Canvas.draw_triangle(v1=(0, 0), v2=(1, 0), v3=(0, 1), color=(1, 1, 1, 255))
    Canvas.draw_triangle(
        v1=(0, 0), v2=(1, 0), v3=(0, 1), color=(1, 1, 1, 255), outline_only=True
    )
    Canvas.draw_poly(center=(0, 0), sides=6, radius=10, color=(1, 1, 1, 255))
    Canvas.draw_poly(
        center=(0, 0), sides=6, radius=10, color=(1, 1, 1, 255), outline_only=True
    )
    Canvas.draw_text(text="hi", pos=(0, 0), font_size=12, color=(255, 255, 255, 255))
    tex = Texture2D.from_raw(SimpleNamespace(id=1, width=16, height=16, format=7))
    # pyrefly: ignore [bad-argument-type]
    Canvas.draw_texture(texture=tex, pos=(0, 0))
    # pyrefly: ignore [bad-argument-type]
    Canvas.draw_texture(texture=tex, pos=(0, 0), scale=2.0, rotation=45)
    Canvas.draw_texture(
        # pyrefly: ignore [bad-argument-type]
        texture=tex,
        dest=(0, 0, 32, 32),
        source=(0, 0, 16, 16),
    )
    Canvas.begin_scissor_mode(0, 0, 100, 100)
    Canvas.end_scissor_mode()
    Canvas.begin_blend_mode(1)
    Canvas.end_blend_mode()
    # pyrefly: ignore [bad-argument-type]
    Canvas.begin_shader_mode(Shader(SimpleNamespace(id=1)))
    Canvas.end_shader_mode()
    # pyrefly: ignore [bad-argument-type]
    Canvas.begin_texture_mode(RenderTexture(SimpleNamespace(id=2)))
    Canvas.end_texture_mode()
    assert len(calls) > 10


@pytest.mark.parametrize(
    ("source", "normalized"),
    [
        ((32, 32, -16, 16), (16, 32, -16, 16)),
        ((32, 32, 16, -16), (32, 16, 16, -16)),
        ((32, 32, -16, -16), (16, 16, -16, -16)),
        ((16, 24, 16, 8), (16, 24, 16, 8)),
    ],
    ids=["negative-x", "negative-y", "negative-xy", "positive-subregion"],
)
def test_canvas_texture_region_matches_source_normalization(
    fake_pr, source, normalized
):
    raw_texture: Any = SimpleNamespace(id=1, width=64, height=64, format=7)
    texture = Texture2D.from_raw(raw_texture)
    dest = (3, 5, 24, 48)
    Canvas.draw_texture(texture=texture, source=source, dest=dest)
    Canvas.draw_texture_region(texture, source, dest)

    assert len(fake_pr) == 2
    for raw, native_source, native_dest, origin, rotation, tint in fake_pr:
        assert raw is texture.raw_texture
        assert native_source == tuple(map(float, normalized))
        assert native_dest == tuple(map(float, dest))
        assert origin == (0.0, 0.0)
        assert rotation == 0.0
        assert tint == Canvas.rl.WHITE
