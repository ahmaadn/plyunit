from __future__ import annotations

from types import SimpleNamespace

import pytest

import plyunit.rendering.canvas as Canvas
from plyunit.handler import Shader, Texture2D


@pytest.fixture()
def fake_pr(monkeypatch: pytest.MonkeyPatch):
    calls: list[tuple] = []

    fake = SimpleNamespace(
        BLACK=(0, 0, 0, 255),
        WHITE=(255, 255, 255, 255),
        BLANK=(0, 0, 0, 0),
        DrawPixel=lambda *a: calls.append(("pixel", a)),
        DrawPixelV=lambda *a: calls.append(("pixel_v", a)),
        DrawLine=lambda *a: calls.append(("line", a)),
        DrawLineV=lambda *a: calls.append(("line_v", a)),
        DrawLineEx=lambda *a: calls.append(("line_ex", a)),
        DrawCircle=lambda *a: calls.append(("circle", a)),
        DrawCircleV=lambda *a: calls.append(("circle_v", a)),
        DrawCircleLines=lambda *a: calls.append(("circle_lines", a)),
        DrawCircleLinesV=lambda *a: calls.append(("circle_lines_v", a)),
        DrawEllipse=lambda *a: calls.append(("ellipse", a)),
        DrawEllipseV=lambda *a: calls.append(("ellipse_v", a)),
        DrawEllipseLines=lambda *a: calls.append(("ellipse_lines", a)),
        DrawEllipseLinesV=lambda *a: calls.append(("ellipse_lines_v", a)),
        DrawRing=lambda *a: calls.append(("ring", a)),
        DrawRingLines=lambda *a: calls.append(("ring_lines", a)),
        DrawRectangle=lambda *a: calls.append(("rect", a)),
        DrawRectangleV=lambda *a: calls.append(("rect_v", a)),
        DrawRectangleRec=lambda *a: calls.append(("rect_rec", a)),
        DrawRectangleLines=lambda *a: calls.append(("rect_lines", a)),
        DrawRectangleLinesEx=lambda *a: calls.append(("rect_lines_ex", a)),
        DrawTriangle=lambda *a: calls.append(("tri", a)),
        DrawTriangleLines=lambda *a: calls.append(("tri_lines", a)),
        DrawPoly=lambda *a: calls.append(("poly", a)),
        DrawPolyLines=lambda *a: calls.append(("poly_lines", a)),
        DrawPolyLinesEx=lambda *a: calls.append(("poly_lines_ex", a)),
        DrawText=lambda *a: calls.append(("text", a)),
        DrawTextEx=lambda *a: calls.append(("text_ex", a)),
        DrawTexture=lambda *a: calls.append(("tex", a)),
        DrawTextureV=lambda *a: calls.append(("tex_v", a)),
        DrawTextureEx=lambda *a: calls.append(("tex_ex", a)),
        DrawTextureRec=lambda *a: calls.append(("tex_rec", a)),
        DrawTexturePro=lambda *a: calls.append(("tex_pro", a)),
        BeginScissorMode=lambda *a: calls.append(("scissor", a)),
        EndScissorMode=lambda: calls.append(("end_scissor",)),
        BeginBlendMode=lambda m: calls.append(("blend", m)),
        EndBlendMode=lambda: calls.append(("end_blend",)),
        BeginShaderMode=lambda s: calls.append(("shader", s)),
        EndShaderMode=lambda: calls.append(("end_shader",)),
        BeginTextureMode=lambda t: calls.append(("texmode", t)),
        EndTextureMode=lambda: calls.append(("end_texmode",)),
        ClearBackground=lambda c: calls.append(("clear", c)),
        GetScreenWidth=lambda: 800,
        GetScreenHeight=lambda: 600,
        GetFontDefault=lambda: SimpleNamespace(name="default"),
    )
    monkeypatch.setattr(Canvas, "rl", fake)
    return calls


def test_canvas_draw_primitives(fake_pr):
    calls = fake_pr
    Canvas.draw_pixel(pos=(1, 2), color=(255, 0, 0, 255))
    Canvas.draw_line(start=(0, 0), end=(10, 10), color=(0, 255, 0, 255))
    Canvas.draw_circle(center=(5, 5), radius=3, color=(0, 0, 255, 255))
    Canvas.draw_ellipse(center=(5, 5), radius_h=4, radius_v=2, color=(1, 1, 1, 255))
    Canvas.draw_rectangle(rect=(0, 0, 10, 10), color=(9, 9, 9, 255))
    Canvas.draw_triangle(v1=(0, 0), v2=(1, 0), v3=(0, 1), color=(2, 2, 2, 255))
    Canvas.draw_poly(center=(0, 0), sides=5, radius=10, color=(3, 3, 3, 255))
    assert len(calls) >= 5


def test_canvas_gpu_modes(fake_pr):
    calls = fake_pr
    Canvas.begin_scissor_mode(10, 10, 100, 100)
    Canvas.end_scissor_mode()
    Canvas.begin_blend_mode(1)
    Canvas.end_blend_mode()
    # pyrefly: ignore [bad-argument-type]
    Canvas.begin_shader_mode(Shader(SimpleNamespace(id=1)))
    Canvas.end_shader_mode()
    assert any(c[0] == "scissor" for c in calls)
    assert any(c[0] == "blend" for c in calls)


def test_canvas_text_and_texture(fake_pr):
    calls = fake_pr
    Canvas.draw_text(text="hi", pos=(0, 0), font_size=16, color=(255, 255, 255, 255))
    tex = Texture2D.from_raw(SimpleNamespace(id=1, width=8, height=8, format=7))
    # pyrefly: ignore [bad-argument-type]
    Canvas.draw_texture(texture=tex, pos=(0, 0))
    assert any(c[0].startswith("text") or c[0].startswith("tex") for c in calls)
