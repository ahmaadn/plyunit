from __future__ import annotations

import importlib
from types import SimpleNamespace

import pytest

import plyunit as pu
import plyunit.rendering.canvas as canvas_module
import plyunit.rendering.renderer as renderer_module
from plyunit.handler import Font, Texture2D

unit_module = importlib.import_module("plyunit.core.units.unit")


class _FakeUbr:
    capacity = 256

    def init(self, n: int) -> None:
        self.capacity = n

    def shutdown(self) -> None:
        pass

    def submit_frame(self, **kwargs) -> None:
        pass


@pytest.fixture()
def isolated_registry(monkeypatch: pytest.MonkeyPatch) -> pu.UnitRegistry:
    registry = pu.UnitRegistry()
    monkeypatch.setattr(unit_module, "units", registry)
    monkeypatch.setattr(pu, "units", registry, raising=False)
    return registry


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


def test_canvas_draw_texture_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: dict[str, list[tuple[object, ...]]] = {
        "DrawTextureV": [],
        "DrawTextureEx": [],
        "DrawTexturePro": [],
        "DrawTextureRec": [],
        "DrawTextureNPatch": [],
    }

    fake_rl = SimpleNamespace(
        BLACK=(0, 0, 0, 255),
        WHITE=(255, 255, 255, 255),
        DrawTextureV=lambda *args: calls["DrawTextureV"].append(args),
        DrawTextureEx=lambda *args: calls["DrawTextureEx"].append(args),
        DrawTexturePro=lambda *args: calls["DrawTexturePro"].append(args),
        DrawTextureRec=lambda *args: calls["DrawTextureRec"].append(args),
        DrawTextureNPatch=lambda *args: calls["DrawTextureNPatch"].append(args),
    )

    monkeypatch.setattr(canvas_module, "rl", fake_rl)
    canvas = canvas_module

    texture = Texture2D.from_raw(SimpleNamespace(id=1, width=16, height=8, format=7))

    # pyrefly: ignore [bad-argument-type]
    canvas.draw_texture(texture=texture, pos=(10.2, 20.9), tint=(1, 2, 3, 4))
    canvas.draw_texture(
        # pyrefly: ignore [bad-argument-type]
        texture=texture,
        pos=(2.0, 3.0),
        rotation=45.0,
        scale=2.0,
        tint=(5, 6, 7, 8),
    )
    canvas.draw_texture(
        # pyrefly: ignore [bad-argument-type]
        texture=texture,
        pos=(2.0, 3.0),
        source=(0.0, 0.0, 8.0, 4.0),
        dest=(1.0, 2.0, 8.0, 4.0),
        origin=(1.0, 2.0),
        rotation=10.0,
        tint=(5, 6, 7, 8),
    )
    canvas.draw_texture(
        # pyrefly: ignore [bad-argument-type]
        texture=texture,
        pos=(2.0, 3.0),
        source=(0.0, 0.0, 8.0, 4.0),
        # pyrefly: ignore [bad-argument-type]
        dest=None,
        tint=(5, 6, 7, 8),
    )
    # pyrefly: ignore [bad-argument-type]
    canvas.draw_texture(texture=None, pos=(0.0, 0.0))

    assert len(calls["DrawTextureV"]) == 1
    assert len(calls["DrawTextureEx"]) == 1
    # source without dest → pro; source+dest → pro (both use DrawTexturePro)
    assert len(calls["DrawTexturePro"]) >= 1
    assert len(calls["DrawTextureNPatch"]) == 0


def test_canvas_primitives_and_color_helpers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: dict[str, list[tuple[object, ...]]] = {
        "DrawRectangleRec": [],
        "DrawRectanglePro": [],
        "DrawCircleV": [],
        "DrawLineEx": [],
        "DrawLineBezier": [],
        "DrawTextEx": [],
        "DrawTextCodepoints": [],
        "DrawText": [],
    }

    fake_rl = SimpleNamespace(
        BLACK=(0, 0, 0, 255),
        WHITE=(255, 255, 255, 255),
        ffi=SimpleNamespace(new=lambda kind, values: values),
        DrawRectangleRec=lambda *args: calls["DrawRectangleRec"].append(args),
        DrawRectanglePro=lambda *args: calls["DrawRectanglePro"].append(args),
        DrawCircleV=lambda *args: calls["DrawCircleV"].append(args),
        DrawLineEx=lambda *args: calls["DrawLineEx"].append(args),
        DrawLineBezier=lambda *args: calls["DrawLineBezier"].append(args),
        DrawTextEx=lambda *args: calls["DrawTextEx"].append(args),
        DrawTextCodepoints=lambda *args: calls["DrawTextCodepoints"].append(args),
        DrawText=lambda *args: calls["DrawText"].append(args),
        GetFontDefault=lambda: "font",
        rlPushMatrix=lambda: None,
        rlPopMatrix=lambda: None,
        rlTranslatef=lambda *args: None,
        rlRotatef=lambda *args: None,
    )

    monkeypatch.setattr(canvas_module, "rl", fake_rl)
    canvas = canvas_module

    canvas.draw_rectangle(rect=(1.0, 2.0, 3.0, 4.0), color=(255, 0, 0, 255))
    canvas.draw_rectangle(
        rect=(1.0, 2.0, 3.0, 4.0), color=(255, 0, 0, 255), rotation=10.0
    )

    canvas.draw_circle(center=(10.0, 11.0), radius=12.0, color=(0, 255, 0, 255))

    canvas.draw_line(
        start=(1.0, 1.0),
        end=(2.0, 2.0),
        color=(10, 10, 10, 255),
        thickness=2.0,
    )
    canvas.draw_line(
        start=(3.0, 3.0),
        end=(4.0, 4.0),
        color=(11, 11, 11, 255),
        thickness=9.0,
        bezier=True,
    )

    canvas.draw_text(
        text="hello",
        pos=(5.0, 6.0),
        font_size=20,
        color=(1, 1, 1, 255),
        # pyrefly: ignore [bad-argument-type]
        font=Font.from_raw(
            SimpleNamespace(
                baseSize=16,
                glyphCount=95,
                texture=SimpleNamespace(id=9, width=64, height=64, format=7),
            )
        ),
        spacing=2.0,
    )
    canvas.draw_text(
        text="fallback",
        pos=(7.0, 8.0),
        font_size=18,
        color=(2, 2, 2, 255),
    )
    canvas.draw_text(
        text="ignored",
        pos=(9.0, 10.0),
        font_size=16,
        color=(3, 3, 3, 255),
        codepoints=[65, 66],
        # pyrefly: ignore [bad-argument-type]
        font=Font.from_raw(
            SimpleNamespace(
                baseSize=16,
                glyphCount=95,
                texture=SimpleNamespace(id=9, width=64, height=64, format=7),
            )
        ),
    )

    assert canvas.color((3, 4, 5, 6)) == (3, 4, 5, 6)
    assert canvas.rgb(1, 2, 3) == (1, 2, 3, 255)
    assert canvas.rgba(1, 2, 3, 4) == (1, 2, 3, 4)
    assert canvas_module.color((5, 6, 7, 8)) == (5, 6, 7, 8)
    assert canvas_module.rgb(5, 6, 7) == (5, 6, 7, 255)
    assert canvas_module.rgba(5, 6, 7, 8) == (5, 6, 7, 8)
    assert canvas_module.to_vec2((1, 2)) == (1.0, 2.0)
    assert canvas_module.to_rect((1, 2, 3, 4)) == (1.0, 2.0, 3.0, 4.0)

    assert canvas.draw_rectangle is not None

    assert len(calls["DrawRectangleRec"]) == 2
    assert len(calls["DrawRectanglePro"]) == 0
    assert len(calls["DrawCircleV"]) == 1
    assert len(calls["DrawLineEx"]) == 1
    assert len(calls["DrawLineBezier"]) == 1
    assert len(calls["DrawTextEx"]) == 2
    assert len(calls["DrawTextCodepoints"]) == 1


def test_canvas_module_is_canvas_backend() -> None:
    assert canvas_module.draw_texture is not None
    assert callable(canvas_module.to_color)


def test_renderer_flush_orders_by_layer_and_z(
    isolated_registry: pu.UnitRegistry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ = isolated_registry

    calls: list[str] = []

    fake_rl = SimpleNamespace(
        BLACK=(0, 0, 0, 255),
        WHITE=(255, 255, 255, 255),
        DrawCircleV=lambda *args: calls.append("circle"),
        DrawRectangleRec=lambda *args: calls.append("rectangle"),
        GetFontDefault=lambda: "font",
        DrawTextEx=lambda *args: calls.append("text_ex"),
    )

    monkeypatch.setattr(canvas_module, "rl", fake_rl)

    # pyrefly: ignore [bad-argument-type]
    renderer = renderer_module.Renderer(canvas=canvas_module, ubr=_FakeUbr())

    renderer.render_text(
        z=1,
        layer=renderer_module.Layer.WORLD,
        text="HP",
        pos=(1.0, 2.0),
        font_size=14,
        color=(255, 255, 255, 255),
    )
    renderer.render_custom(
        z=0,
        layer=renderer_module.Layer.WORLD,
        draw_func=lambda canvas: canvas.draw_circle(
            center=(0.0, 0.0), radius=2.0, color=(1, 1, 1, 255)
        ),
    )

    def custom_draw(canvas):
        calls.append("custom")
        assert canvas is canvas_module

    renderer.render_custom(
        z=0,
        layer=renderer_module.Layer.UI,
        draw_func=custom_draw,
    )
    renderer.render_custom(
        z=2,
        layer=renderer_module.Layer.UI,
        draw_func=lambda canvas: canvas.draw_rectangle(
            rect=(0.0, 0.0, 1.0, 1.0), color=(2, 2, 2, 255)
        ),
    )

    renderer.flush()

    assert calls == ["circle", "text_ex", "custom", "rectangle"]


def test_renderer_partial_flush_keeps_ui_layers_for_later(
    isolated_registry: pu.UnitRegistry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ = isolated_registry

    calls: list[str] = []

    fake_rl = SimpleNamespace(
        BLACK=(0, 0, 0, 255),
        WHITE=(255, 255, 255, 255),
        DrawCircleV=lambda *args: calls.append("circle"),
        DrawRectangleRec=lambda *args: calls.append("rectangle"),
        GetFontDefault=lambda: "font",
        DrawTextEx=lambda *args: calls.append("text_ex"),
    )

    monkeypatch.setattr(canvas_module, "rl", fake_rl)

    # pyrefly: ignore [bad-argument-type]
    renderer = renderer_module.Renderer(canvas=canvas_module, ubr=_FakeUbr())

    renderer.render_custom(
        z=0,
        layer=renderer_module.Layer.WORLD,
        draw_func=lambda canvas: canvas.draw_circle(
            center=(0.0, 0.0), radius=2.0, color=(1, 1, 1, 255)
        ),
    )
    renderer.render_text(
        z=1,
        layer=renderer_module.Layer.EFFECTS,
        text="HP",
        pos=(1.0, 2.0),
        font_size=14,
        color=(255, 255, 255, 255),
    )
    renderer.render_custom(
        z=0,
        layer=renderer_module.Layer.UI,
        draw_func=lambda canvas: calls.append("custom"),
    )

    renderer.flush(max_layer=renderer_module.Layer.EFFECTS)
    assert calls == ["circle", "text_ex"]

    renderer.flush(min_layer=renderer_module.Layer.UI)
    assert calls == ["circle", "text_ex", "custom"]


def test_renderer_missing_required_submit_argument_raises(
    isolated_registry: pu.UnitRegistry,
) -> None:
    _ = isolated_registry
    # pyrefly: ignore [bad-argument-type]
    renderer = renderer_module.Renderer(canvas=canvas_module, ubr=_FakeUbr())

    with pytest.raises(TypeError):
        renderer.render_custom(z=0, layer=renderer_module.Layer.UI)  # type: ignore[call-arg]


def test_canvas_batch_draw_methods(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: dict[str, list[tuple[object, ...]]] = {
        "DrawRectangleRec": [],
        "DrawCircleV": [],
        "DrawLineV": [],
        "DrawTriangle": [],
    }

    fake_rl = SimpleNamespace(
        BLACK=(0, 0, 0, 255),
        WHITE=(255, 255, 255, 255),
        DrawRectangleRec=lambda *args: calls["DrawRectangleRec"].append(args),
        DrawCircleV=lambda *args: calls["DrawCircleV"].append(args),
        DrawLineV=lambda *args: calls["DrawLineV"].append(args),
        DrawTriangle=lambda *args: calls["DrawTriangle"].append(args),
    )

    monkeypatch.setattr(canvas_module, "rl", fake_rl)
    canvas = canvas_module

    # Test rectangle batch
    canvas.draw_rectangle_batch(
        rects=[(0, 0, 10, 10), (10, 10, 20, 20)],
        colors=[(255, 0, 0, 255), (0, 255, 0, 255)],
    )
    # pyrefly: ignore [bad-argument-type]
    canvas.draw_rectangle_batch(rects=None, colors=None)

    # Test circle batch
    canvas.draw_circle_batch(
        centers=[(0, 0), (10, 10)],
        radii=[5.0, 10.0],
        colors=[(255, 0, 0, 255), (0, 255, 0, 255)],
    )
    # pyrefly: ignore [bad-argument-type]
    canvas.draw_circle_batch(centers=None, radii=None, colors=None)

    # Test line batch
    canvas.draw_line_batch(
        starts=[(0, 0), (5, 5)],
        ends=[(10, 10), (15, 15)],
        colors=[(255, 0, 0, 255), (0, 255, 0, 255)],
    )
    # pyrefly: ignore [bad-argument-type]
    canvas.draw_line_batch(starts=None, ends=None, colors=None)

    # Test triangle batch
    canvas.draw_triangle_batch(
        v1s=[(0, 0), (5, 5)],
        v2s=[(10, 0), (15, 5)],
        v3s=[(5, 10), (10, 15)],
        colors=[(255, 0, 0, 255), (0, 255, 0, 255)],
    )
    # pyrefly: ignore [bad-argument-type]
    canvas.draw_triangle_batch(v1s=None, v2s=None, v3s=None, colors=None)

    assert len(calls["DrawRectangleRec"]) == 2
    assert len(calls["DrawCircleV"]) == 2
    assert len(calls["DrawLineV"]) == 2
    assert len(calls["DrawTriangle"]) == 2


def test_renderer_rebinds_active_virtual_target_after_offscreen_pass(
    isolated_registry: pu.UnitRegistry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []

    class FakeVirtualWindow(pu.Unit):
        def __init__(self) -> None:
            super().__init__(name="Window", is_unique=True)
            self.is_virtual_active = True

        def rebind_virtual_target(self) -> None:
            events.append("rebind_virtual")

    isolated_registry.register(FakeVirtualWindow())

    fake_rl = SimpleNamespace(
        BLACK=(0, 0, 0, 255),
        BeginTextureMode=lambda rt: events.append("begin_rt"),
        EndTextureMode=lambda: events.append("end_rt"),
        ClearBackground=lambda c: events.append("clear"),
        DrawCircleV=lambda *args: events.append("circle"),
    )
    monkeypatch.setattr(canvas_module, "rl", fake_rl)

    # pyrefly: ignore [bad-argument-type]
    renderer = renderer_module.Renderer(canvas=canvas_module, ubr=_FakeUbr())
    offscreen = SimpleNamespace(raw_render_texture="offscreen_rt")
    renderer.create_pass(
        "minimap",
        target=offscreen,  # type: ignore[arg-type]
        order=-10,
        screen_space=True,
    )
    renderer.render_custom(
        z=0,
        layer=renderer_module.Layer.WORLD,
        pass_name="minimap",
        draw_func=lambda canvas: canvas.draw_circle(
            center=(1.0, 1.0), radius=1.0, color=(255, 255, 255, 255)
        ),
    )
    renderer.flush_all()
    assert events == ["begin_rt", "circle", "end_rt", "rebind_virtual"]
