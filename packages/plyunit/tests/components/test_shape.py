"""Tests for ShapeRenderer component."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from plyunit.components.shape import (
    CircleShapeSpec,
    EllipseShapeSpec,
    LineShapeSpec,
    PolygonShapeSpec,
    RectShapeSpec,
    RingShapeSpec,
    ShapeRenderer,
)
from plyunit.core.units.node_unit import NodeUnit
from plyunit.rendering.render_context import RenderContext


def _tf(
    position: tuple[float, float] = (0.0, 0.0),
    scale: tuple[float, float] = (1.0, 1.0),
    rotation: float = 0.0,
) -> SimpleNamespace:
    return SimpleNamespace(position=position, scale=scale, rotation=rotation)


def _make_node(
    *,
    pos: tuple[float, float] = (10.0, 20.0),
    scale: tuple[float, float] = (1.0, 1.0),
    rotation: float = 0.0,
) -> NodeUnit:
    node = NodeUnit(name="shape_node")
    node.transform.set_position(*pos)
    node.transform.set_scale(*scale)
    node.transform.set_rotation(rotation)
    node.transform.recalc_world(None)
    node.transform.reset_interpolation()
    node.one = MagicMock(return_value=SimpleNamespace(alpha=1.0, get_asset=lambda k: None))  # type: ignore[method-assign]
    return node


def _make_context(
    *,
    pass_name: str = "world",
    state_id: int = 7,
    y_sort: bool = True,
    y_sort_origin: float = 3.0,
    screen_space: bool = False,
    render_transform: SimpleNamespace | None = None,
) -> RenderContext:
    return RenderContext(
        pass_name=pass_name,
        state_id=state_id,
        y_sort=y_sort,
        y_sort_origin=y_sort_origin,
        screen_space=screen_space,
        render_transform=render_transform,
    )


@pytest.mark.parametrize(
    "spec",
    [
        RectShapeSpec(width=40.0, height=20.0, roundness=4.0, segments=4),
        CircleShapeSpec(radius=15.0, segments=16),
        EllipseShapeSpec(radius_x=20.0, radius_y=10.0, segments=16),
        PolygonShapeSpec(points=((0.0, 0.0), (20.0, 0.0), (10.0, 15.0))),
        RingShapeSpec(inner_radius=5.0, outer_radius=12.0, start_angle=0.0, end_angle=270.0, segments=16),
        LineShapeSpec(start=(0.0, 0.0), end=(30.0, 40.0)),
    ],
)
def test_shape_renderer_all_specs_bounds_and_submit(spec) -> None:
    node = _make_node(pos=(5.0, 6.0), rotation=0.0)
    comp = ShapeRenderer(
        spec,
        fill_color=(255, 0, 0, 255),
        stroke_color=(0, 255, 0, 255),
        stroke_width=2.0,
    )
    node.add_component(comp)

    bounds = comp.get_render_bounds()
    assert bounds is not None
    assert bounds[2] > 0.0 and bounds[3] > 0.0

    renderer = MagicMock()
    comp.render_submit(renderer)
    renderer.render_mesh.assert_called_once()

    # Cached geometry reused when not dirty
    renderer.reset_mock()
    comp.render_submit(renderer, _make_context(render_transform=_tf(position=(1.0, 2.0))))
    renderer.render_mesh.assert_called_once()
    assert renderer.render_mesh.call_args.kwargs["pos"] == (1.0, 2.0)


def test_shape_renderer_properties_validation_and_rotation() -> None:
    node = _make_node(pos=(0.0, 0.0), rotation=45.0)
    comp = ShapeRenderer(
        RectShapeSpec(width=10.0, height=10.0),
        fill_color=(255, 255, 255, 255),
        use_interpolation=False,
    )
    node.add_component(comp)
    assert isinstance(comp.shape, RectShapeSpec)
    assert comp.fill_color == (255, 255, 255, 255)
    assert comp.stroke_color is None
    assert comp.stroke_width == 1.0

    bounds = comp.get_render_bounds()
    assert bounds is not None
    assert bounds[2] > 10.0  # rotated square has wider AABB

    comp.shape = CircleShapeSpec(radius=8.0)
    comp.fill_color = (10, 20, 30, 255)
    comp.stroke_color = (40, 50, 60, 255)
    comp.stroke_width = 3.0
    assert comp.stroke_width == 3.0
    assert comp._dirty is True

    with pytest.raises(ValueError, match="stroke_width"):
        comp.stroke_width = -1.0

    with pytest.raises(ValueError, match="stroke_width"):
        ShapeRenderer(RectShapeSpec(width=10.0, height=10.0), stroke_width=-2.0)

    # Invisible or colorless returns None bounds and skips submit
    comp.visible = False
    assert comp.get_render_bounds() is None
    renderer = MagicMock()
    comp.render_submit(renderer)
    renderer.render_mesh.assert_not_called()

    comp.visible = True
    comp.fill_color = None
    comp.stroke_color = None
    assert comp.get_render_bounds() is None
    comp.render_submit(renderer)
    renderer.render_mesh.assert_not_called()


@pytest.mark.parametrize(
    "bad_spec",
    [
        RectShapeSpec(width=-1.0, height=10.0),
        RectShapeSpec(width=10.0, height=10.0, roundness=-1.0),
        RectShapeSpec(width=10.0, height=10.0, segments=0),
        CircleShapeSpec(radius=-1.0),
        CircleShapeSpec(radius=5.0, segments=2),
        EllipseShapeSpec(radius_x=-1.0, radius_y=5.0),
        EllipseShapeSpec(radius_x=5.0, radius_y=5.0, segments=2),
        PolygonShapeSpec(points=((0.0, 0.0), (1.0, 1.0))),
        RingShapeSpec(inner_radius=10.0, outer_radius=5.0),
        RingShapeSpec(inner_radius=1.0, outer_radius=5.0, segments=2),
    ],
)
def test_shape_renderer_rejects_invalid_specs(bad_spec) -> None:
    with pytest.raises(ValueError):
        ShapeRenderer(bad_spec)


def test_shape_renderer_rejects_unknown_spec_type() -> None:
    with pytest.raises(TypeError, match="unsupported shape spec"):
        ShapeRenderer("not_a_shape")  # type: ignore[arg-type]


def test_shape_renderer_unattached_returns_none_and_skips_submit() -> None:
    comp = ShapeRenderer(RectShapeSpec(width=10.0, height=10.0), fill_color=(255, 0, 0, 255))
    assert comp.get_render_bounds() is None
    renderer = MagicMock()
    comp.render_submit(renderer)
    renderer.render_mesh.assert_not_called()
