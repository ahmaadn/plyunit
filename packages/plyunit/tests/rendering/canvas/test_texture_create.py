"""Canvas ``create_texture`` API (bake Canvas2D commands -> Texture2D) without GPU."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

import pytest
from raylib.enums import TextureFilter

import plyunit.rendering.canvas as canvas_mod
from plyunit.handler import Shader, Texture2D
from plyunit.rendering.canvas import Canvas2D, create_texture
from plyunit.rendering.enum import BlendMode
from plyunit.rendering.scopes import blend_mode


class FakeBakeRl:
    """Fake raylib that records the render-texture bake lifecycle."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self._next_id = 500
        self.ffi = SimpleNamespace(addressof=lambda x: x)

    BLANK = (0, 0, 0, 0)
    BLACK = (0, 0, 0, 255)
    WHITE = (255, 255, 255, 255)

    def LoadRenderTexture(self, w, h):
        self.calls.append(("rt_load", int(w), int(h)))
        return SimpleNamespace(
            id=1, texture=SimpleNamespace(id=101, width=int(w), height=int(h))
        )

    def UnloadRenderTexture(self, target):
        self.calls.append(("rt_unload", target.texture.id))

    def BeginTextureMode(self, target):
        self.calls.append(("rt_begin", target.texture.id))

    def EndTextureMode(self):
        self.calls.append(("rt_end",))

    def BeginBlendMode(self, mode):
        self.calls.append(("blend_begin", mode))

    def EndBlendMode(self):
        self.calls.append(("blend_end",))

    def BeginShaderMode(self, shader):
        self.calls.append(("shader_begin", shader))

    def EndShaderMode(self):
        self.calls.append(("shader_end",))

    def ClearBackground(self, color):
        self.calls.append(("clear", color))

    def LoadImageFromTexture(self, texture):
        self.calls.append(("readback", texture.id))
        return SimpleNamespace(width=texture.width, height=texture.height)

    def ImageFlipVertical(self, image):
        self.calls.append(("flip", image.width, image.height))

    def LoadTextureFromImage(self, image):
        self._next_id += 1
        texture = SimpleNamespace(
            id=self._next_id, width=image.width, height=image.height
        )
        self.calls.append(("upload", texture.id, image.width, image.height))
        return texture

    def UnloadImage(self, image):
        self.calls.append(("image_unload", image.width, image.height))

    def SetTextureFilter(self, texture, flt):
        self.calls.append(("set_filter", texture.id, int(flt)))

    def DrawRectangleRec(self, rect, color):
        self.calls.append(("draw_rect", rect, color))

    def DrawCircleV(self, center, radius, color):
        self.calls.append(("draw_circle", center, radius, color))


@pytest.fixture()
def fake_rl(monkeypatch: pytest.MonkeyPatch) -> FakeBakeRl:
    fake = FakeBakeRl()
    monkeypatch.setattr(canvas_mod, "rl", fake)
    return fake


def test_removed_create_shape_helpers_are_gone() -> None:
    for removed in (
        "create_rect",
        "create_rects",
        "create_circle",
        "create_circles",
        "create_line",
        "create_lines",
        "create_poly",
        "create_polys",
        "create_triangle",
        "create_triangles",
    ):
        assert not hasattr(Canvas2D, removed)
        assert not hasattr(canvas_mod, removed)
        assert removed not in canvas_mod.__all__


def test_create_texture_bakes_standalone_texture(fake_rl: FakeBakeRl) -> None:
    texture = create_texture(
        20,
        10,
        lambda c: c.draw_rectangle(rect=(0, 0, 20, 10), color=(255, 0, 0, 255)),
    )

    assert isinstance(texture, Texture2D)
    assert texture.width == 20
    assert texture.height == 10
    assert fake_rl.calls == [
        ("rt_load", 20, 10),
        ("rt_begin", 101),
        ("clear", (0, 0, 0, 0)),
        ("draw_rect", (0.0, 0.0, 20.0, 10.0), (255, 0, 0, 255)),
        ("rt_end",),
        ("readback", 101),
        ("flip", 20, 10),
        ("upload", 501, 20, 10),
        ("image_unload", 20, 10),
        ("rt_unload", 101),
    ]


def test_create_texture_clamps_minimum_size_and_applies_modes(
    fake_rl: FakeBakeRl,
) -> None:
    shader = Shader(cast("Any", SimpleNamespace(id=7)))
    texture = Canvas2D.create_texture(
        0.2,
        0,
        lambda c: c.draw_circle(center=(0.5, 0.5), radius=0.5, color=(0, 0, 255, 255)),
        clear_color=(10, 20, 30, 255),
        blend=blend_mode(BlendMode.ADDITIVE),
        shader=shader,
        texture_filter=TextureFilter.TEXTURE_FILTER_BILINEAR,
    )

    assert texture.width == 1
    assert texture.height == 1
    assert ("clear", (10, 20, 30, 255)) in fake_rl.calls
    assert ("blend_begin", int(BlendMode.ADDITIVE)) in fake_rl.calls
    assert ("shader_begin", shader.raw_shader) in fake_rl.calls
    expected_filter = ("set_filter", 501, int(TextureFilter.TEXTURE_FILTER_BILINEAR))
    assert expected_filter in fake_rl.calls
    # Sub-modes unwind in reverse order before rt_end
    shader_end_idx = fake_rl.calls.index(("shader_end",))
    blend_end_idx = fake_rl.calls.index(("blend_end",))
    rt_end_idx = fake_rl.calls.index(("rt_end",))
    assert shader_end_idx < blend_end_idx < rt_end_idx


def test_create_texture_unloads_render_texture_on_draw_error(
    fake_rl: FakeBakeRl,
) -> None:
    def boom(_c: Canvas2D) -> None:
        raise RuntimeError("draw failed")

    with pytest.raises(RuntimeError, match="draw failed"):
        create_texture(16, 16, boom)

    assert ("rt_end",) in fake_rl.calls
    assert ("rt_unload", 101) in fake_rl.calls
