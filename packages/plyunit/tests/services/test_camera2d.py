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
