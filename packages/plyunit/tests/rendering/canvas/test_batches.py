from __future__ import annotations

from types import SimpleNamespace

import pytest

import plyunit.rendering.canvas as Canvas


@pytest.fixture()
def fake_pr(monkeypatch: pytest.MonkeyPatch):
    calls = []

    fake = SimpleNamespace(
        BLACK=(0, 0, 0, 255),
        WHITE=(255, 255, 255, 255),
        BLANK=(0, 0, 0, 0),
        DrawPixelV=lambda *args: calls.append("pixel"),
        DrawLineEx=lambda *args: calls.append("line"),
        DrawCircleV=lambda *args: calls.append("circle"),
        DrawCircleLinesV=lambda *args: calls.append("circle_lines"),
        DrawEllipse=lambda *args: calls.append("ellipse"),
        DrawEllipseLines=lambda *args: calls.append("ellipse_lines"),
        DrawRing=lambda *args: calls.append("ring"),
        DrawRingLines=lambda *args: calls.append("ring_lines"),
        DrawRectangleRec=lambda *args: calls.append("rect"),
        DrawRectangleLines=lambda *args: calls.append("rect_lines"),
        DrawRectangleLinesEx=lambda *args: calls.append("rect_lines_ex"),
        DrawTriangle=lambda *args: calls.append("tri"),
        DrawTriangleLines=lambda *args: calls.append("tri_lines"),
        DrawPoly=lambda *args: calls.append("poly"),
        DrawPolyLinesEx=lambda *args: calls.append("poly_lines"),
        DrawText=lambda *args: calls.append("text"),
        DrawTextEx=lambda *args: calls.append("text_ex"),
        DrawTextureV=lambda *args: calls.append("tex"),
        DrawTextureEx=lambda *args: calls.append("tex_ex"),
        DrawTexturePro=lambda *args: calls.append("tex_pro"),
        DrawTextureRec=lambda *args: calls.append("tex_rec"),
        BeginScissorMode=lambda *args: calls.append("scissor"),
        EndScissorMode=lambda: calls.append("end_scissor"),
        BeginBlendMode=lambda mode: calls.append("blend"),
        EndBlendMode=lambda: calls.append("end_blend"),
        BeginShaderMode=lambda shader: calls.append("shader"),
        EndShaderMode=lambda: calls.append("end_shader"),
        BeginTextureMode=lambda texture: calls.append("texmode"),
        EndTextureMode=lambda: calls.append("end_texmode"),
        ClearBackground=lambda color: calls.append("clear"),
        DrawRectangle=lambda *args: calls.append("rectangle"),
        DrawCircle=lambda *args: calls.append("circle"),
        DrawLine=lambda *args: calls.append("line"),
        DrawLineV=lambda *args: calls.append("line"),
        DrawPixel=lambda *args: calls.append("pixel"),
        DrawTexture=lambda *args: calls.append("texture"),
        GetScreenWidth=lambda: 800,
        GetScreenHeight=lambda: 600,
    )
    monkeypatch.setattr(Canvas, "rl", fake)
    return calls


def test_canvas_batches(fake_pr):
    Canvas.draw_rectangle_batch(
        rects=[(0, 0, 10, 10), (20, 20, 5, 5)],
        colors=[(255, 0, 0, 255), (0, 255, 0, 255)],
    )
    Canvas.draw_circle_batch(
        centers=[(0, 0), (10, 10)],
        radii=[5, 3],
        colors=[(1, 1, 1, 255), (2, 2, 2, 255)],
    )
    Canvas.draw_line_batch(
        starts=[(0, 0), (1, 1)],
        ends=[(10, 10), (2, 2)],
        colors=[(255, 255, 255, 255), (0, 0, 0, 255)],
    )
    Canvas.draw_triangle_batch(
        v1s=[(0, 0)],
        v2s=[(1, 0)],
        v3s=[(0, 1)],
        colors=[(255, 0, 0, 255)],
    )

    assert fake_pr.count("rect") == 2
    assert fake_pr.count("circle") == 2
    assert fake_pr.count("line") == 2
    assert fake_pr.count("tri") == 1


def test_canvas_ring_and_outlines(fake_pr):
    Canvas.draw_ring(
        center=(0, 0),
        inner_radius=5,
        outer_radius=10,
        segments=16,
        start_angle=0,
        end_angle=180,
        color=(255, 0, 0, 255),
    )
    Canvas.draw_circle(
        center=(0, 0),
        radius=5,
        color=(0, 0, 0, 255),
        outline_only=True,
    )
    Canvas.draw_rectangle(
        rect=(0, 0, 10, 10),
        color=(1, 1, 1, 255),
        outline_only=True,
    )

    assert "ring" in fake_pr
    assert "circle_lines" in fake_pr
    assert "rect_lines" in fake_pr
