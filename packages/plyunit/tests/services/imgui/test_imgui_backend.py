from __future__ import annotations

import importlib
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from plyunit.core.app import App
from plyunit.core.units.unit_registry import UnitRegistry


@pytest.fixture(autouse=True)
def isolated_registry(monkeypatch: pytest.MonkeyPatch) -> None:
    unit_module = importlib.import_module("plyunit.core.units.unit")
    monkeypatch.setattr(unit_module, "units", UnitRegistry())


def test_raylib_imgui_backend_setup_shutdown(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("imgui_bundle")
    pytest.importorskip("OpenGL")

    import plyunit.services.imgui.service as backend_mod
    from plyunit.services.imgui.service import ImGui

    fake_io = SimpleNamespace(
        backend_flags=0,
        display_size=None,
        display_framebuffer_scale=None,
        delta_time=0.0,
        want_capture_mouse=False,
        want_capture_keyboard=False,
        want_set_mouse_pos=False,
        set_ini_filename=lambda path: None,
        add_focus_event=lambda *a: None,
        add_key_event=lambda *a: None,
        add_input_character=lambda *a: None,
        add_mouse_pos_event=lambda *a: None,
        add_mouse_button_event=lambda *a: None,
        add_mouse_wheel_event=lambda *a: None,
    )
    fake_ctx = object()
    fake_draw = object()

    events: list[str] = []

    class FakeImGui:
        BackendFlags_ = SimpleNamespace(has_mouse_cursors=1, has_set_mouse_pos=2)
        MouseButton_ = SimpleNamespace(left=0, right=1, middle=2)
        Key = SimpleNamespace(
            mod_ctrl=100,
            mod_shift=101,
            mod_alt=102,
            mod_super=103,
            tab=1,
        )
        Cond_ = SimpleNamespace(always=1)
        WindowFlags_ = SimpleNamespace()

        @staticmethod
        def create_context():
            events.append("create_context")
            return fake_ctx

        @staticmethod
        def set_current_context(ctx):
            events.append("set_ctx")

        @staticmethod
        def destroy_context(ctx):
            events.append("destroy")

        @staticmethod
        def style_colors_dark():
            events.append("dark")

        @staticmethod
        def style_colors_light():
            events.append("light")

        @staticmethod
        def get_io():
            return fake_io

        @staticmethod
        def ImVec2(x, y):
            return (x, y)

        @staticmethod
        def new_frame():
            events.append("new_frame")

        @staticmethod
        def begin(title):
            events.append(f"begin:{title}")

        @staticmethod
        def text(t):
            events.append(f"text:{t}")

        @staticmethod
        def end():
            events.append("end")

        @staticmethod
        def render():
            events.append("render")

        @staticmethod
        def get_draw_data():
            return fake_draw

    class FakeProg:
        def __init__(self):
            events.append("prog_init")
            self.io = fake_io
            self.shutdown = lambda: events.append("prog_shutdown")
            self.render = lambda dd: events.append(f"prog_render:{dd is fake_draw}")
            self._update_textures = lambda: events.append("prog_textures")

    monkeypatch.setattr(backend_mod, "imgui", FakeImGui)
    monkeypatch.setattr(backend_mod, "ProgrammablePipelineRenderer", FakeProg)

    fake_rl = SimpleNamespace(
        IsWindowFocused=lambda: True,
        GetScreenWidth=lambda: 640,
        GetScreenHeight=lambda: 360,
        GetRenderWidth=lambda: 640,
        GetRenderHeight=lambda: 360,
        rlDrawRenderBatchActive=lambda: events.append("flush"),
        rlSetTexture=lambda tid: events.append(f"tex:{tid}"),
        IsKeyDown=lambda k: False,
        IsKeyPressed=lambda k: False,
        IsKeyReleased=lambda k: False,
        GetCharPressed=lambda: 0,
        GetMouseX=lambda: 10,
        GetMouseY=lambda: 20,
        IsMouseButtonPressed=lambda b: False,
        IsMouseButtonReleased=lambda b: False,
        GetMouseWheelMoveV=lambda: SimpleNamespace(x=0.0, y=0.0),
        MOUSE_BUTTON_LEFT=0,
        MOUSE_BUTTON_RIGHT=1,
        MOUSE_BUTTON_MIDDLE=2,
    )

    monkeypatch.setattr(backend_mod, "rl", fake_rl)
    # KEY_MAP is built at import from raylib; rebuild empty for unit test
    monkeypatch.setattr(backend_mod, "_KEY_MAP", [])

    b = ImGui(dark_style=True, no_ini=True)
    app = Mock(spec=App, window=SimpleNamespace(dt=0.016))
    assert b.context is None
    assert b.want_capture_mouse() is False
    assert b.want_capture_keyboard() is False
    with pytest.raises(RuntimeError, match="attached before frame"):
        b._begin_frame(0.02)
    b._render()
    assert events == []

    b.on_attach(app)
    b._create_context()
    assert b.active is True
    assert b.context is fake_ctx
    assert events.count("create_context") == 1
    assert "prog_init" in events
    assert fake_io.backend_flags != 0

    b.frame(0.02)
    assert fake_io.delta_time == 0.02
    assert "new_frame" in events
    assert "render" in events
    assert any(e.startswith("prog_render") for e in events)
    assert events[-3:] == ["prog_render:True", "tex:0", "flush"]
    assert events.index("new_frame") < events.index("render")
    assert fake_io.display_size == (640.0, 360.0)
    assert fake_io.display_framebuffer_scale == (1.0, 1.0)

    b.frame(0.0)
    assert fake_io.delta_time == backend_mod._FALLBACK_DELTA_TIME
    b.frame(-0.01)
    assert fake_io.delta_time == backend_mod._FALLBACK_DELTA_TIME
    b.frame()
    assert fake_io.delta_time == 0.016

    assert b.want_capture_mouse() is False
    assert b.want_capture_keyboard() is False
    fake_io.want_capture_mouse = True
    fake_io.want_capture_keyboard = True
    assert b.want_capture_mouse() is True
    assert b.want_capture_keyboard() is True

    b.on_detach(app)
    assert events[-3:] == ["set_ctx", "prog_shutdown", "destroy"]
    assert b.context is None
    assert b._renderer is None
    assert b.active is False
    assert b._app is None
    events.clear()
    b.on_detach(app)
    b.frame()
    assert events == []
    assert b.want_capture_mouse() is False
    assert b.want_capture_keyboard() is False


def test_raylib_imgui_backend_light_style(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("imgui_bundle")
    pytest.importorskip("OpenGL")

    import plyunit.services.imgui.service as backend_mod
    from plyunit.services.imgui.service import ImGui

    styles: list[str] = []
    fake_io = SimpleNamespace(
        backend_flags=0,
        display_size=None,
        display_framebuffer_scale=None,
        delta_time=0.0,
        want_capture_mouse=False,
        want_capture_keyboard=False,
        want_set_mouse_pos=False,
        set_ini_filename=lambda path: None,
    )

    class FakeImGui:
        BackendFlags_ = SimpleNamespace(has_mouse_cursors=1, has_set_mouse_pos=2)

        @staticmethod
        def create_context():
            return object()

        @staticmethod
        def set_current_context(ctx):
            pass

        @staticmethod
        def destroy_context(ctx):
            pass

        @staticmethod
        def style_colors_dark():
            styles.append("dark")

        @staticmethod
        def style_colors_light():
            styles.append("light")

        @staticmethod
        def get_io():
            return fake_io

        @staticmethod
        def ImVec2(x, y):
            return (x, y)

        @staticmethod
        def new_frame():
            pass

        @staticmethod
        def begin(t):
            pass

        @staticmethod
        def text(t):
            pass

        @staticmethod
        def end():
            pass

        @staticmethod
        def render():
            pass

        @staticmethod
        def get_draw_data():
            return object()

    class FakeProg:
        def __init__(self):
            self.io = fake_io
            self.shutdown = lambda: None
            self.render = lambda dd: None
            self._update_textures = lambda: None

    monkeypatch.setattr(backend_mod, "imgui", FakeImGui)
    monkeypatch.setattr(backend_mod, "ProgrammablePipelineRenderer", FakeProg)
    monkeypatch.setattr(
        backend_mod,
        "rl",
        SimpleNamespace(
            IsWindowFocused=lambda: True,
            GetScreenWidth=lambda: 100,
            GetScreenHeight=lambda: 100,
            GetRenderWidth=lambda: 100,
            GetRenderHeight=lambda: 100,
            rlDrawRenderBatchActive=lambda: None,
            rlSetTexture=lambda t: None,
        ),
    )
    monkeypatch.setattr(backend_mod, "_KEY_MAP", [])

    b = ImGui(dark_style=False, no_ini=False)
    app = Mock(spec=App)
    b.on_attach(app)
    assert styles == ["light"]
    b.on_detach(app)


def test_imgui_sync_mouse_unmaps_virtual_window_coordinates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip("imgui_bundle")
    pytest.importorskip("OpenGL")

    import plyunit.services.imgui.service as backend_mod
    from plyunit.core.units.unit import Unit
    from plyunit.services.imgui.service import ImGui

    unit_module = importlib.import_module("plyunit.core.units.unit")
    registry = unit_module.units

    class VirtualWindow(Unit):
        def __init__(self) -> None:
            super().__init__(name="Window", is_unique=True)
            self.is_mouse_mapped = True

        @staticmethod
        def virtual_to_window(x: float, y: float) -> tuple[float, float]:
            return (x * 2.0 + 160.0, y * 2.0 + 90.0)

    registry.register(VirtualWindow())

    recorded: list[tuple[float, float]] = []
    fake_io = SimpleNamespace(
        want_set_mouse_pos=False,
        add_mouse_pos_event=lambda x, y: recorded.append((x, y)),
        add_mouse_button_event=lambda *a: None,
        add_mouse_wheel_event=lambda *a: None,
    )
    monkeypatch.setattr(
        backend_mod,
        "rl",
        SimpleNamespace(
            GetMouseX=lambda: 50,
            GetMouseY=lambda: 25,
            IsMouseButtonPressed=lambda b: False,
            IsMouseButtonReleased=lambda b: False,
            GetMouseWheelMoveV=lambda: SimpleNamespace(x=0.0, y=0.0),
        ),
    )

    imgui_svc = ImGui()
    # pyrefly: ignore [bad-argument-type]
    imgui_svc._sync_mouse(fake_io)
    assert recorded == [(260.0, 140.0)]
