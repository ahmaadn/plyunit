"""Tests for CanvasLayer node."""

from __future__ import annotations

import math

import pytest

from plyunit.nodes.canvas_layer import CanvasLayer


def test_canvas_layer_transforms_and_zero_scale() -> None:
    cl = CanvasLayer(layer=5, offset=(10.0, 20.0), scale=(2.0, 4.0))
    sx, sy = cl.layer_to_screen(3.0, 5.0)
    assert (sx, sy) == (16.0, 40.0)
    assert cl.screen_to_layer(sx, sy) == (3.0, 5.0)

    cl.scale = (0.0, 1.0)
    with pytest.raises(ValueError):
        cl.screen_to_layer(0.0, 0.0)


def test_canvas_layer_validation_and_rotation() -> None:
    with pytest.raises(TypeError):
        CanvasLayer(layer=True)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        CanvasLayer(layer=1.5)  # type: ignore[arg-type]

    cl = CanvasLayer(layer=2, offset=(10.0, 20.0), rotation=90.0, scale=(2.0, 3.0))
    tf = cl.layer_transform()
    assert tf.position == (10.0, 20.0)
    assert tf.rotation == 90.0
    assert tf.scale == (2.0, 3.0)

    sx, sy = cl.layer_to_screen(1.0, 2.0)
    # scaled: (2, 6), rotated +90 deg: (-6, 2), translated: (4, 22)
    assert math.isclose(sx, 4.0, abs_tol=1e-5)
    assert math.isclose(sy, 22.0, abs_tol=1e-5)
    lx, ly = cl.screen_to_layer(sx, sy)
    assert math.isclose(lx, 1.0, abs_tol=1e-5)
    assert math.isclose(ly, 2.0, abs_tol=1e-5)
