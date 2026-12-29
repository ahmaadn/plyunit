"""Tests for Curve2D math utility."""

from __future__ import annotations

import pytest

from plyunit.utils.math.curve2d import Curve2D, CurvePoint2D


def test_curve2d_straight_and_bezier_operations() -> None:
    curve = Curve2D(
        points=(
            CurvePoint2D((0.0, 0.0)),
            CurvePoint2D((100.0, 0.0)),
        ),
        closed=False,
        bake_interval=25.0,
    )
    assert curve.point_count == 2
    assert curve.closed is False
    assert curve.bake_interval == 25.0
    assert curve.get_baked_length() == pytest.approx(100.0)
    assert len(curve.get_baked_points()) == 5

    # sample_t & sample_distance (linear and cubic)
    assert curve.sample_t(0.5) == pytest.approx((50.0, 0.0))
    assert curve.sample_distance(50.0, cubic=False) == pytest.approx((50.0, 0.0))
    assert curve.sample_distance(50.0, cubic=True) == pytest.approx((50.0, 0.0))
    assert curve.sample_distance(-10.0) == pytest.approx((0.0, 0.0))
    assert curve.sample_distance(200.0) == pytest.approx((100.0, 0.0))

    # tangent & normal
    assert curve.sample_tangent(25.0) == pytest.approx((1.0, 0.0))
    assert curve.sample_normal(25.0) == pytest.approx((0.0, 1.0))

    # closest_distance & closest_point
    assert curve.closest_distance((40.0, 15.0)) == pytest.approx(40.0)
    assert curve.closest_point((40.0, 15.0)) == pytest.approx((40.0, 0.0))

    # Mutate with Bezier handles and closed=True
    curve.set_point_handles(0, in_handle=(0.0, 0.0), out_handle=(20.0, 40.0))
    curve.set_point_handles(1, in_handle=(-20.0, 40.0), out_handle=(0.0, 0.0))
    curve.add_point((50.0, -50.0), index=1)
    curve.set_point_position(1, (50.0, -30.0))
    curve.add_point((0.0, -20.0))
    curve.closed = True
    curve.bake_interval = 10.0
    length = curve.get_baked_length()
    assert length > 0.0
    # Wrap-around distance & sample_t on closed curve
    assert curve.sample_t(1.25) == pytest.approx(curve.sample_t(0.25))
    assert curve.sample_distance(length + 10.0) == pytest.approx(curve.sample_distance(10.0))

    curve.remove_point(2)
    assert curve.point_count == 3
    curve.clear_points()
    assert curve.point_count == 0
    assert curve.get_baked_length() == 0.0
    assert curve.sample_t(0.5) == (0.0, 0.0)
    assert curve.sample_distance(10.0) == (0.0, 0.0)
    assert curve.sample_tangent(0.0) == (1.0, 0.0)
    assert curve.closest_distance((1.0, 2.0)) == 0.0


def test_curve2d_single_point_and_validation() -> None:
    curve = Curve2D(points=(CurvePoint2D((3.0, 4.0)),))
    assert curve.get_baked_length() == 0.0
    assert curve.sample_t(0.5) == (3.0, 4.0)
    assert curve.sample_distance(5.0) == (3.0, 4.0)
    assert curve.sample_tangent(0.0) == (1.0, 0.0)
    assert curve.closest_distance((0.0, 0.0)) == 0.0

    with pytest.raises(ValueError, match="bake_interval"):
        Curve2D(bake_interval=0.0)
    with pytest.raises(ValueError, match="bake_interval"):
        curve.bake_interval = -5.0
