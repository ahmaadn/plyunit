from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from raylib.enums import TextureFilter

import plyunit.services.window.service as win_mod
from plyunit.core.schema_config import GraphicsConfig
from plyunit.core.units import ServiceUnit
from plyunit.services.window import (
    DisplayMode,
    ScaleMode,
    Window,
)


@pytest.fixture()
def fake_rl(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    state: dict[str, Any] = {
        "calls": [],
        "config_flags": None,
        "window_state": 0,
        "screen_size": [1280, 720],
        "windowed_restore_size": [1280, 720],
        "min_size": None,
        "position": [0, 0],
        "monitor_size": (1920, 1080),
        "monitor_origin": (0, 0),
        "monitor_count": 2,
        "current_monitor": 0,
        "monitor_refresh": 144,
        "fullscreen": False,
        "borderless": False,
        "fps_calls": [],
        "render_textures": [],
        "unloaded_targets": [],
        "texture_filters": [],
        "draw_texture_pro": [],
        "mouse_offset": None,
        "mouse_scale": None,
        "screenshots": [],
    }

    def record(entry: tuple) -> None:
        calls = state["calls"]
        assert isinstance(calls, list)
        calls.append(entry)

    def set_config_flags(flags: int) -> None:
        state["config_flags"] = flags
        state["window_state"] = flags
        record(("flags", flags))

    def init_window(w: int, h: int, title: bytes) -> None:
        state["screen_size"] = [w, h]
        state["windowed_restore_size"] = [w, h]
        record(("init", w, h, title))

    def set_window_size(w: int, h: int) -> None:
        state["screen_size"] = [w, h]
        if not state["fullscreen"] and not state["borderless"]:
            state["windowed_restore_size"] = [w, h]
        record(("size", w, h))

    def set_window_min_size(w: int, h: int) -> None:
        state["min_size"] = (w, h)
        record(("min_size", w, h))

    def set_window_position(x: int, y: int) -> None:
        state["position"] = [x, y]
        record(("pos", x, y))

    def set_window_state(flag: int) -> None:
        state["window_state"] = int(state["window_state"]) | flag
        record(("set_state", flag))

    def clear_window_state(flag: int) -> None:
        state["window_state"] = int(state["window_state"]) & ~flag
        record(("clear_state", flag))

    def toggle_fullscreen() -> None:
        state["fullscreen"] = not bool(state["fullscreen"])
        record(("toggle_fullscreen", state["fullscreen"]))

    def toggle_borderless() -> None:
        state["borderless"] = not bool(state["borderless"])
        if state["borderless"]:
            mon_w, mon_h = state["monitor_size"]  # type: ignore[misc]
            state["screen_size"] = [mon_w, mon_h]
        else:
            state["screen_size"] = list(state["windowed_restore_size"])  # type: ignore[arg-type]
        record(("toggle_borderless", state["borderless"]))

    def load_render_texture(w: int, h: int):
        rt = SimpleNamespace(texture=SimpleNamespace(width=w, height=h))
        state["render_textures"].append(rt)  # type: ignore[union-attr]
        record(("load_rt", w, h))
        return rt

    def unload_render_texture(rt) -> None:
        state["unloaded_targets"].append(rt)  # type: ignore[union-attr]
        record(("unload_rt", rt.texture.width, rt.texture.height))

    def set_texture_filter(tex, mode: int) -> None:
        state["texture_filters"].append((tex.width, tex.height, mode))  # type: ignore[union-attr]

    def set_target_fps(fps: int) -> None:
        state["fps_calls"].append(fps)  # type: ignore[union-attr]
        record(("fps", fps))

    def set_mouse_offset(ox: int, oy: int) -> None:
        state["mouse_offset"] = (ox, oy)

    def set_mouse_scale(sx: float, sy: float) -> None:
        state["mouse_scale"] = (sx, sy)

    def take_screenshot(path_bytes: bytes) -> None:
        state["screenshots"].append(path_bytes)  # type: ignore[union-attr]
        record(("screenshot", path_bytes))

    fake = SimpleNamespace(
        FLAG_WINDOW_RESIZABLE=1,
        FLAG_VSYNC_HINT=2,
        FLAG_MSAA_4X_HINT=4,
        FLAG_WINDOW_HIGHDPI=8,
        FLAG_WINDOW_ALWAYS_RUN=16,
        FLAG_WINDOW_TRANSPARENT=32,
        FLAG_BORDERLESS_WINDOWED_MODE=64,
        TEXTURE_FILTER_POINT=0,
        TEXTURE_FILTER_BILINEAR=1,
        SetConfigFlags=set_config_flags,
        InitWindow=init_window,
        CloseWindow=lambda: record(("close",)),
        WindowShouldClose=lambda: False,
        SetTargetFPS=set_target_fps,
        SetWindowMinSize=set_window_min_size,
        SetWindowSize=set_window_size,
        SetWindowPosition=set_window_position,
        SetWindowTitle=lambda t: record(("title", t)),
        SetWindowState=set_window_state,
        ClearWindowState=clear_window_state,
        IsWindowState=lambda f: bool(int(state["window_state"]) & f),
        IsWindowFullscreen=lambda: bool(state["fullscreen"]),
        IsWindowFocused=lambda: True,
        IsWindowResized=lambda: False,
        ToggleFullscreen=toggle_fullscreen,
        ToggleBorderlessWindowed=toggle_borderless,
        GetCurrentMonitor=lambda: int(state["current_monitor"]),
        GetMonitorCount=lambda: int(state["monitor_count"]),
        GetMonitorWidth=lambda m: int(state["monitor_size"][0]),  # type: ignore[index]
        GetMonitorHeight=lambda m: int(state["monitor_size"][1]),  # type: ignore[index]
        GetMonitorPosition=lambda m: SimpleNamespace(
            x=state["monitor_origin"][0],  # type: ignore[index]
            y=state["monitor_origin"][1],  # type: ignore[index]
        ),
        GetMonitorRefreshRate=lambda m: int(state["monitor_refresh"]),
        GetScreenWidth=lambda: int(state["screen_size"][0]),  # type: ignore[index]
        GetScreenHeight=lambda: int(state["screen_size"][1]),  # type: ignore[index]
        BeginDrawing=lambda: record(("begin",)),
        EndDrawing=lambda: record(("end",)),
        ClearBackground=lambda c: record(("clear", c)),
        GetFrameTime=lambda: 0.016,
        GetFPS=lambda: 60,
        LoadRenderTexture=load_render_texture,
        UnloadRenderTexture=unload_render_texture,
        BeginTextureMode=lambda rt: record((
            "begin_rt",
            rt.texture.width,
            rt.texture.height,
        )),
        EndTextureMode=lambda: record(("end_rt",)),
        SetTextureFilter=set_texture_filter,
        DrawTexturePro=lambda tex, src, dst, org, rot, col: state[
            "draw_texture_pro"
        ].append(  # type: ignore[union-attr]
            (tex.width, tex.height, src, dst)
        ),
        SetMouseOffset=set_mouse_offset,
        SetMouseScale=set_mouse_scale,
        TakeScreenshot=take_screenshot,
    )
    monkeypatch.setattr(win_mod, "rl", fake)
    return state


def _graphics(**overrides: object) -> GraphicsConfig:
    data: dict[str, Any] = {
        "display_mode": DisplayMode.WINDOWED,
        "scale_mode": ScaleMode.LETTERBOX,
        "vsync": True,
        "resizable": True,
        "letterbox_color": (0, 0, 0, 255),
        "map_mouse": True,
    }
    data.update(overrides)
    return GraphicsConfig(**data)


def test_raylib_window_lifecycle(fake_rl: dict[str, Any]) -> None:
    w = Window()
    assert isinstance(w, ServiceUnit)
    assert isinstance(w, Window)
    assert w.name == "Window"
    assert w.singleton_kind == "service"

    w.init_window(320, 240, "t", graphics=_graphics(), target_fps=60)
    w.set_target_fps(60)
    assert w.window_should_close() is False
    w.begin_drawing()
    w.clear_background((1, 2, 3, 4))
    w.end_drawing()
    assert w.get_frame_time() == 0.016
    w.close_window()

    calls = fake_rl["calls"]
    assert ("init", 320, 240, b"t") in calls  # type: ignore[operator]
    assert ("fps", 0) in calls  # type: ignore[operator]  # vsync=True default sets target FPS 0
    assert ("fps", 60) in calls  # type: ignore[operator]
    assert ("begin",) in calls  # type: ignore[operator]
    assert ("end",) in calls  # type: ignore[operator]
    assert ("close",) in calls  # type: ignore[operator]


def test_init_window_graphics_flags_and_vsync_pacing(
    fake_rl: dict[str, Any],
) -> None:
    w = Window()
    cfg = _graphics(
        vsync=False,
        msaa_4x=True,
        high_dpi=True,
        always_run=True,
        transparent=True,
        resizable=False,
    )
    w.init_window(1280, 720, "Game", graphics=cfg, target_fps=120)

    expected_flags = 4 | 8 | 16 | 32
    assert fake_rl["config_flags"] == expected_flags
    assert fake_rl["fps_calls"] == [120]
    assert w.is_vsync() is False
    assert w.msaa_4x is True
    assert w.high_dpi is True
    assert w.transparent is True
    assert w.is_always_run() is True
    assert w.is_resizable() is False

    w.set_vsync(True)
    assert w.is_vsync() is True
    assert fake_rl["fps_calls"][-1] == 0  # type: ignore[index]

    w.set_vsync(False)
    assert w.is_vsync() is False
    assert fake_rl["fps_calls"][-1] == 120  # type: ignore[index]

    w.set_always_run(False)
    assert w.is_always_run() is False
    w.set_resizable(True)
    assert w.is_resizable() is True


def test_display_modes_borderless_and_fullscreen(
    fake_rl: dict[str, Any],
) -> None:
    w = Window()
    w.init_window(1280, 720, "Modes", graphics=_graphics(), target_fps=60)
    assert w.display_mode is DisplayMode.WINDOWED

    w.set_display_mode(DisplayMode.BORDERLESS)
    assert w.display_mode is DisplayMode.BORDERLESS
    assert w.is_borderless() is True
    assert w.window_size == (1920, 1080)

    w.set_display_mode(DisplayMode.FULLSCREEN)
    assert w.display_mode is DisplayMode.FULLSCREEN
    assert w.is_fullscreen() is True
    assert w.is_borderless() is False

    w.set_display_mode(DisplayMode.WINDOWED)
    assert w.display_mode is DisplayMode.WINDOWED
    assert w.window_size == (1280, 720)
    # Centered on 1920x1080 monitor: (320, 180)
    assert fake_rl["position"] == [320, 180]


def test_monitor_detection_and_user_resolution_filtering(
    fake_rl: dict[str, Any],
) -> None:
    user_presets = [(1280, 720), (1600, 900), (1920, 1080)]
    fake_rl["monitor_size"] = (1600, 900)
    w = Window()
    w.init_window(
        1280,
        720,
        "Monitor",
        graphics=_graphics(detect_monitor=True),
        target_fps=60,
    )

    assert w.window_size == (1600, 900)
    assert w.get_monitor_count() == 2
    assert w.get_monitor_refresh_rate() == 144
    mon_w, mon_h = w.get_monitor_size()
    assert [(rw, rh) for rw, rh in user_presets if rw <= mon_w and rh <= mon_h] == [
        (1280, 720),
        (1600, 900),
    ]

    w.set_window_size(1280, 720)
    assert w.window_size == (1280, 720)

    w.set_window_size(mon_w, mon_h)
    assert w.window_size == (1600, 900)


def test_virtual_frame_scale_modes_expand_and_cleanup(
    fake_rl: dict[str, Any],
) -> None:
    w = Window()
    cfg = _graphics(
        virtual_size=(640, 360),
        scale_mode=ScaleMode.INTEGER,
        letterbox_color=(10, 20, 30, 255),
    )
    w.init_window(1600, 900, "Virtual", graphics=cfg, target_fps=60)
    assert w.has_virtual_canvas is True
    assert w.virtual_size == (640, 360)
    # 1600x900 / 640x360 = 2.5 -> integer 2.0 (1280x720 at offset 160, 90)
    assert w.viewport.width == 1280.0
    assert w.viewport.height == 720.0
    assert fake_rl["mouse_offset"] == (-160, -90)
    assert fake_rl["mouse_scale"] == (0.5, 0.5)
    assert w.is_mouse_mapped is True

    # Explicit begin_virtual / end_virtual do not exist
    assert not hasattr(w, "begin_virtual")
    assert not hasattr(w, "end_virtual")

    with pytest.raises(RuntimeError, match="before virtual_frame"):
        w.present_virtual()

    with w.virtual_frame():
        assert w.is_virtual_active is True
        w.clear_background((5, 5, 5, 255))
    assert w.is_virtual_active is False

    # Point filter applied automatically for INTEGER mode
    assert fake_rl["texture_filters"][-1] == (640, 360, 0)  # type: ignore[index]

    w.begin_drawing()
    w.present_virtual()
    w.end_drawing()

    tex_w, tex_h, src, dst = fake_rl["draw_texture_pro"][0]  # type: ignore[index]
    assert (tex_w, tex_h) == (640, 360)
    assert src == (0.0, 0.0, 640.0, -360.0)
    assert dst == (160.0, 90.0, 1280.0, 720.0)

    # Switch to EXPAND and simulate drag-resize -> start_frame rebuilds RenderTexture
    w.set_scale_mode(ScaleMode.EXPAND)
    assert w.virtual_size == (1600, 900)
    assert len(fake_rl["unloaded_targets"]) == 1  # type: ignore[arg-type]

    fake_rl["screen_size"] = [1400, 800]
    w.start_frame()
    assert w.virtual_size == (1400, 800)

    # Explicit texture filter override & letterbox color
    w.set_texture_filter(TextureFilter.TEXTURE_FILTER_BILINEAR)
    assert fake_rl["texture_filters"][-1] == (1400, 800, 1)  # type: ignore[index]
    w.set_texture_filter(None)
    assert fake_rl["texture_filters"][-1] == (1400, 800, 0)  # type: ignore[index]
    w.set_letterbox_color((1, 2, 3, 255))
    assert w.letterbox_color == (1, 2, 3, 255)

    w.close_window()
    assert w.is_mouse_mapped is False
    assert fake_rl["mouse_offset"] == (0, 0)
    assert fake_rl["mouse_scale"] == (1.0, 1.0)


def test_deferred_screenshot_runs_before_end_drawing(
    fake_rl: dict[str, Any],
    tmp_path: Path,
) -> None:
    w = Window()
    w.init_window(1280, 720, "Shot", graphics=_graphics(), target_fps=60)

    shot_path = w.screenshot(tmp_path / "nested" / "frame.png")
    assert shot_path.parent.exists()
    assert fake_rl["screenshots"] == []

    w.begin_drawing()
    w.end_drawing()

    calls = fake_rl["calls"]
    assert isinstance(calls, list)
    shot_idx = calls.index(("screenshot", str(shot_path).encode("utf-8")))
    end_idx = calls.index(("end",))
    assert shot_idx < end_idx


def test_screenshot_error_still_finishes_drawing(
    fake_rl: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    w = Window()
    w.init_window(1280, 720, "Err", graphics=_graphics(), target_fps=60)

    def boom(_path: bytes) -> None:
        raise RuntimeError("disk full")

    monkeypatch.setattr(win_mod.rl, "TakeScreenshot", boom)
    w.screenshot(tmp_path / "fail.png")
    w.begin_drawing()
    with pytest.raises(RuntimeError, match="disk full"):
        w.end_drawing()
    assert ("end",) in fake_rl["calls"]  # type: ignore[operator]


def test_raylib_window_accepts_uncapped_fps(fake_rl: dict[str, Any]) -> None:
    """The window accepts the zero FPS cap documented by AppConfig."""
    window = Window()
    window.set_target_fps(0)
    assert 0 in fake_rl["fps_calls"]  # type: ignore[operator]
    with pytest.raises(ValueError, match=">= 0"):
        window.set_target_fps(-1)


@pytest.mark.parametrize("value", [float("nan"), float("inf")])
def test_time_scale_rejects_nonfinite_values(value: float) -> None:
    """Non-finite scale cannot poison the fixed-step accumulator."""
    window = Window()
    with pytest.raises(ValueError, match="finite"):
        window.set_time_scale(value)
    assert window.time_scale == 1.0


def test_consume_fixed_steps_zero_fixed_delta_time() -> None:
    window = Window()
    window.fixed_delta_time = 0.0
    window.accumulator = 0.5
    window.alpha = 0.75
    assert window.consume_fixed_steps(4) == 0
    assert window.alpha == 0.0
    assert window.fixed_steps == 0
