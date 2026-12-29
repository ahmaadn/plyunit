from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

import pytest

EDITOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.services.editor_camera import CameraCanvas2D  # noqa: E402


def test_camera_init_clamps_zoom_and_handles_slowness() -> None:
    cam = CameraCanvas2D(
        size=(800, 600),
        position=(10.0, 20.0),
        rotation=15.0,
        zoom=999.0,
        slowness=0.0,
        zoom_min=0.25,
        zoom_max=8.0,
    )
    assert cam.zoom == 8.0
    assert cam.pos == [10.0, 20.0]
    assert cam.rotation == 15.0

    cam_low = CameraCanvas2D(size=(800, 600), zoom=0.01, zoom_min=0.25, zoom_max=8.0)
    assert cam_low.zoom == 0.25


def test_camera_setup_zoom_and_pan_helpers() -> None:
    cam = CameraCanvas2D(size=(800, 600), zoom=1.0, zoom_min=0.5, zoom_max=4.0)

    with patch.object(cam, "bind_target_size") as mock_bind:
        cam.setup()
        mock_bind.assert_not_called()
        cam.setup(1280, 720)
        mock_bind.assert_called_once_with(1280.0, 720.0)

    cam.zoom = 2.0
    assert cam.zoom == 2.0
    assert cam.zoom_by(0.5) == pytest.approx(3.0)
    assert cam.zoom_by(10.0) == pytest.approx(4.0)
    assert cam.zoom_step(-2, step_size=0.25) == pytest.approx(2.0)

    cam.zoom_to_actual_size()
    assert cam.zoom == 1.0

    cam.set_target((50.0, 60.0))
    assert cam.pos == [50.0, 60.0]
    cam.set_target("ignored")
    assert cam.pos == [50.0, 60.0]

    cam.pan_by(-10.0, 15.0)
    assert cam.pos == [40.0, 75.0]


def test_camera_effective_zoom_and_fit_to_rect() -> None:
    cam = CameraCanvas2D(size=(800, 600), zoom=1.0, zoom_min=0.1, zoom_max=10.0)

    with patch.object(cam, "calculate_zoom", side_effect=RuntimeError("no window")):
        assert cam.effective_zoom() == 1.0

    # Zero-sized rect or viewport is a no-op
    cam.pos = [5.0, 5.0]
    cam.fit_to_rect((0, 0, 0, 100), (800, 600))
    cam.fit_to_rect((0, 0, 100, 100), (0, 600))
    assert cam.pos == [5.0, 5.0]

    # Valid fit centers on rect and scales proportionally
    with patch.object(cam, "calculate_zoom", return_value=2.0):
        cam.fit_to_rect((10.0, 20.0, 100.0, 200.0), (800.0, 600.0), padding=1.0)
    assert cam.pos == [60.0, 120.0]
    # min(800/100, 600/200) * 1.0 * (1.0 / 2.0) = 1.5
    assert cam.zoom == pytest.approx(1.5)


def test_camera_tracks_window_resize_without_letterbox_clip() -> None:
    from types import SimpleNamespace

    cam = CameraCanvas2D(size=(640, 400), zoom=2.0)
    assert cam.letterbox is False

    fake_window = SimpleNamespace(has_virtual_canvas=False, window_size=(1280, 800))
    with patch.object(cam, "one_or_none", return_value=fake_window):
        assert cam.viewport == (0.0, 0.0, 1280.0, 800.0)
        fake_window.window_size = (1920, 1042)
        assert cam.viewport == (0.0, 0.0, 1920.0, 1042.0)
