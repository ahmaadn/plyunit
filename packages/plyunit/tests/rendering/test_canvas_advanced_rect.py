from __future__ import annotations

from types import SimpleNamespace

import pytest

import plyunit.rendering.canvas as Canvas


@pytest.fixture()
def fake_pr(monkeypatch: pytest.MonkeyPatch):
    calls = []

    def rec(*a, **k):
        calls.append(True)

    fake = SimpleNamespace(
        BLACK=(0, 0, 0, 255),
        WHITE=(255, 255, 255, 255),
        EndScissorMode=lambda: None,
        EndBlendMode=lambda: None,
        EndShaderMode=lambda: None,
        EndTextureMode=lambda: None,
        rlPushMatrix=lambda: None,
        rlPopMatrix=lambda: None,
        GetFontDefault=lambda: SimpleNamespace(),
        GetScreenWidth=lambda: 800,
        GetScreenHeight=lambda: 600,
    )
    for n in (
        "DrawRectangle",
        "DrawRectangleRec",
        "DrawRectangleLines",
        "DrawRectangleLinesEx",
        "DrawRectangleRounded",
        "DrawRectangleRoundedLines",
        "DrawRectangleRoundedLinesEx",
        "DrawRectanglePro",
        "DrawRectangleGradientV",
        "DrawRectangleGradientH",
        "DrawRectangleGradientEx",
        "DrawCircle",
        "DrawCircleV",
        "DrawCircleLinesV",
        "DrawCircleSector",
        "DrawCircleSectorLines",
        "DrawCircleGradient",
        "DrawLineEx",
        "DrawLineV",
        "DrawPixelV",
        "DrawEllipse",
        "DrawEllipseLines",
        "DrawRing",
        "DrawRingLines",
        "DrawTriangle",
        "DrawTriangleLines",
        "DrawPoly",
        "DrawPolyLines",
        "DrawPolyLinesEx",
        "DrawText",
        "DrawTextEx",
        "DrawTextPro",
        "DrawTextureV",
        "DrawTextureEx",
        "DrawTexturePro",
        "DrawTextureRec",
        "BeginScissorMode",
        "BeginBlendMode",
        "BeginShaderMode",
        "BeginTextureMode",
        "ClearBackground",
        "rlTranslatef",
        "rlRotatef",
        "rlScalef",
    ):
        setattr(fake, n, rec)
    monkeypatch.setattr(Canvas, "rl", fake)
    return calls


def test_rounded_rect_and_corners(fake_pr):
    Canvas.draw_rectangle(
        rect=(0, 0, 40, 40),
        color=(255, 0, 0, 255),
        roundness=0.5,
        segments=8,
    )
    Canvas.draw_rectangle(
        rect=(0, 0, 40, 40),
        color=(255, 0, 0, 255),
        roundness=0.5,
        outline_only=True,
        thickness=2,
    )
    Canvas.draw_rectangle(
        rect=(0, 0, 40, 40),
        color=(0, 255, 0, 255),
        roundness=0.3,
        round_tl=True,
        round_tr=False,
        round_bl=True,
        round_br=False,
    )
    assert fake_pr


def test_circle_sector_gradient(fake_pr):
    Canvas.draw_circle(
        center=(10, 10),
        radius=20,
        color=(255, 0, 0, 255),
        sector_angles=(0, 90),
        segments=12,
    )
    Canvas.draw_circle(
        center=(10, 10),
        radius=20,
        color=(255, 0, 0, 255),
        gradient_outer=(0, 0, 255, 255),
    )
    assert fake_pr


def test_gradients_and_rotation(fake_pr):
    Canvas.draw_rectangle(
        rect=(0, 0, 20, 20),
        color=(1, 1, 1, 255),
        gradient_v=((255, 0, 0, 255), (0, 0, 255, 255)),
    )
    Canvas.draw_rectangle(
        rect=(0, 0, 20, 20),
        color=(1, 1, 1, 255),
        gradient_h=((255, 0, 0, 255), (0, 0, 255, 255)),
    )
    Canvas.draw_rectangle(
        rect=(0, 0, 20, 20),
        color=(1, 1, 1, 255),
        rotation=45,
        origin=(10, 10),
    )
    assert fake_pr
