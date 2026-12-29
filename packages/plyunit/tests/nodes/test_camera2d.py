from __future__ import annotations

import importlib
import math
from types import SimpleNamespace

import pytest

import plyunit.nodes.camera2d as camera2d_module
from plyunit.nodes.camera2d import Camera2D
from plyunit.core.units.scene_unit import SceneUnit
from plyunit.core.units.unit_registry import UnitRegistry


@pytest.fixture(autouse=True)
def isolated_registry(monkeypatch: pytest.MonkeyPatch) -> UnitRegistry:
    registry = UnitRegistry()
    monkeypatch.setattr(
        importlib.import_module("plyunit.core.units.unit"), "units", registry
    )
    return registry


class FakeVector2:
    def __init__(self, x: float = 0.0, y: float = 0.0):
        self.x = float(x)
        self.y = float(y)


class FakeCameraObject:
    def __init__(self) -> None:
        self.offset = FakeVector2()
        self.target = FakeVector2()
        self.rotation = 0.0
        self.zoom = 1.0


@pytest.fixture()
def camera_rl(monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    state: dict[str, object] = {"begin": [], "end": 0}

    def begin(cam: object) -> None:
        b = state["begin"]
        assert isinstance(b, list)
        b.append(cam)

    def end() -> None:
        state["end"] = int(state["end"]) + 1  # type: ignore[arg-type]

    fake_rl = SimpleNamespace(
        ffi=SimpleNamespace(new=lambda _kind: [FakeCameraObject()]),
        BeginMode2D=begin,
        EndMode2D=end,
        BLACK=(0, 0, 0, 255),
        DrawRectangle=lambda x, y, w, h, c: None,
    )
    monkeypatch.setattr(camera2d_module, "rl", fake_rl)
    return state


def test_camera2d_validation() -> None:
    with pytest.raises(ValueError):
        Camera2D(size=(0, 100))
    with pytest.raises(ValueError):
        Camera2D(size=(100, 100), zoom=0.0)
    with pytest.raises(ValueError):
        Camera2D(size=(100, 100), viewport_rect=(0.5, 0.0, 0.8, 1.0))


def test_camera2d_make_current_and_exit_cleanup() -> None:
    scene = SceneUnit("CamScene")
    scene.load()
    cam_a = Camera2D("A", size=(320, 180), current=True)
    cam_b = Camera2D("B", size=(320, 180))
    scene.root.attach(cam_a)
    assert scene.active_camera is cam_a
    assert cam_a.current is True

    scene.root.attach(cam_b)
    cam_b.make_current()
    assert scene.active_camera is cam_b
    assert cam_a.current is False
    assert cam_b.current is True

    scene.root.detach(cam_b)
    assert scene.active_camera is None


def test_camera2d_roundtrip_and_smoothing(camera_rl: dict[str, object]) -> None:
    cam = Camera2D(
        "C",
        size=(200, 100),
        zoom=2.0,
        position_smoothing_speed=10.0,
        limit_rect=(0.0, 0.0, 500.0, 500.0),
    )
    cam.bind_target_size(400.0, 200.0)
    cam.transform.set_position(100.0, 50.0)
    cam.reset_smoothing()

    sx, sy = cam.world_to_screen(100.0, 50.0)
    assert math.isclose(sx, 200.0, abs_tol=1e-4)
    assert math.isclose(sy, 100.0, abs_tol=1e-4)
    wx, wy = cam.screen_to_world(sx, sy)
    assert math.isclose(wx, 100.0, abs_tol=1e-4)
    assert math.isclose(wy, 50.0, abs_tol=1e-4)

    cam.start_frame()
    cam.end_frame()
    assert len(camera_rl["begin"]) == 1  # type: ignore[arg-type]
    assert camera_rl["end"] == 1


def test_camera2d_properties_validation_and_helpers() -> None:
    assert math.isclose(
        camera2d_module._exp_smooth(0.0, 10.0, 0.0, 0.1), 10.0
    )
    assert camera2d_module._exp_smooth(0.0, 10.0, 5.0, 0.1) > 0.0
    assert math.isclose(
        camera2d_module._exp_smooth_angle_deg(350.0, 10.0, 0.0, 0.1), 10.0
    )
    # shortest angular wrap crosses 360 -> 0 going upward
    mid = camera2d_module._exp_smooth_angle_deg(350.0, 10.0, 10.0, 0.1)
    assert mid > 350.0

    with pytest.raises(ValueError):
        Camera2D(size=(100, 100), position_smoothing_speed=-1.0)
    with pytest.raises(ValueError):
        Camera2D(size=(100, 100), limit_rect=(0.0, 0.0, -5.0, 10.0))
    with pytest.raises(ValueError):
        Camera2D(size=(100, 100), dead_zone=(-1.0, 10.0))

    cam = Camera2D(
        "Props",
        size=(200, 100),
        zoom=2.0,
        limit_rect=(0.0, 0.0, 500.0, 500.0),
        dead_zone=(20.0, 10.0),
        viewport_rect=(0.0, 0.0, 0.5, 1.0),
        letterbox=False,
    )
    assert cam.size == (200.0, 100.0)
    assert cam.zoom == 2.0
    assert cam.limit_rect == (0.0, 0.0, 500.0, 500.0)
    assert cam.dead_zone == (20.0, 10.0)
    assert cam.viewport_rect == (0.0, 0.0, 0.5, 1.0)

    cam.size = (400, 200)
    cam.limit_rect = None
    cam.dead_zone = None
    cam.viewport_rect = None
    assert cam.size == (400.0, 200.0)
    assert cam.viewport == (0.0, 0.0, 200.0, 100.0)

    with pytest.raises(ValueError):
        cam.bind_target_size(0.0, 100.0)
    cam.bind_target_size(800.0, 400.0)
    assert cam.viewport == (0.0, 0.0, 800.0, 400.0)
    cam.clear_target_size()


def test_camera2d_update_smoothing_dead_zone_and_rotation(
    camera_rl: dict[str, object], monkeypatch: pytest.MonkeyPatch
) -> None:
    from plyunit.services.window._types import ScaleMode

    rects: list[tuple[int, int, int, int]] = []
    camera_rl["rects"] = rects
    monkeypatch.setattr(
        camera2d_module.rl,
        "DrawRectangle",
        lambda x, y, w, h, c: rects.append((x, y, w, h)),
    )

    cam = Camera2D(
        "Smooth",
        size=(200, 100),
        offset=(10.0, 0.0),
        position_smoothing_speed=8.0,
        rotation_smoothing_speed=8.0,
        dead_zone=(20.0, 20.0),
        limit_rect=(-500.0, -500.0, 1000.0, 1000.0),
    )
    cam.transform.set_position(0.0, 0.0)
    cam.update(0.016)  # initializes smoothing

    with pytest.raises(ValueError):
        cam.update(-0.1)

    # move far enough to exit dead_zone and rotate
    cam.transform.set_position(100.0, 50.0)
    cam.transform.set_rotation(90.0)
    cam.update(0.1)
    assert cam._smoothed_pos[0] > 10.0
    assert cam._smoothed_rot > 0.0

    # world_to_screen / screen_to_world roundtrip with non-zero rotation
    sx, sy = cam.world_to_screen(42.0, 17.0)
    wx, wy = cam.screen_to_world(sx, sy)
    assert math.isclose(wx, 42.0, abs_tol=1e-4)
    assert math.isclose(wy, 17.0, abs_tol=1e-4)

    # draw_letterbox horizontal (pillarbox) and vertical (letterbox) bars
    cam.bind_target_size(800.0, 200.0)
    cam.draw_letterbox()
    assert len(rects) == 2

    rects.clear()
    cam.bind_target_size(200.0, 400.0)
    cam.draw_letterbox()
    assert len(rects) == 2

    # _sync_host_surface with target RT and ScaleMode.EXPAND virtual window
    cam.clear_target_size()
    cam._sync_host_surface(target=SimpleNamespace(width=640, height=360))  # type: ignore[arg-type]
    assert cam._host_size == (640.0, 360.0)

    fake_window = SimpleNamespace(
        has_virtual_canvas=True,
        virtual_size=(320, 180),
        scale_mode=ScaleMode.EXPAND,
        window_size=(1280, 720),
        alpha=0.5,
        is_virtual_active=True,
        stretch_mode="canvas_items",
        virtual_matrix=lambda: "M",
        apply_virtual_matrix=lambda: None,
    )
    fake_renderer = SimpleNamespace(
        _render_passes={"world": SimpleNamespace(camera=cam)}
    )
    monkeypatch.setattr(camera2d_module.rl, "rlDrawRenderBatchActive", lambda: None, raising=False)
    monkeypatch.setattr(camera2d_module.rl, "GetCameraMatrix2D", lambda c: "CM", raising=False)
    monkeypatch.setattr(camera2d_module.rl, "MatrixMultiply", lambda a, b: (a, b), raising=False)
    monkeypatch.setattr(camera2d_module.rl, "rlSetMatrixModelview", lambda m: None, raising=False)

    scene = SceneUnit("WinScene")
    scene.load()
    scene.root.attach(cam)
    cam.one_or_none = lambda query, **kwargs: (  # type: ignore[method-assign]
        fake_window if query == "@Window" else fake_renderer if query == "@Renderer" else None
    )
    cam.make_current()
    cam._sync_host_surface()
    assert cam._size == (320.0, 180.0)
    assert cam.calculate_zoom() == 1.0

    # canvas_items virtual window frame enter/exit
    cam.start_frame()
    cam.end_frame()

    # current=False clears scene.active_camera; exit_tree clears pass camera
    cam.current = False
    assert scene.active_camera is None
    scene.root.detach(cam)
    assert fake_renderer._render_passes["world"].camera is None

    # fallback to window_size when has_virtual_canvas is False
    fake_window.has_virtual_canvas = False
    cam._sync_host_surface()
    assert cam._host_size == (1280.0, 720.0)
