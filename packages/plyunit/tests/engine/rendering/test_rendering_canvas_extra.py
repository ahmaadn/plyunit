from types import SimpleNamespace

import pytest

import plyunit.rendering.canvas as canvas_module
from plyunit.handler import RenderTexture, Shader

Canvas = canvas_module


class FakeColor:
    def __init__(self, r: int, g: int, b: int, a: int):
        self.r = int(r)
        self.g = int(g)
        self.b = int(b)
        self.a = int(a)


class FakeVector2:
    def __init__(self, x=0.0, y=0.0):
        if isinstance(x, tuple):
            x, y = x
        self.x = float(x)
        self.y = float(y)


class FakeRectangle:
    def __init__(self, x: float, y: float, width: float, height: float):
        self.x = float(x)
        self.y = float(y)
        self.width = float(width)
        self.height = float(height)


def test_canvas_draw_circle_variations(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: dict[str, list] = {
        "DrawCircleSectorLines": [],
        "DrawCircleSector": [],
        "DrawCircleGradient": [],
        "DrawCircleLinesV": [],
    }

    fake_rl = SimpleNamespace(
        BLACK=(0, 0, 0, 255),
        WHITE=(255, 255, 255, 255),
        DrawCircleSectorLines=lambda *args: calls["DrawCircleSectorLines"].append(
            args
        ),
        DrawCircleSector=lambda *args: calls["DrawCircleSector"].append(args),
        DrawCircleGradient=lambda *args: calls["DrawCircleGradient"].append(args),
        DrawCircleLinesV=lambda *args: calls["DrawCircleLinesV"].append(args),
    )

    monkeypatch.setattr(canvas_module, "rl", fake_rl)
    canvas = Canvas

    # Sector outline
    canvas.draw_circle(
        center=(0, 0), radius=10, sector_angles=(0, 90), outline_only=True
    )
    assert len(calls["DrawCircleSectorLines"]) == 1

    # Sector solid
    canvas.draw_circle(center=(0, 0), radius=10, sector_angles=(0, 90))
    assert len(calls["DrawCircleSector"]) == 1

    # Gradient
    canvas.draw_circle(center=(0, 0), radius=10, gradient_outer=(255, 0, 0, 255))
    assert len(calls["DrawCircleGradient"]) == 1
    assert len(calls["DrawCircleGradient"][0]) == 4
    center, radius = calls["DrawCircleGradient"][0][:2]
    assert center == (0.0, 0.0)
    assert radius == 10.0

    # Outline only
    canvas.draw_circle(center=(0, 0), radius=10, outline_only=True)
    assert len(calls["DrawCircleLinesV"]) == 1


def test_canvas_draw_rectangle_variations(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: dict[str, list] = {
        "DrawRectangleGradientV": [],
        "DrawRectangleGradientH": [],
        "DrawRectangleGradientEx": [],
        "DrawRectangleRoundedLinesEx": [],
        "DrawRectangleLinesEx": [],
        "DrawRectangleLines": [],
        "DrawRectangleRounded": [],
    }

    fake_rl = SimpleNamespace(
        BLACK=(0, 0, 0, 255),
        WHITE=(255, 255, 255, 255),
        DrawRectangleGradientV=lambda *args: calls["DrawRectangleGradientV"].append(
            args
        ),
        DrawRectangleGradientH=lambda *args: calls["DrawRectangleGradientH"].append(
            args
        ),
        DrawRectangleGradientEx=lambda *args: calls["DrawRectangleGradientEx"].append(
            args
        ),
        DrawRectangleRoundedLinesEx=lambda *args: calls[
            "DrawRectangleRoundedLinesEx"
        ].append(args),
        DrawRectangleLinesEx=lambda *args: calls["DrawRectangleLinesEx"].append(args),
        DrawRectangleLines=lambda *args: calls["DrawRectangleLines"].append(args),
        DrawRectangleRounded=lambda *args: calls["DrawRectangleRounded"].append(args),
    )

    monkeypatch.setattr(canvas_module, "rl", fake_rl)
    canvas = Canvas

    c1, c2 = (255, 0, 0, 255), (0, 255, 0, 255)
    c3, c4 = (0, 0, 255, 255), (255, 255, 0, 255)

    canvas.draw_rectangle(rect=(0, 0, 10, 10), gradient_v=(c1, c2))
    assert len(calls["DrawRectangleGradientV"]) == 1

    canvas.draw_rectangle(rect=(0, 0, 10, 10), gradient_h=(c1, c2))
    assert len(calls["DrawRectangleGradientH"]) == 1

    canvas.draw_rectangle(rect=(0, 0, 10, 10), gradient_ex=(c1, c2, c3, c4))
    assert len(calls["DrawRectangleGradientEx"]) == 1

    canvas.draw_rectangle(
        rect=(0, 0, 10, 10), outline_only=True, roundness=0.5, thickness=2.0
    )
    assert len(calls["DrawRectangleRoundedLinesEx"]) == 1

    canvas.draw_rectangle(rect=(0, 0, 10, 10), outline_only=True, thickness=2.0)
    assert len(calls["DrawRectangleLinesEx"]) == 1

    canvas.draw_rectangle(rect=(0, 0, 10, 10), outline_only=True)
    assert len(calls["DrawRectangleLines"]) == 1

    canvas.draw_rectangle(rect=(0, 0, 10, 10), roundness=0.5)
    assert len(calls["DrawRectangleRounded"]) == 1


def test_canvas_draw_ellipse_ring_triangle_poly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: dict[str, list] = {
        "DrawEllipseLinesV": [],
        "DrawEllipseV": [],
        "DrawRingLines": [],
        "DrawRing": [],
        "DrawTriangleLines": [],
        "DrawTriangle": [],
        "DrawPolyLinesEx": [],
        "DrawPolyLines": [],
        "DrawPoly": [],
    }

    fake_rl = SimpleNamespace(
        BLACK=(0, 0, 0, 255),
        WHITE=(255, 255, 255, 255),
        DrawEllipseLinesV=lambda *args: calls["DrawEllipseLinesV"].append(args),
        DrawEllipseV=lambda *args: calls["DrawEllipseV"].append(args),
        DrawRingLines=lambda *args: calls["DrawRingLines"].append(args),
        DrawRing=lambda *args: calls["DrawRing"].append(args),
        DrawTriangleLines=lambda *args: calls["DrawTriangleLines"].append(args),
        DrawTriangle=lambda *args: calls["DrawTriangle"].append(args),
        DrawPolyLinesEx=lambda *args: calls["DrawPolyLinesEx"].append(args),
        DrawPolyLines=lambda *args: calls["DrawPolyLines"].append(args),
        DrawPoly=lambda *args: calls["DrawPoly"].append(args),
    )

    monkeypatch.setattr(canvas_module, "rl", fake_rl)
    canvas = Canvas

    # Ellipse
    canvas.draw_ellipse(
        center=(5.5, 5.25),
        radius_h=10,
        radius_v=5,
        color=(255, 255, 255, 255),
        outline_only=True,
    )
    canvas.draw_ellipse(
        center=(5.5, 5.25), radius_h=10, radius_v=5, color=(255, 255, 255, 255)
    )
    assert len(calls["DrawEllipseLinesV"]) == 1
    assert len(calls["DrawEllipseV"]) == 1
    center_arg = calls["DrawEllipseV"][0][0]
    assert center_arg == (5.5, 5.25)

    # Ring
    canvas.draw_ring(
        center=(0, 0),
        inner_radius=5.0,
        outer_radius=10.0,
        segments=16,
        color=(255, 255, 255, 255),
        outline_only=True,
    )
    canvas.draw_ring(
        center=(0, 0),
        inner_radius=5.0,
        outer_radius=10.0,
        segments=16,
        color=(255, 255, 255, 255),
    )
    assert len(calls["DrawRingLines"]) == 1
    assert len(calls["DrawRing"]) == 1

    # Triangle
    canvas.draw_triangle(v1=(0, 0), v2=(1, 0), v3=(0, 1), outline_only=True)
    canvas.draw_triangle(v1=(0, 0), v2=(1, 0), v3=(0, 1))
    assert len(calls["DrawTriangleLines"]) == 1
    assert len(calls["DrawTriangle"]) == 1

    # Per-vertex gradient: three solid sub-triangles (no rlgl)
    calls["DrawTriangle"].clear()
    canvas.draw_triangle(
        v1=(0, 0),
        v2=(10, 0),
        v3=(0, 10),
        gradient=((255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255)),
    )
    assert len(calls["DrawTriangle"]) == 3

    # Poly
    canvas.draw_poly(
        center=(0, 0), sides=5, radius=10.0, outline_only=True, thickness=2.0
    )
    canvas.draw_poly(center=(0, 0), sides=5, radius=10.0, outline_only=True)
    canvas.draw_poly(center=(0, 0), sides=5, radius=10.0)
    assert len(calls["DrawPolyLinesEx"]) == 1
    assert len(calls["DrawPolyLines"]) == 1
    assert len(calls["DrawPoly"]) == 1


def test_canvas_draw_pixel(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: dict[str, list] = {
        "DrawPixel": [],
        "DrawPixelV": [],
    }

    fake_rl = SimpleNamespace(
        BLACK=(0, 0, 0, 255),
        WHITE=(255, 255, 255, 255),
        DrawPixel=lambda *args: calls["DrawPixel"].append(args),
        DrawPixelV=lambda *args: calls["DrawPixelV"].append(args),
    )

    monkeypatch.setattr(canvas_module, "rl", fake_rl)
    canvas = Canvas

    canvas.draw_pixel(pos=(1, 2), color=(255, 255, 255, 255))
    assert len(calls["DrawPixelV"]) == 1
    # pyrefly: ignore [bad-argument-type]
    canvas.draw_pixel(pos=FakeVector2(1, 2), color=(255, 255, 255, 255))
    assert len(calls["DrawPixelV"]) == 2


def test_canvas_gpu_state_methods(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: dict[str, list] = {
        "BeginScissorMode": [],
        "EndScissorMode": [],
        "BeginBlendMode": [],
        "EndBlendMode": [],
        "BeginShaderMode": [],
        "EndShaderMode": [],
        "BeginTextureMode": [],
        "EndTextureMode": [],
    }

    fake_rl = SimpleNamespace(
        GetScreenWidth=lambda: 800,
        GetScreenHeight=lambda: 600,
        BeginScissorMode=lambda *args: calls["BeginScissorMode"].append(args),
        EndScissorMode=lambda *args: calls["EndScissorMode"].append(args),
        BeginBlendMode=lambda *args: calls["BeginBlendMode"].append(args),
        EndBlendMode=lambda *args: calls["EndBlendMode"].append(args),
        BeginShaderMode=lambda *args: calls["BeginShaderMode"].append(args),
        EndShaderMode=lambda *args: calls["EndShaderMode"].append(args),
        BeginTextureMode=lambda *args: calls["BeginTextureMode"].append(args),
        EndTextureMode=lambda *args: calls["EndTextureMode"].append(args),
    )

    monkeypatch.setattr(canvas_module, "rl", fake_rl)
    canvas = Canvas

    canvas.begin_scissor_mode(10, 10, 100, 100)
    assert len(calls["BeginScissorMode"]) == 1

    # Test scissor clamping (out of bounds)
    canvas.begin_scissor_mode(1000, 1000, 100, 100)
    assert calls["BeginScissorMode"][-1] == (0, 0, 0, 0)

    canvas.end_scissor_mode()
    assert len(calls["EndScissorMode"]) == 1

    canvas.begin_blend_mode(1)
    canvas.end_blend_mode()
    assert len(calls["BeginBlendMode"]) == 1
    assert len(calls["EndBlendMode"]) == 1

    shader = Shader(SimpleNamespace(id=2))
    # pyrefly: ignore [bad-argument-type]
    canvas.begin_shader_mode(shader)
    canvas.end_shader_mode()
    assert len(calls["BeginShaderMode"]) == 1
    assert len(calls["EndShaderMode"]) == 1

    texture = RenderTexture(SimpleNamespace())
    # pyrefly: ignore [bad-argument-type]
    canvas.begin_texture_mode(texture)
    canvas.end_texture_mode()
    assert len(calls["BeginTextureMode"]) == 1
    assert len(calls["EndTextureMode"]) == 1
