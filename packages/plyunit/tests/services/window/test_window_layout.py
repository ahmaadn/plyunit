from __future__ import annotations

import math

import pytest

from plyunit.services.window import (
    ScaleMode,
    Viewport,
    compute_viewport,
    compute_virtual_size,
    virtual_to_window,
    window_to_virtual,
)


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        (ScaleMode.LETTERBOX, (640, 360)),
        (ScaleMode.INTEGER, (640, 360)),
        (ScaleMode.STRETCH, (640, 360)),
        (ScaleMode.EXPAND, (1920, 1080)),
    ],
)
def test_compute_virtual_size(mode: ScaleMode, expected: tuple[int, int]) -> None:
    assert compute_virtual_size((1920, 1080), (640, 360), mode) == expected


def test_compute_viewport_letterbox_wider_and_taller() -> None:
    # 16:9 inside 4:3 (1280x960): fit = min(1280/640, 960/360) = 2.0 -> bars top/bottom
    vp_tall = compute_viewport((1280, 960), (640, 360), ScaleMode.LETTERBOX)
    assert vp_tall == Viewport(0.0, 120.0, 1280.0, 720.0, 2.0, 2.0)

    # 16:9 inside ultrawide 2560x720: fit = 2.0 -> bars left/right
    vp_wide = compute_viewport((2560, 720), (640, 360), ScaleMode.LETTERBOX)
    assert vp_wide == Viewport(640.0, 0.0, 1280.0, 720.0, 2.0, 2.0)


def test_compute_viewport_integer_scaling() -> None:
    # 1920x1080 / 640x360 -> 3.0 exact
    assert compute_viewport((1920, 1080), (640, 360), ScaleMode.INTEGER) == Viewport(
        0.0, 0.0, 1920.0, 1080.0, 3.0, 3.0
    )
    # 1600x900 / 640x360 = 2.5 -> floored to 2.0 (1280x720 centered)
    assert compute_viewport((1600, 900), (640, 360), ScaleMode.INTEGER) == Viewport(
        160.0, 90.0, 1280.0, 720.0, 2.0, 2.0
    )
    # Smaller than virtual (320x240 for 640x360): falls back to fractional fit
    vp_small = compute_viewport((320, 240), (640, 360), ScaleMode.INTEGER)
    assert vp_small.scale_x == pytest.approx(0.5)
    assert vp_small.width == pytest.approx(320.0)
    assert vp_small.height == pytest.approx(180.0)
    assert vp_small.y == pytest.approx(30.0)


def test_compute_viewport_stretch_and_expand() -> None:
    vp_stretch = compute_viewport((1000, 500), (640, 360), ScaleMode.STRETCH)
    assert vp_stretch.x == 0.0
    assert vp_stretch.y == 0.0
    assert vp_stretch.width == 1000.0
    assert vp_stretch.height == 500.0
    assert vp_stretch.scale_x == pytest.approx(1000.0 / 640.0)
    assert vp_stretch.scale_y == pytest.approx(500.0 / 360.0)

    vp_expand = compute_viewport((1400, 900), (1400, 900), ScaleMode.EXPAND)
    assert vp_expand == Viewport(0.0, 0.0, 1400.0, 900.0, 1.0, 1.0)


def test_window_virtual_coordinate_round_trip() -> None:
    vp = compute_viewport((1600, 900), (640, 360), ScaleMode.INTEGER)
    vx, vy = window_to_virtual(160.0 + 20.0, 90.0 + 40.0, vp)
    assert math.isclose(vx, 10.0)
    assert math.isclose(vy, 20.0)
    wx, wy = virtual_to_window(vx, vy, vp)
    assert math.isclose(wx, 180.0)
    assert math.isclose(wy, 130.0)


@pytest.mark.parametrize("bad", [(0, 100), (100, 0), (-1, 100)])
def test_layout_rejects_non_positive_sizes(bad: tuple[int, int]) -> None:
    with pytest.raises(ValueError, match="> 0"):
        compute_virtual_size(bad, (640, 360), ScaleMode.LETTERBOX)
    with pytest.raises(ValueError, match="> 0"):
        compute_viewport((800, 600), bad, ScaleMode.LETTERBOX)
