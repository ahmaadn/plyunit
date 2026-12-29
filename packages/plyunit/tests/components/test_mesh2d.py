"""Tests for Mesh2D component."""

from __future__ import annotations

import array
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from plyunit.components.mesh2d import Mesh2D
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
    node = NodeUnit(name="mesh_node")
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


def test_mesh2d_create_update_bounds_and_submit() -> None:
    node = _make_node(pos=(10.0, 20.0), scale=(2.0, 2.0), rotation=0.0)
    comp = Mesh2D(
        positions=((0.0, 0.0), (10.0, 0.0), (5.0, 10.0)),
        uvs=((0.0, 0.0), (1.0, 0.0), (0.5, 1.0)),
        colors=((255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255)),
        indices=(0, 1, 2),
        primitive="triangles",
    )
    node.add_component(comp)
    assert comp.vertex_count == 3
    assert comp.index_count == 3
    assert comp.geometry is not None

    bounds = comp.get_render_bounds()
    assert bounds == pytest.approx((10.0, 20.0, 20.0, 20.0))

    renderer = MagicMock()
    comp.render_submit(renderer)
    renderer.render_mesh.assert_called_once()

    # Rotate and use_interpolation=False
    node.transform.set_rotation(90.0)
    node.transform.recalc_world(None)
    node.transform.reset_interpolation()
    comp.use_interpolation = False
    rbounds = comp.get_render_bounds()
    assert rbounds is not None

    # Update mesh using array.array buffers
    pos_arr = array.array("f", [0.0, 0.0, 20.0, 0.0, 10.0, 20.0])
    uv_arr = array.array("f", [0.0, 0.0, 1.0, 0.0, 0.5, 1.0])
    col_arr = array.array("B", [255, 255, 255, 255] * 3)
    idx_arr = array.array("i", [0, 1, 2])
    comp.set_mesh(positions=pos_arr, uvs=uv_arr, colors=col_arr, indices=idx_arr)
    comp.update_positions(((0.0, 0.0), (5.0, 0.0), (2.5, 5.0)))

    # Texture setters
    fake_tex = SimpleNamespace(id=99)
    comp.set_texture(texture=fake_tex)  # type: ignore[arg-type]
    assert comp._resolve_texture() is fake_tex
    comp.set_texture()
    assert comp._resolve_texture() is None
    comp.set_texture(asset_key="hero")
    node.one = MagicMock(return_value=SimpleNamespace(get_asset=lambda k: fake_tex))  # type: ignore[method-assign]
    assert comp._resolve_texture() is fake_tex

    # Context submit
    renderer.reset_mock()
    comp.render_submit(renderer, _make_context(render_transform=_tf(position=(3.0, 4.0))))
    renderer.render_mesh.assert_called_once()

    # Invisible skips bounds and submit
    comp.visible = False
    assert comp.get_render_bounds() is None
    renderer.reset_mock()
    comp.render_submit(renderer)
    renderer.render_mesh.assert_not_called()


def test_mesh2d_validation_errors() -> None:
    with pytest.raises(ValueError, match="invalid mesh primitive"):
        Mesh2D(positions=((0.0, 0.0),), primitive="quads")  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="uvs count"):
        Mesh2D(positions=((0.0, 0.0), (1.0, 0.0), (0.0, 1.0)), uvs=((0.0, 0.0),))

    with pytest.raises(ValueError, match="colors count"):
        Mesh2D(positions=((0.0, 0.0), (1.0, 0.0), (0.0, 1.0)), colors=((255, 0, 0, 255),))

    with pytest.raises(ValueError, match="even"):
        Mesh2D(positions=array.array("f", [0.0, 0.0, 1.0]))

    with pytest.raises(ValueError, match="divisible by 4"):
        Mesh2D(
            positions=((0.0, 0.0), (1.0, 0.0), (0.0, 1.0)),
            colors=array.array("B", [255, 0, 0]),
        )


def test_mesh2d_unattached_returns_none_and_skips_submit() -> None:
    comp = Mesh2D(
        positions=((0.0, 0.0), (10.0, 0.0), (5.0, 10.0)),
        indices=(0, 1, 2),
    )
    assert comp.get_render_bounds() is None
    renderer = MagicMock()
    comp.render_submit(renderer)
    renderer.render_mesh.assert_not_called()
