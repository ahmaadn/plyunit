"""Tests for Parallax2D node."""

from __future__ import annotations

import math

import pytest

from plyunit.nodes.parallax2d import Parallax2D


def test_parallax2d_offset_and_tiling() -> None:
    with pytest.raises(ValueError):
        Parallax2D(scroll_scale=(0.5, 0.5), repeat_size=(-10.0, 0.0))
    with pytest.raises(ValueError):
        Parallax2D(scroll_scale=(0.5, 0.5), repeat_size=(100.0, 0.0), repeat_times=0)

    p = Parallax2D(
        scroll_scale=(0.5, 0.5),
        autoscroll=(10.0, 0.0),
        repeat_size=(100.0, 0.0),
        repeat_times=3,
    )
    p.update(1.0)
    tiles = p.tile_offsets((0.0, 0.0))
    assert len(tiles) == 3
    assert math.isclose(tiles[1][0] - tiles[0][0], 100.0)


def test_parallax2d_properties_limits_and_autoscroll() -> None:
    with pytest.raises(TypeError):
        Parallax2D(scroll_scale=(0.5, 0.5), repeat_times=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        Parallax2D(
            scroll_scale=(0.5, 0.5),
            limit_begin=(100.0, 0.0),
            limit_end=(50.0, 100.0),
        )

    p = Parallax2D(
        scroll_scale=(0.5, 0.25),
        scroll_offset=(10.0, 20.0),
        repeat_times=0,
    )
    assert p.repeat_size == (0.0, 0.0)
    assert p.repeat_times == 1
    assert p.limit_begin is None
    assert p.limit_end is None

    # update with zero autoscroll is a no-op
    p.update(1.0)
    assert p.tile_offsets((100.0, 100.0)) == [(60.0, 95.0)]

    # setters & validation
    p.repeat_size = (80.0, 40.0)
    assert p.repeat_size == (80.0, 40.0)
    p.repeat_times = 3
    assert p.repeat_times == 3
    p.limit_begin = (-50.0, -50.0)
    p.limit_end = (50.0, 50.0)
    assert p.limit_begin == (-50.0, -50.0)
    assert p.limit_end == (50.0, 50.0)

    # autoscroll wraps on both axes
    p.autoscroll = (100.0, 60.0)
    p.update(1.0)
    ox, oy = p.compute_offset((200.0, -200.0))
    assert math.isfinite(ox) and math.isfinite(oy)

    # follow_viewport=False clamps offset within limits
    p.follow_viewport = False
    p.scroll_offset = (1000.0, -1000.0)
    p.autoscroll = (0.0, 0.0)
    p._autoscroll_accum = (0.0, 0.0)
    p.repeat_size = (0.0, 0.0)
    assert p.compute_offset((0.0, 0.0)) == (50.0, -50.0)
