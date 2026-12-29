"""Tests for Path2D node."""

from __future__ import annotations

import math

import pytest

from plyunit.nodes.path2d import Path2D
from plyunit.utils.math.curve2d import Curve2D


def test_path2d_sampling() -> None:
    curve = Curve2D(bake_interval=2.0)
    curve.add_point((0.0, 0.0))
    curve.add_point((100.0, 0.0))
    assert math.isclose(curve.get_baked_length(), 100.0, abs_tol=1e-3)
    pt = curve.sample_distance(50.0, cubic=False)
    assert math.isclose(pt[0], 50.0, abs_tol=1e-3)
    assert math.isclose(curve.closest_distance((40.0, 10.0)), 40.0, abs_tol=1e-3)

    path = Path2D("P", curve=curve)
    path.transform.set_position(10.0, 20.0)
    wx, wy = path.sample_world_position(25.0, cubic=False)
    assert math.isclose(wx, 35.0, abs_tol=1e-3)
    assert math.isclose(wy, 20.0, abs_tol=1e-3)


def test_path2d_rotation_tangent_and_closest_queries() -> None:
    curve = Curve2D(bake_interval=2.0)
    curve.add_point((0.0, 0.0))
    curve.add_point((100.0, 0.0))

    path = Path2D("RotPath", curve=curve)
    path.transform.set_position(10.0, 20.0)
    path.transform.set_rotation(90.0)

    wx, wy = path.sample_world_position(50.0, cubic=False)
    assert math.isclose(wx, 10.0, abs_tol=1e-3)
    assert math.isclose(wy, 70.0, abs_tol=1e-3)

    tx, ty = path.sample_world_tangent(50.0)
    assert math.isclose(tx, 0.0, abs_tol=1e-3)
    assert math.isclose(ty, 1.0, abs_tol=1e-3)

    dist = path.closest_world_distance((15.0, 60.0))
    assert math.isclose(dist, 40.0, abs_tol=1e-3)
    cx, cy = path.closest_world_point((15.0, 60.0))
    assert math.isclose(cx, 10.0, abs_tol=1e-3)
    assert math.isclose(cy, 60.0, abs_tol=1e-3)

    # unrotated tangent + zero-scale error + degenerate tangent magnitude
    path.transform.set_rotation(0.0)
    tx2, ty2 = path.sample_world_tangent(50.0)
    assert math.isclose(tx2, 1.0, abs_tol=1e-3)
    assert math.isclose(ty2, 0.0, abs_tol=1e-3)

    path.transform.set_scale(0.0, 1.0)
    assert path.sample_world_tangent(50.0) == (1.0, 0.0)
    with pytest.raises(ValueError):
        path.closest_world_distance((0.0, 0.0))
