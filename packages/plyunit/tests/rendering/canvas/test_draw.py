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
        DrawLineBezier=lambda *a: calls.append(("line_bezier", a)),
        DrawCircle=lambda *a: calls.append(("circle", a)),
        DrawCircleV=lambda *a: calls.append(("circle_v", a)),
        DrawCircleSector=lambda *a: calls.append(("circle_sector", a)),
        DrawCircleSectorLines=lambda *a: calls.append(("circle_sector_lines", a)),
        DrawCircleGradient=lambda *a: calls.append(("circle_grad", a)),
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
        DrawRectangleRounded=lambda *a: calls.append(("rect_round", a)),
        DrawRectangleRoundedLinesEx=lambda *a: calls.append(("rect_round_lines", a)),
        DrawRectangleGradientV=lambda *a: calls.append(("rect_grad_v", a)),
        DrawRectangleGradientH=lambda *a: calls.append(("rect_grad_h", a)),
        DrawRectangleGradientEx=lambda *a: calls.append(("rect_grad_ex", a)),
        DrawTriangle=lambda *a: calls.append(("tri", a)),
        DrawTriangleLines=lambda *a: calls.append(("tri_lines", a)),
        DrawPoly=lambda *a: calls.append(("poly", a)),
        DrawPolyLines=lambda *a: calls.append(("poly_lines", a)),
        DrawPolyLinesEx=lambda *a: calls.append(("poly_lines_ex", a)),
        DrawText=lambda *a: calls.append(("text", a)),
        DrawTextEx=lambda *a: calls.append(("text_ex", a)),
        DrawTextPro=lambda *a: calls.append(("text_pro", a)),
        DrawTextCodepoint=lambda *a: calls.append(("text_cp", a)),
        DrawTextCodepoints=lambda *a: calls.append(("text_cps", a)),
        DrawTexture=lambda *a: calls.append(("tex", a)),
        DrawTextureV=lambda *a: calls.append(("tex_v", a)),
        DrawTextureEx=lambda *a: calls.append(("tex_ex", a)),
        DrawTextureRec=lambda *a: calls.append(("tex_rec", a)),
        DrawTexturePro=lambda *a: calls.append(("tex_pro", a)),
        DrawTextureNPatch=lambda *a: calls.append(("tex_npatch", a)),
        NPATCH_NINE_PATCH=0,
        NPATCH_THREE_PATCH_VERTICAL=1,
        NPATCH_THREE_PATCH_HORIZONTAL=2,
        BeginScissorMode=lambda *a: calls.append(("scissor", a)),
        EndScissorMode=lambda: calls.append(("end_scissor",)),
        BeginBlendMode=lambda m: calls.append(("blend", m)),
        EndBlendMode=lambda: calls.append(("end_blend",)),
        BeginShaderMode=lambda s: calls.append(("shader", s)),
        EndShaderMode=lambda: calls.append(("end_shader",)),
        BeginTextureMode=lambda t: calls.append(("texmode", t)),
        EndTextureMode=lambda: calls.append(("end_texmode",)),
        LoadRenderTexture=lambda w, h: SimpleNamespace(
            id=99, texture=SimpleNamespace(id=100, width=w, height=h, format=7)
        ),
        UnloadRenderTexture=lambda t: calls.append(("unload_rt", t)),
        GenTextureMipmaps=lambda t: calls.append(("mipmaps", t)),
        SetTextureFilter=lambda t, m: calls.append(("filter", t, m)),
        LoadImageFromTexture=lambda t: SimpleNamespace(data=object(), width=8, height=8),
        ImageFlipVertical=lambda img: calls.append(("flip_v", img)),
        LoadTextureFromImage=lambda img: SimpleNamespace(id=77, width=8, height=8, format=7),
        UnloadImage=lambda img: calls.append(("unload_img", img)),
        rlPushMatrix=lambda: calls.append(("push",)),
        rlPopMatrix=lambda: calls.append(("pop",)),
        rlTranslatef=lambda *a: calls.append(("translate", a)),
        rlRotatef=lambda *a: calls.append(("rotate", a)),
        ClearBackground=lambda c: calls.append(("clear", c)),
        GetScreenWidth=lambda: 800,
        GetScreenHeight=lambda: 600,
        GetFontDefault=lambda: SimpleNamespace(name="default"),
        ffi=SimpleNamespace(new=lambda t, v: (t, v)),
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
    Canvas.begin_scissor_mode(1000, 1000, 10, 10)
    Canvas.end_scissor_mode()
    Canvas.begin_blend_mode(1)
    Canvas.end_blend_mode()
    # pyrefly: ignore [bad-argument-type]
    Canvas.begin_shader_mode(Shader(SimpleNamespace(id=1)))
    Canvas.end_shader_mode()
    released = Shader(SimpleNamespace(id=2))
    released._valid = False
    with pytest.raises(ValueError, match="released"):
        Canvas.begin_shader_mode(released)
    assert any(c[0] == "scissor" for c in calls)
    assert any(c[0] == "blend" for c in calls)


def test_canvas_text_and_texture(fake_pr):
    calls = fake_pr
    Canvas.draw_text(text="hi", pos=(0, 0), font_size=16, color=(255, 255, 255, 255))
    Canvas.draw_text(
        text="rot",
        pos=(1, 2),
        font_size=16,
        color=(255, 255, 255, 255),
        origin=(4, 4),
        rotation=15.0,
    )
    Canvas.draw_text(codepoint=65, pos=(0, 0), font_size=16, color=(255, 255, 255, 255))
    Canvas.draw_text(
        codepoints=[65, 66], pos=(0, 0), font_size=16, color=(255, 255, 255, 255)
    )
    tex = Texture2D.from_raw(SimpleNamespace(id=1, width=8, height=8, format=7))
    # pyrefly: ignore [bad-argument-type]
    Canvas.draw_texture(texture=tex, pos=(0, 0))
    Canvas.draw_texture(texture=None, pos=(0, 0))
    Canvas.draw_texture(texture=tex, pos=(0, 0), rotation=45.0, scale=2.0)
    Canvas.draw_texture(
        texture=tex, pos=(0, 0), source=(0, 0, -4, -4), dest=(1, 2, 4, 4)
    )
    from plyunit.core.types import NPatchInfo

    Canvas.draw_texture(
        texture=tex,
        pos=(0, 0),
        npatch_info=NPatchInfo(
            source=(0, 0, 8, 8), left=2, top=2, right=2, bottom=2, layout="nine_patch"
        ),
    )
    assert any(c[0].startswith("text") or c[0].startswith("tex") for c in calls)


def test_canvas_converters_and_guards(monkeypatch: pytest.MonkeyPatch):
    def _raise_type_error(_obj: object) -> object:
        raise TypeError("not cdata")

    monkeypatch.setattr(Canvas.ffi, "ctype_of", _raise_type_error)
    v = SimpleNamespace(x=1.0, y=2.0)
    c = SimpleNamespace(r=10, g=20, b=30, a=40)
    r = SimpleNamespace(x=1.0, y=2.0, width=3.0, height=4.0)
    assert Canvas.is_vec2(v) is True
    assert Canvas.is_vec2((1, 2)) is False
    assert Canvas.is_color(c) is True
    assert Canvas.is_color((1, 2, 3, 4)) is False
    assert Canvas.is_rect(r) is True
    assert Canvas.is_rect((1, 2, 3, 4)) is False
    assert Canvas.to_vec2(v) == (1.0, 2.0)
    assert Canvas.to_vec2((3, 4)) == (3.0, 4.0)
    assert Canvas.to_rect(r) == (1.0, 2.0, 3.0, 4.0)
    assert Canvas.to_rect((1, 2, 3, 4)) == (1.0, 2.0, 3.0, 4.0)
    assert Canvas.to_color(c) == (10, 20, 30, 40)
    assert Canvas.to_color((1, 2, 3)) == (1, 2, 3, 255)
    assert Canvas.to_color(123, default=(5, 6, 7, 8)) == (5, 6, 7, 8)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        Canvas.to_vec2(123)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        Canvas.to_rect(123)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        Canvas.to_color(123)  # type: ignore[arg-type]


def test_canvas_advanced_shapes_and_batches(fake_pr):
    calls = fake_pr
    Canvas.draw_line(
        start=(0, 0),
        end=(10, 10),
        color=(255, 0, 0, 255),
        thickness=3.0,
        bezier=True,
        rotation=10.0,
    )
    Canvas.draw_line(
        start=(0, 0), end=(10, 10), color=(255, 0, 0, 255), thickness=2.0
    )
    Canvas.draw_circle(
        radius=10,
        center=(5, 5),
        color=(255, 0, 0, 255),
        border_color=(0, 255, 0, 255),
        thickness=2.0,
        sector_angles=(0.0, 90.0),
        rotation=15.0,
    )
    Canvas.draw_circle(
        radius=10,
        color=(255, 0, 0, 255),
        gradient_outer=(0, 0, 255, 255),
        outline_only=False,
    )
    Canvas.draw_circle(
        radius=10,
        color=(255, 0, 0, 255),
        outline_only=True,
        sector_angles=(0.0, 180.0),
    )
    Canvas.draw_circle(radius=10, color=(255, 0, 0, 255), outline_only=True)
    Canvas.draw_ellipse(
        radius_h=4, radius_v=2, color=(1, 1, 1, 255), outline_only=True
    )
    Canvas.draw_ring(
        inner_radius=2, outer_radius=5, segments=8, color=(1, 1, 1, 255)
    )
    Canvas.draw_ring(
        inner_radius=2,
        outer_radius=5,
        segments=8,
        color=(1, 1, 1, 255),
        outline_only=True,
    )

    # Rectangles: gradients, transforms, rounded, partial corners, outline
    red = (255, 0, 0, 255)
    blue = (0, 0, 255, 255)
    Canvas.draw_rectangle(
        rect=(0, 0, 20, 20), gradient_v=(red, blue), rotation=10.0, origin=(5, 5)
    )
    Canvas.draw_rectangle(rect=(0, 0, 20, 20), gradient_h=(red, blue))
    Canvas.draw_rectangle(
        rect=(0, 0, 20, 20), gradient_ex=(red, blue, red, blue)
    )
    Canvas.draw_rectangle(rect=(0, 0, 20, 20), color=red, border_color=blue)
    Canvas.draw_rectangle(
        rect=(0, 0, 20, 20), color=red, outline_only=True, thickness=2.0
    )
    Canvas.draw_rectangle(rect=(0, 0, 20, 20), color=red, outline_only=True)
    Canvas.draw_rectangle(
        rect=(0, 0, 20, 20), color=red, roundness=0.5, border_color=blue
    )
    Canvas.draw_rectangle(
        rect=(0, 0, 20, 20),
        color=red,
        roundness=0.5,
        round_tl=False,
        round_br=False,
        border_color=blue,
    )
    Canvas.draw_rectangle(
        rect=(0, 0, 20, 20),
        color=red,
        roundness=0.5,
        round_tr=False,
        round_bl=False,
    )

    # Triangles & polys
    Canvas.draw_triangle(
        v1=(0, 0),
        v2=(10, 0),
        v3=(0, 10),
        gradient=(red, blue, red),
        border_color=blue,
        thickness=2.0,
        rotation=10.0,
    )
    Canvas.draw_triangle(
        v1=(0, 0), v2=(10, 0), v3=(0, 10), color=red, outline_only=True
    )
    Canvas.draw_poly(
        sides=6,
        radius=10,
        color=red,
        border_color=blue,
        thickness=2.0,
        origin=(1, 1),
    )
    Canvas.draw_poly(sides=6, radius=10, color=red, outline_only=True)

    # Batches (empty + populated)
    Canvas.draw_rectangle_batch()
    Canvas.draw_rectangle_batch(rects=[(0, 0, 5, 5)], colors=[red])
    Canvas.draw_circle_batch()
    Canvas.draw_circle_batch(centers=[(1, 2)], radii=[3.0], colors=[red])
    Canvas.draw_line_batch()
    Canvas.draw_line_batch(starts=[(0, 0)], ends=[(1, 1)], colors=[red])
    Canvas.draw_triangle_batch()
    Canvas.draw_triangle_batch(
        v1s=[(0, 0)], v2s=[(1, 0)], v3s=[(0, 1)], colors=[red]
    )
    assert any(c[0] == "rect_grad_ex" for c in calls)
    assert any(c[0] == "poly_lines_ex" for c in calls)


def test_canvas_render_texture_and_create_texture(fake_pr, monkeypatch):
    calls = fake_pr
    monkeypatch.setattr(Canvas.ffi, "ptr", lambda x: x)
    rt = Canvas.load_render_texture(16, 16)
    Canvas.begin_texture_mode(rt)
    Canvas.clear_background((0, 0, 0, 255))
    Canvas.end_texture_mode()
    Canvas.gen_mipmaps(rt)
    Canvas.set_texture_filter(rt, 0)
    with pytest.raises(ValueError, match="filter_mode"):
        Canvas.set_texture_filter(rt, True)
    with pytest.raises(ValueError, match="Unknown texture filter"):
        Canvas.set_texture_filter(rt, 999)
    Canvas.unload_render_texture(rt)

    baked = Canvas.create_texture(
        8.2,
        8.0,
        lambda c: c.draw_rectangle(rect=(0, 0, 4, 4), color=(255, 0, 0, 255)),
        texture_filter=1,
    )
    assert isinstance(baked, Texture2D)
    assert any(c[0] == "flip_v" for c in calls)
    assert any(c[0] == "unload_img" for c in calls)
    assert any(c[0] == "unload_rt" for c in calls)
