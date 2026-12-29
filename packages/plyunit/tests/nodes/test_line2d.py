"""Tests for Line2D node."""

from __future__ import annotations

import array
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from plyunit.nodes.line2d import Line2D
from plyunit.rendering.render_context import RenderContext


def _tf(
    position: tuple[float, float] = (0.0, 0.0),
    scale: tuple[float, float] = (1.0, 1.0),
    rotation: float = 0.0,
) -> SimpleNamespace:
    return SimpleNamespace(position=position, scale=scale, rotation=rotation)


def test_line2d_points_properties_bounds_and_submit() -> None:
    line = Line2D(
        name="path",
        points=((0.0, 0.0), (50.0, 0.0), (50.0, 50.0)),
        width=6.0,
        color=(255, 128, 0, 255),
        closed=False,
        joint_mode="round",
        cap_mode="round",
        sharp_limit=3.0,
        texture_mode="tile",
        gradient=((255, 0, 0, 255), (0, 0, 255, 255)),
        antialiased=True,
        layer=2,
        z_index=5,
    )
    assert line.get_point_count() == 3
    assert line.width == 6.0
    assert line.closed is False
    assert line.joint_mode == "round"
    assert line.cap_mode == "round"
    assert line.texture_mode == "tile"
    assert line.sharp_limit == 3.0
    assert line.antialiased is True
    assert len(line.points) == 3

    line.add_point((0.0, 50.0))
    line.add_point((25.0, 25.0), index=1)
    assert line.get_point_count() == 5
    line.set_point_position(1, (20.0, 20.0))
    line.remove_point(1)
    assert line.get_point_count() == 4

    line.transform.set_position(10.0, 20.0)
    line.transform.recalc_world(None)
    line.transform.reset_interpolation()
    line.one = MagicMock(return_value=SimpleNamespace(alpha=1.0, get_asset=lambda k: None))  # type: ignore[method-assign]
    bounds = line.get_render_bounds()
    assert bounds is not None and bounds[2] > 0.0

    renderer = MagicMock()
    line.render_submit(renderer)
    renderer.render_mesh.assert_called_once()

    # Reuse cached geometry and rotated bounds
    line.transform.set_rotation(45.0)
    line.transform.recalc_world(None)
    line.transform.reset_interpolation()
    line.use_interpolation = False
    rbounds = line.get_render_bounds()
    assert rbounds is not None
    renderer.reset_mock()
    ctx = RenderContext(
        pass_name="world",
        layer=3,
        z=9,
        state_id=1,
        y_sort=False,
        y_sort_origin=0.0,
        screen_space=False,
        render_transform=_tf(position=(5.0, 6.0)),
    )
    line.render_submit(renderer, ctx)
    renderer.render_mesh.assert_called_once()

    # Property setters mark dirty
    line.width = 10.0
    line.closed = True
    line.joint_mode = "bevel"
    line.cap_mode = "box"
    line.texture_mode = "stretch"
    line.sharp_limit = 4.0
    line.antialiased = False
    assert line._dirty is True

    # Buffer input
    line.set_points(array.array("f", [0.0, 0.0, 10.0, 0.0, 10.0, 10.0]))
    assert line.get_point_count() == 3

    # Texture setters
    fake_tex = SimpleNamespace(id=77)
    line.set_texture(texture=fake_tex)  # type: ignore[arg-type]
    assert line._resolve_texture() is fake_tex
    line.set_texture()
    assert line._resolve_texture() is None
    line.set_texture(asset_key="rope")
    line.one = MagicMock(return_value=SimpleNamespace(get_asset=lambda k: fake_tex))  # type: ignore[method-assign]
    assert line._resolve_texture() is fake_tex

    # Clearing points skips bounds and submit
    line.clear_points()
    assert line.get_render_bounds() is None
    renderer.reset_mock()
    line.render_submit(renderer)
    renderer.render_mesh.assert_not_called()


def test_line2d_validation_errors() -> None:
    with pytest.raises(ValueError, match="joint_mode"):
        Line2D(width=2.0, joint_mode="miter")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="cap_mode"):
        Line2D(width=2.0, cap_mode="butt")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="texture_mode"):
        Line2D(width=2.0, texture_mode="clamp")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="width"):
        Line2D(width=-1.0)
    with pytest.raises(ValueError, match="sharp_limit"):
        Line2D(width=2.0, sharp_limit=0.5)
    with pytest.raises(ValueError, match="even"):
        Line2D(width=2.0, points=array.array("f", [0.0, 1.0, 2.0]))

    line = Line2D(width=2.0)
    with pytest.raises(ValueError, match="width"):
        line.width = -3.0
    with pytest.raises(ValueError, match="joint_mode"):
        line.joint_mode = "bad"  # type: ignore[assignment]
    with pytest.raises(ValueError, match="cap_mode"):
        line.cap_mode = "bad"  # type: ignore[assignment]
    with pytest.raises(ValueError, match="texture_mode"):
        line.texture_mode = "bad"  # type: ignore[assignment]
    with pytest.raises(ValueError, match="sharp_limit"):
        line.sharp_limit = 0.1
