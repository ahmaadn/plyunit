"""Tests for NinePatchRenderer component."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from plyunit.components.nine_patch import NinePatchRenderer
from plyunit.core.types import NPatchInfo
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
    node = NodeUnit(name="nine_patch_node")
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


def test_nine_patch_renderer_lifecycle_bounds_and_submit() -> None:
    info = NPatchInfo(source=(0.0, 0.0, 32.0, 32.0), left=8, top=8, right=8, bottom=8)
    fake_tex = SimpleNamespace(id=42)
    node = _make_node(pos=(10.0, 20.0), rotation=0.0)
    comp = NinePatchRenderer(size=(100.0, 50.0), npatch_info=info, texture=fake_tex)  # type: ignore[arg-type]
    node.add_component(comp)
    comp.on_start()

    assert comp.texture() is fake_tex
    assert comp.get_render_bounds() == pytest.approx((10.0, 20.0, 100.0, 50.0))

    comp.set_size(120.0, 60.0)
    assert comp.size == (120.0, 60.0)

    renderer = MagicMock()
    comp.render_submit(renderer)
    renderer.render_nine_patch.assert_called_once()

    renderer.reset_mock()
    comp.render_submit_fast(
        renderer,
        _tf(position=(5.0, 6.0)),
        pass_name="ui",
        state_id=1,
        y_sort=False,
        y_sort_origin=0.0,
        screen_space=True,
    )
    renderer.render_nine_patch.assert_called_once()

    # Rotation branch
    node.transform.set_rotation(30.0)
    node.transform.recalc_world(None)
    node.transform.reset_interpolation()
    comp.use_interpolation = False
    rbounds = comp.get_render_bounds()
    assert rbounds is not None and rbounds[2] > 120.0

    # Asset key branch
    comp.set_texture(asset_key="panel")
    node.one = MagicMock(return_value=SimpleNamespace(get_asset=lambda k: fake_tex))  # type: ignore[method-assign]
    assert comp.texture() is fake_tex

    # Context submit
    renderer.reset_mock()
    comp.render_submit(renderer, _make_context(render_transform=_tf(position=(1.0, 1.0))))
    renderer.render_nine_patch.assert_called_once()

    # Invisible / zero size skips
    comp.visible = False
    assert comp.get_render_bounds() is None
    renderer.reset_mock()
    comp.render_submit(renderer)
    comp.render_submit_fast(
        renderer,
        _tf(position=(0.0, 0.0)),
        pass_name="ui",
        state_id=0,
        y_sort=False,
        y_sort_origin=0.0,
        screen_space=True,
    )
    renderer.render_nine_patch.assert_not_called()


def test_nine_patch_renderer_errors() -> None:
    info = NPatchInfo(source=(0.0, 0.0, 16.0, 16.0), left=4, top=4, right=4, bottom=4)
    comp = NinePatchRenderer(size=(32.0, 32.0), npatch_info=info)
    with pytest.raises(ValueError, match="asset_key or texture"):
        comp.on_start()
    with pytest.raises(RuntimeError, match="asset_key or texture"):
        comp.texture()
    with pytest.raises(ValueError, match="asset_key or texture"):
        comp.set_texture()


def test_nine_patch_unattached_returns_none_and_skips_submit() -> None:
    info = NPatchInfo(source=(0.0, 0.0, 16.0, 16.0), left=4, top=4, right=4, bottom=4)
    fake_tex = SimpleNamespace(id=42)
    comp = NinePatchRenderer(size=(32.0, 32.0), npatch_info=info, texture=fake_tex)  # type: ignore[arg-type]
    assert comp.get_render_bounds() is None
    renderer = MagicMock()
    comp.render_submit(renderer)
    renderer.render_nine_patch.assert_not_called()
